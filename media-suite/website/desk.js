(()=>{
  'use strict';
  if(location.origin!==pair.origin || location.pathname!=='/' || window!==top)return;
  const owner=crypto.randomUUID();
  let key,active=null,connected=false,stopping=false;
  async function call(action,data={}) {
    if(!key)key=(await (await fetch('/api/session',{headers:{'X-Suite-Request':'session'}})).json()).token;
    const r=await fetch('/api/writing/web-'+action,{method:'POST',
      headers:{'Content-Type':'application/json','X-Suite-Request':key},
      body:JSON.stringify({...data,token:owner,name:pair.key})});
    if(!r.ok){if(r.status===403)key=null;throw Error('Writing link is unavailable.');}
    return r.json();
  }
  async function relay(m) {
    const a=await chrome.runtime.sendMessage({...m,key:pair.key});
    if(!a || a.error)throw Error(a?.error||'Website connection lost. Check the working copy.');
    return a;
  }
  async function write(job){
    active=job.id;
    try{
      const answer=await relay({...job,op:'run'});
      if(answer.id!==active || !answer.text)throw Error('No verified final response.');
      await call('result',answer);
    }catch(e){await call('fail',{id:job.id,note:e.message.slice(0,210)}).catch(()=>{});}
    finally{active=null;stopping=false;}
  }
  chrome.runtime.onMessage.addListener((m,s,reply)=>{
    if(m.key!==pair.key || !active || active!==m.id || !['backup','permit'].includes(m.op))return;
    call(m.op,{id:m.id,text:m.text}).then(reply,()=>reply({error:'The Suite did not authorize this operation.'}));
    return true;
  });
  async function poll(){
    try{
      const doc=document.querySelector('iframe[name="suite-Writing"]')?.contentDocument;
      if(!doc?.getElementById('web-status') || doc.documentElement.dataset.link!==pair.key){
        if(connected)await call('disconnect').catch(()=>{});
        connected=false;return;
      }
      if(!connected){
        await relay({op:'bind'});
        const status=await relay({op:'probe'});
        if(!status.ok)return;
        await call('connect');connected=true;
      }
      if(!active)await relay({op:'probe'});
      const job=await call('poll');
      if(job.id && !active)void write(job);
      if(job.cancel && job.cancel===active && !stopping){stopping=true;await relay({op:'stop',id:job.cancel});}
    }catch{
      if(connected)await call('disconnect').catch(()=>{});
      connected=false;
    }finally{if(chrome.runtime?.id)setTimeout(poll,active?450:connected?1500:2500);}
  }
  window.addEventListener('pagehide',()=>{
    if(!connected || !key)return;
    void fetch('/api/writing/web-disconnect',{method:'POST',keepalive:true,
      headers:{'Content-Type':'application/json','X-Suite-Request':key},
      body:JSON.stringify({name:pair.key,token:owner})}).catch(()=>{});
  });
  // Only one tab per Edge profile claims work. On close or restart the lock
  // releases with the document, even if the pagehide signal was lost.
  void navigator.locks.request('suite-writing-'+pair.key,async()=>{
    void poll();
    await new Promise(resolve=>window.addEventListener('pagehide',resolve,{once:true}));
  });
})()
