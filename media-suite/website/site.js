(()=>{
  'use strict';
  if(window!==top || location.href!==pair.site)return;
  const tag='Suite '+pair.tag+' ';
  const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility==='visible' && getComputedStyle(e).opacity!=='0';
  const toolbar=()=>[...document.querySelectorAll('.conversation button')].find(b=>visible(b)&&b.textContent.trim().startsWith(tag));
  const status=()=>toolbar()?.textContent.trim().slice(tag.length);
  const action=name=>[...document.querySelectorAll('.conversation button[aria-label="'+name+'"]')].find(visible);
  const dialogs=()=>[...document.querySelectorAll('[role=dialog]')].filter(visible);
  const insist=(ok,why)=>{if(!ok)throw Error(why);};
  const delay=ms=>new Promise(r=>setTimeout(r,ms));
  let active=null,prior=null,bound=false;
  function check(){
    insist(location.origin==='https://novelai.net' && location.pathname==='/stories' && toolbar(),
      'Open the dedicated NovelAI copy. Check its story script and sign-in.');
    insist(status()!=='Allow','Click Allow on the working copy to approve document editing.');
    insist(!active?.cancelled && !active?.changed,'Cancelled or edited while writing. Output withheld.');
  }
  async function wait(test,ms,why){
    const until=Date.now()+ms;
    do{insist(!active?.cancelled && !active?.changed,'Stopped or edited. Partial output withheld.');
      const result=test();if(result)return result;await delay(100);}while(Date.now()<until);
    throw Error(why);
  }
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
    return {dialog,field,value};
  }
  function close(dialog){if(dialog?.isConnected && dialog.textContent.includes(tag+'Working copy'))dialog.querySelector('button')?.click();}
  async function run(job){
    check();insist(!active && job.rows?.length,'Website busy or empty request.');
    active={id:job.id};let modal;
    const changed=e=>{if(e.isTrusted && active)active.changed=true;};
    document.addEventListener('beforeinput',changed,true);
    try{
      const input=JSON.stringify(job.rows);
      const retry=Boolean(job.retryOf && prior?.id===job.retryOf && prior.input===digest(input));
      modal=await open();
      const original=digest(modal.value);
      const expected=(await chrome.storage.local.get(pair.key))[pair.key];
      insist(!expected || expected===original || job.replaceChanged,'The website working copy changed. Review it, then choose Resume in Advanced.');
      if(job.retryOf)insist(retry && prior.after===original,'Retry requires the original website session. Start a new continuation after reconnecting.');
      await send('backup',{text:modal.value});
      check();
      if(retry){
        close(modal.dialog);
      }else{
        const payload=JSON.stringify({expected:original,rows:job.rows,id:job.id});
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(modal.field,payload);
        modal.field.dispatchEvent(new Event('input',{bubbles:true}));
        await delay(300);check();
        const stage=[...modal.dialog.querySelectorAll('button')].find(b=>b.textContent.trim()==='Stage passage');
        insist(stage && modal.field.value===payload,'Website transfer not confirmed. No Send attempted.');
        stage.click();
      }
      await wait(()=>!dialogs().length && toolbar() && action('Send') && !action('Send').disabled,16000,'Check the website working copy. No Send attempted.');
      check();
      insist(retry || status()==='Staged '+digest(input),'NovelAI did not verify the exact staged text and boxes. No Send attempted.');
      if(!retry)await chrome.storage.local.set({[pair.key]:digest(input)});
      const previous=status(), name=retry?'Retry':'Send';
      await send('permit');check();
      const button=action(name);
      insist(status()===previous && !dialogs().length && button && !button.disabled,'Native control unavailable. No automatic resend.');
      const background=document.hidden;
      button.click();
      const proof=await wait(()=>{
        const s=status();
        insist(!['Incomplete','Changed'].includes(s),'NovelAI stopped or the working copy changed. No output inserted.');
        return s?.startsWith('Done ') && s!==previous && s.split(' ');
      },70000,'No final website receipt. Review the copy. No automatic resend.');
      insist(proof.length===5 && Number(proof[3])>0,'Incomplete NovelAI response.');
      await wait(()=>action('Send') && !action('Send').disabled,6500,'Website still busy.');
      modal=await open();
      const full=JSON.parse(modal.value).map(r=>r.text).join('\n');
      const prefix=job.rows.map(r=>r.text).join('\n');
      const text=full.slice(prefix.length);
      check();
      insist(full.startsWith(prefix) && text && digest(text)===proof[4],'The result changed before delivery. Output withheld.');
      prior={id:job.id,input:digest(input),after:digest(modal.value)};
      await chrome.storage.local.set({[pair.key]:prior.after});
      return {id:job.id,text,note:'Website · native '+name+' · '+proof[2]+' · '+(background?'background':'foreground')+' · '+proof[3]+' events'};
    }finally{close(modal?.dialog);document.removeEventListener('beforeinput',changed,true);active=null;}
  }
  chrome.runtime.onMessage.addListener((m,s,reply)=>{
    if(m.key!==pair.key)return;
    (async()=>{
      if(m.op==='stop' && active && m.id===active.id){
        active.cancelled=true;if(toolbar())(action('Stop')||action('Stop Generation'))?.click();return {ok:true};
      }
      check();
      if(m.op==='probe')return {ok:true};
      if(m.op==='run')return run(m);
      throw Error('Unknown request.');
    })().then(reply,e=>reply({error:e instanceof SyntaxError?'Invalid website receipt. No automatic resend.':e.message}));return true;
  });
  async function bind(){
    if(!chrome.runtime?.id)return;
    if(toolbar() && !bound){try{await send('bind');bound=true;}catch{}}
    if(!toolbar())bound=false;
    setTimeout(bind,2000);
  }
  void bind();
})()
