'use strict';
importScripts('pair.js');
const session=chrome.storage.session;
async function send(role,m) {
  const link=(await session.get(role))[role];
  if(!link)throw Error('Open the linked working copy from Writing settings.');
  return chrome.tabs.sendMessage(link.tab,m,{documentId:link.doc});
}
chrome.runtime.onMessage.addListener((m,s,reply)=>{
  (async()=>{
    const role=s.origin===pair.origin?'desk':s.origin==='https://novelai.net'?'site':'';
    if(!role || s.frameId!==0 || !s.documentId || m.key!==pair.key)throw Error('Unrecognized Writing tab.');
    if(m.op==='bind') {
      await session.set({[role]:{tab:s.tab.id,doc:s.documentId}});
      if(role==='site')await chrome.storage.local.set({linked:pair.key});
      return {ok:true};
    }
    const pins=await session.get([role,'delivery','site']);
    const pinned=pins.delivery?.id===m.id && !!m.id;
    const pin=role==='site' && pinned?pins.delivery:pins[role];
    if(pin?.doc!==s.documentId || pin.tab!==s.tab.id)throw Error('Writing tab changed. Reopen the linked tabs.');
    const supported=role==='desk'?['probe','run','stop','collect','ack']:['backup','permit','settle','available'];
    if(!supported.includes(m.op))throw Error('Unknown website action.');
    if(m.op==='settle'){
      await new Promise(resolve=>setTimeout(resolve,300));
      return {ok:true};
    }
    if(m.op==='run'){
      if(!pins.site || pinned)throw Error('Request already assigned or editor missing.');
      await session.set({delivery:{...pins.site,id:m.id}});
      return chrome.tabs.sendMessage(pins.site.tab,m,{documentId:pins.site.doc});
    }
    if(['stop','collect','ack'].includes(m.op)){
      if(!pinned)throw Error('No matching delivery.');
      return chrome.tabs.sendMessage(pins.delivery.tab,m,{documentId:pins.delivery.doc});
    }
    if(m.op==='probe'){
      const state=await session.get(['site','opened']);
      if(!state.site && !state.opened && (await chrome.storage.local.get('linked')).linked===pair.key){
        // One background reopen on browser startup. Closing the copy intentionally
        // leaves it closed for the rest of this browser session.
        await session.set({opened:true});
        await chrome.tabs.create({url:pair.site,active:false});
      }
    }
    return send(role==='desk'?'site':'desk',m);
  })().then(reply,()=>reply({error:'Check sign-in and open the linked working copy from Advanced.'}));
  return true;
});
