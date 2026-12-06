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
  function eligible(){
    const frame=document.querySelector('iframe[name="suite-Writing"]');
    if(!frame || frame.closest('[hidden]'))return false;
    const doc=frame.contentDocument;
    return !!doc?.getElementById('web-status') && doc.documentElement.dataset.link===pair.key;
  }
  let running=false,held=false,leaving=false,release,timer,requested=false;
  const peers=new BroadcastChannel('suite-owner-'+pair.key);
  let yieldToPeer=false;
  peers.onmessage=()=>{
    if(document.hidden && held && !active){yieldToPeer=true;kick();}
  };
  async function collect(id){
    const answer=await chrome.runtime.sendMessage({key:pair.key,op:'collect',id});
    if(answer?.pending)return;
    if(!answer || answer.id!==id)throw Error('Waiting for the original linked document.');
    if(answer.error)await call('fail',{id,note:answer.error.slice(0,210)});
    else if(answer.text)await call('result',answer);
    else throw Error('Missing website result.');
    active=null;stopping=false;
    await relay({op:'ack',id}).catch(()=>{});
  }
  chrome.runtime.onMessage.addListener((m,s,reply)=>{
    if(m.key!==pair.key || !held)return;
    if(m.op==='available'){
      reply({ok:true});kick();return;
    }
    if(!active || active!==m.id || !['backup','permit'].includes(m.op))return;
    call(m.op,{id:m.id,text:m.text}).then(reply,()=>reply({error:'The Suite did not authorize this operation.'}));
    return true;
  });
  async function poll(){
    if(leaving || !chrome.runtime?.id || !held)return;
    if(running){requested=true;return;}
    running=true;requested=false;clearTimeout(timer);
    try{
      if(!active && (!eligible() || yieldToPeer)){
        if(connected)await call('disconnect').catch(()=>{});
        connected=false;held=false;release();return;
      }
      if(!connected){
        await relay({op:'bind'});
        await relay({op:'probe'});
        await call('connect',{version:110});connected=true;
      }
      if(!active)await relay({op:'probe'});
      const job=await call('poll');
      if(job.id){
        active=job.id;
        // A run acknowledgement can be lost. Never repeat the run.
        const ack=await chrome.runtime.sendMessage({...job,op:'run',key:pair.key});
        if(ack?.rejected){
          await call('fail',{id:job.id,note:ack.error.slice(0,210)});
          active=null;
        }
      }else if(job.collect){
        active=job.collect;
        if(job.cancel && !stopping){stopping=true;await relay({op:'stop',id:job.cancel});}
        await collect(job.collect);
      }else{active=null;stopping=false;}
    }catch{
      // The host can still collect the original result after a transport gap.
      if(connected && !active)await call('disconnect').catch(()=>{});
      connected=false;
    }finally{
      running=false;
      if(chrome.runtime?.id && !leaving)
        timer=setTimeout(kick,requested?0:active?500:connected?1500:2500);
    }
  }
  let acquiring=false;
  function kick(){
    if(leaving || !chrome.runtime?.id)return;
    if(held){void poll();return;}
    if(acquiring || !eligible())return;
    acquiring=true;
    if(!document.hidden)peers.postMessage('writing');
    void navigator.locks.request('suite-writing-'+pair.key,{ifAvailable:true},async lock=>{
      if(!lock || leaving || !eligible())return;
      held=true;yieldToPeer=false;
      await new Promise(resolve=>{release=resolve;void poll();});
    }).finally(()=>{
      acquiring=false;
      if(!leaving && chrome.runtime?.id)timer=setTimeout(kick,document.hidden?3500:750);
    });
  }
  window.addEventListener('pagehide',()=>{
    leaving=true;clearTimeout(timer);held=false;release?.();
    if(!connected || !key)return;
    connected=false;
    void fetch('/api/writing/web-disconnect',{method:'POST',keepalive:true,
      headers:{'Content-Type':'application/json','X-Suite-Request':key},
      body:JSON.stringify({name:pair.key,token:owner})}).catch(()=>{});
  });
  window.addEventListener('pageshow',()=>{leaving=false;kick();});
  document.addEventListener('visibilitychange',kick);
  document.addEventListener('suite-pulse',kick);
  // The host sends a pulse via its existing event stream even when Edge
  // coalesces page timers. A tab that never loaded Writing cannot own the lock.
  kick();
})()
