(()=>{
  'use strict';
  if(window!==top || location.href!==pair.site)return;
  const tag='Suite '+pair.tag+' ';
  const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility==='visible' && getComputedStyle(e).opacity!=='0';
  const toolbar=()=>[...document.querySelectorAll('.conversation button')].find(b=>b.textContent.trim().startsWith(tag)&&visible(b));
  const status=()=>toolbar()?.textContent.trim().slice(tag.length);
  const action=name=>[...document.querySelectorAll('.conversation button[aria-label="'+name+'"]')].find(visible);
  const dialogs=()=>[...document.querySelectorAll('[role=dialog]')].filter(visible);
  const insist=(ok,why)=>{if(!ok)throw Error(why);};
  let active=null,prior=null,bound=false,finished=null;
  let wake=()=>{};
  function signal(){wake();}
  function check(){
    insist(location.origin==='https://novelai.net' && location.pathname==='/stories' && toolbar(),
      'Open the dedicated NovelAI copy. Check its story script and sign-in.');
    insist(status()!=='Allow','Click Allow on the working copy to approve document editing.');
    insist(!active?.cancelled && !active?.changed,'Cancelled or edited while writing. Output withheld.');
  }
  // Edge can coalesce background timers to one wakeup per minute. Observe
  // the actual receipt and use the timer only as a watchdog.
  function wait(test,ms,why){
    return new Promise((resolve,reject)=>{
      const observer=new MutationObserver(inspect);
      const timer=setTimeout(()=>inspect(true),ms);
      function end(){observer.disconnect();clearTimeout(timer);wake=()=>{};}
      function inspect(expired){
        try{
          insist(!active?.cancelled && !active?.changed,'Stopped or edited. Partial output withheld.');
          const value=test();
          if(value){end();resolve(value);}
          else if(expired===true)throw Error(why);
        }catch(e){end();reject(e);}
      }
      wake=inspect;
      observer.observe(document.documentElement,{childList:true,subtree:true,characterData:true,attributes:true,
        attributeFilter:['class','style','aria-label','disabled','hidden']});
      inspect();
    });
  }
  const canonical=rows=>JSON.stringify(rows,['text','source']);
  function digest(t){
    let h=2166136261,v=5381;
    for(let i=0;i<t.length;i++){h=Math.imul(h^t.charCodeAt(i),16777619);v=Math.imul(v,33)^t.charCodeAt(i);}
    return [t.length,h>>>0,v>>>0].map(n=>n.toString(36)).join('-');
  }
  async function send(op,extra={}){
    const r=await chrome.runtime.sendMessage({key:pair.key,op,id:active?.id,...extra});
    insist(r?.ok,r?.error||'Writing link expired. No automatic resend.');
  }
  async function open(){
    check();insist(!dialogs().length,'A NovelAI dialog needs attention.');
    toolbar().click();
    const dialog=await wait(()=>dialogs().find(d=>d.textContent.includes(tag+'Working copy') && d.querySelector('textarea')),9000,
      'Open the linked working copy and check the Suite script permission.');
    check();
    const field=dialog.querySelector('textarea'),value=field.value;
    insist(value.startsWith('[') && Array.isArray(JSON.parse(value)),'Could not verify the dedicated copy.');
    return {dialog,field,value,rows:JSON.parse(value)};
  }
  function close(dialog){if(dialog?.isConnected && dialog.textContent.includes(tag+'Working copy'))dialog.querySelector('button')?.click();}
  async function run(job){
    check();insist(!active && job.rows?.length,'Website busy or empty request.');
    active={id:job.id};let modal;
    const changed=e=>{if(e.isTrusted && active){active.changed=true;signal();}};
    document.addEventListener('beforeinput',changed,true);
    try{
      const input=canonical(job.rows);
      const retry=Boolean(job.retryOf && prior?.id===job.retryOf && prior.input===digest(input));
      modal=await open();
      const original=digest(modal.value), normalized=digest(canonical(modal.rows));
      const modern=modal.dialog.textContent.includes('Writing Link 1.1');
      const expected=(await chrome.storage.local.get(pair.key))[pair.key];
      insist(!expected || expected===original || expected===normalized || job.replaceChanged,'The website working copy changed. Review it, then choose Resume in Advanced.');
      if(job.retryOf)insist(retry && prior.after===normalized,'Retry requires the original website session. Start a new continuation after reconnecting.');
      await send('backup',{text:modal.value});
      check();
      if(retry){
        close(modal.dialog);
      }else{
        insist(modern || Math.max(job.rows.length,modal.rows.length)<=128,
          'Update the story script from Advanced before a large transfer. Nothing was sent.');
        const payload=JSON.stringify({expected:original,rows:job.rows,id:job.id});
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(modal.field,payload);
        modal.field.dispatchEvent(new Event('input',{bubbles:true}));
        await send('settle');check();
        const stage=[...modal.dialog.querySelectorAll('button')].find(b=>b.textContent.trim()==='Stage passage');
        insist(stage && modal.field.value===payload,'Website transfer not confirmed. No Send attempted.');
        stage.click();
      }
      await wait(()=>!dialogs().length && toolbar() && action('Send') && !action('Send').disabled,modern?540000:16000,'Check the website working copy. No Send attempted.');
      check();
      insist(retry || status()==='Staged '+digest(input),'NovelAI did not verify the exact staged text and boxes. No Send attempted.');
      if(!retry)await chrome.storage.local.set({[pair.key]:digest(input)});
      const previous=status(), name=retry?'Retry':'Send';
      const serial=previous?.startsWith('Done ')?Number(previous.split(' ')[1]):0;
      await send('permit');check();
      const button=action(name);
      insist(status()===previous && !dialogs().length && button && !button.disabled,'Native control unavailable. No automatic resend.');
      const background=document.hidden;
      button.click();
      const proof=await wait(()=>{
        const s=status();
        insist(!['Incomplete','Changed'].includes(s),'NovelAI stopped or the working copy changed. No output inserted.');
        return s?.startsWith('Done ') && Number(s.split(' ')[1])>serial && s.split(' ');
      },300000,'No final website receipt. Review the copy. No automatic resend.');
      insist(proof.length===5 && Number(proof[3])>0,'Incomplete NovelAI response.');
      await wait(()=>action('Send') && !action('Send').disabled,6500,'Website still busy.');
      modal=await open();
      insist(status()===proof.join(' '),'The website receipt changed during delivery.');
      const full=modal.rows.map(r=>r.text).join('\n');
      const prefix=job.rows.map(r=>r.text).join('\n');
      const text=full.slice(prefix.length);
      check();
      const intact=job.rows.every((row,i)=>{
        const actual=modal.rows[i];
        if(actual?.source!==row.source)return false;
        return i===job.rows.length-1 && row.source==='story'?actual.text.startsWith(row.text):actual.text===row.text;
      });
      insist(intact && full.startsWith(prefix) && text && digest(text)===proof[4],'The result changed before delivery. Output withheld.');
      prior={id:job.id,input:digest(input),after:digest(canonical(modal.rows))};
      await chrome.storage.local.set({[pair.key]:prior.after});
      return {id:job.id,text,note:'Website · native '+name+' · '+proof[2]+' · '+(background?'background':'foreground')+' · '+proof[3]+' events'};
    }finally{close(modal?.dialog);document.removeEventListener('beforeinput',changed,true);active=null;}
  }
  // Keep one verified result only in this document, never in extension storage.
  // Losing an MV3 response channel must not trigger a second native click.
  function finish(answer){
    finished=answer;
    chrome.runtime.sendMessage({op:'available',key:pair.key,id:answer.id}).catch(()=>{});
  }
  chrome.runtime.onMessage.addListener((m,s,reply)=>{
    if(m.key!==pair.key)return;
    try{
      if(m.op==='collect'){
        signal();
        if(finished?.id===m.id)reply(finished);
        else if(active?.id===m.id)reply({pending:true});
        else reply({error:'The linked tab changed. No automatic resend.'});
        return;
      }
      if(m.op==='ack'){
        if(finished?.id===m.id)finished=null;
        reply({ok:true});return;
      }
      if(m.op==='stop' && active && m.id===active.id){
        active.cancelled=true;signal();if(toolbar())(action('Stop')||action('Stop Generation'))?.click();
        reply({ok:true});return;
      }
      check();
      if(m.op==='probe'){reply({ok:true});return;}
      insist(m.op==='run' && !active && m.id!==prior?.id && m.id!==finished?.id,'Website busy or request already handled.');
      finished=null;
      run(m).then(finish,e=>finish({id:m.id,error:e instanceof SyntaxError?'Invalid website receipt. No automatic resend.':e.message}));
      reply({ok:true});
    }catch(e){reply({rejected:true,error:e.message});}
  });
  let binding=false;
  async function bind(){
    if(!chrome.runtime?.id || binding)return;
    if(!toolbar()){bound=false;return;}
    if(bound)return;
    binding=true;
    try{await send('bind');bound=true;}catch{}finally{binding=false;}
  }
  new MutationObserver(bind).observe(document.documentElement||document,{childList:true,subtree:true,characterData:true});
  window.addEventListener('pageshow',()=>{bound=false;void bind();});
  document.addEventListener('visibilitychange',bind);
  setInterval(bind,4000);
  void bind();
})()
