// Show activity for long interactive requests, including work inside modal dialogs.
const workbenchProgress = (() => {
 const waiters = new Map();
 let ticker, panel;
 const elapsed = seconds => Math.floor(seconds/60)+'m '+String(Math.floor(seconds%60)).padStart(2,'0')+'s';
 function draw(){
  const next=waiters.values().next().value;
  if(!next){
   clearInterval(ticker);ticker=null;
   panel?.remove();panel=null;
   return;
  }
  const parent=document.fullscreenElement || [...document.querySelectorAll('dialog[open]')].at(-1) || document.body;
  if(!panel){
   panel=document.createElement('div');
   panel.id='workbenchActivity';
   panel.style.cssText='position:fixed;inset:auto 22px 20px auto;z-index:2147483640;max-width:calc(100vw - 44px);width:310px;padding:12px 16px;border:1px solid #465666;border-radius:12px;color:#edf3f7;background:#19232d;box-shadow:0 6px 25px #0006;pointer-events:none;font:14px/1.45 Segoe UI,system-ui';
   const label=document.createElement('span'),clock=document.createElement('span'),bar=document.createElement('progress');
   label.setAttribute('role','status');clock.style.float='right';
   bar.style.cssText='display:block;width:100%;height:8px;accent-color:#80d7be;margin:8px 0 0';
   panel.append(label,clock,bar);
  }
  if(panel.parentNode!==parent)parent.append(panel);
  if(panel.firstChild.textContent!==next.label){
   panel.firstChild.textContent=next.label;
   panel.lastChild.setAttribute('aria-label',next.label);
  }
  panel.children[1].textContent=elapsed((performance.now()-next.start)/1000);
 }
 async function track(url, fn){
  const path=String(url).split('?')[0].split('/').pop();
  if(['state','progress','match-progress','status','session','video-results','draft','pick'].includes(path))return fn();
  const label=({'likely-groups':'Finding matching photos','related':'Finding suggestions','transfer-preview':'Preparing import',
    'checkpoint-preview':'Checking the saved files','checkpoint-restore':'Restoring both apps',
    'checkpoint-create':'Saving both apps',
    'scan':'Starting scan','index':'Preparing analysis','prepare-matches':'Preparing matches','collections':'Loading collections',
    'search':'Searching photos','preview':'Preparing preview','save':'Saving changes','page':'Loading photos',
    'folders':'Reading folders','compare':'Comparing photos','refresh':'Refreshing collection'})[path] || 'Working…';
  const start=performance.now(), key=Symbol();
  const delay=setTimeout(()=>{
   if(document.querySelector('progress[data-job]:not([hidden])'))return;
   waiters.set(key,{label,start});draw();ticker ||= setInterval(draw,1000);
  },600);
  try{return await fn()}
  finally{clearTimeout(delay);if(waiters.delete(key))draw()}
 }
 return {track,elapsed};
})();
