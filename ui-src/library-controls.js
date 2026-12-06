// Standalone Library controls. Keep original command nodes and handlers intact.
(() => {
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if (!root || document.documentElement.dataset.naiStandalone!=='1' || root.naiLibraryMenu) return;
  const byId=id=>root.getElementById(id);
  const bar=root.querySelector('.right .toolbar');
  if(!bar)return;
  const style=document.createElement('style');
  style.textContent=`
    .right {container-type:inline-size}
    .right .panel-head {padding:8px 11px}
    .right .panel-head .row {gap:6px}
    .right .panel-head:has(#status.naiOnline) .row:before {
      content:"";border-radius:50%;background:#68dfbd;box-shadow:0 0 0 3px #68dfbd17;
      width:8px;height:8px;flex:none;margin:0 5px 0 3px
    }
    #status.naiOnline {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);margin:0}
    .right #mediaModes {padding:2px;gap:2px;border-radius:9px;background:#0f1228;border:1px solid #303555}
    .right #mediaModes button {padding:6px 11px;border-color:transparent;border-radius:6px}
    .right #mediaModes button:not(.active):not(:hover) {background:transparent;color:#c0c5e3}
    .right .panel-head .row {flex-wrap:wrap}
    .right .panel-head #characterSelect {flex:1 1 135px;min-width:100px}
    .right #categories {align-items:center;padding:7px 10px 5px;gap:4px}
    .right #categories>.cat {padding-inline:6px;white-space:nowrap}
    #naiFlagViews {flex:none;width:32px;height:29px;border-radius:15px;padding:0;
      border-color:#393e68;background:#202449;color:#e0e3fa;font:700 17px/1 system-ui}
    #naiFlagViews:after {display:none}
    #naiFlagViews:hover {background:#353a6e}
    #naiFlagViews[aria-expanded=true],#naiFlagViews.active {background:#6155d9;border-color:#9186ff;color:white}
    #naiFlagViewsPanel .cat {border-radius:7px}
    #naiFlagViewsPanel .cat.active {background:#413b79}
    #naiFlagViewsPanel .cat.active:after {content:'✓';float:right}
    .right #customCategories {padding:0 10px 4px;gap:5px}
    .right #customCategories:empty {display:none}
    .right #customCategories>.cat {color:#afe0da;background:#142433;border-color:#2b4b55}
    .right #customCategories>.cat:hover {background:#1c3844;border-color:#4f827f;color:#ecfffc}
    .right #customCategories>.cat.active {background:#88d9ca;border-color:#aff1e5;color:#0c242d}
    .right .toolbar {align-items:center;gap:6px;padding:6px 10px 9px}
    .right .toolbar>.naiSearchField {min-width:125px;flex:1 1 145px}
    .right .toolbar>button {white-space:nowrap;padding:8px 10px}
    .right .toolbar>#naiResumeRapid:disabled,.right .toolbar>#naiResumeRapid[hidden]{display:none!important}
    .right .toolbar>#naiBattlesBtn {background:#27234b;border-color:#6c61ae;color:#e1dcff}
    .naiLibTrigger {display:inline-flex;align-items:center;justify-content:center;gap:7px}
    .naiLibTrigger:after {content:'';width:5px;height:5px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:translateY(-1px) rotate(45deg);opacity:.8}
    .naiLibTrigger[aria-expanded=true] {background:#413c7b;border-color:#958bff}
    .naiLibPopup {position:fixed;inset:auto;margin:0;padding:6px;overflow:auto;box-sizing:border-box;
      width:222px;max-width:calc(100vw - 16px);border:1px solid #484d77;border-radius:12px;
      background:#1b1e3b;color:#f4f4ff;box-shadow:0 12px 32px #04061788;font:12px system-ui}
    .naiLibPopup:not(:popover-open){display:none!important}
    .naiLibPopup:popover-open {display:flex;flex-direction:column;gap:3px}
    .right .naiLibPopup button {font:600 12px system-ui!important;min-height:33px;padding:7px 10px!important;
      text-align:left;background:transparent;border:1px solid transparent;white-space:normal}
    .right .naiLibPopup button:is(:hover,:focus-visible) {background:#333862}
    .right .naiLibPopup button[aria-pressed=true] {background:#413b79}
    .right .naiLibPopup button[aria-pressed=true]:after {content:'✓';float:right}
    .right .naiLibPopup label {display:flex;gap:8px;align-items:center;justify-content:space-between;padding:4px 9px;color:#d2d5ef}
    .right .naiLibPopup #naiUpdateStatus {border-top:1px solid #393d62;padding:8px 9px 1px!important;margin-top:3px}
    .right .naiLibPopup #naiUpdateStatus button {min-height:26px;padding:2px 0!important;font-size:11px!important;color:#cac1ff}
    .right #grid .naiSetBreadcrumb {padding:7px 6px;gap:6px;border-top:1px solid #303455}
    .right #grid .naiSetBreadcrumb button {font-size:11px!important;min-height:29px}
    .right #grid .naiSetBreadcrumb .naiSetTitle {min-width:min(175px,100%);font-size:13px}
    .right #grid .naiSetBreadcrumb>.naiSetFavorite {font:18px/1 system-ui!important;padding:3px 6px!important}
    .right #grid .naiSetBreadcrumb>.naiSetSubnav {display:flex;gap:6px;align-items:center;flex-wrap:wrap;flex:1 0 100%;min-width:0}
    .naiSetSubnav select {width:auto;max-width:100%;padding:5px 8px;font-size:11px;height:30px}
    .naiSetSubnav .naiSetReminders {margin-left:auto}
    .naiSetSubnav .naiSetReminders .muted {font-size:11px;margin-right:3px}
    .right #grid #naiSetMore {font-size:15px!important;line-height:1!important}
    .right #grid #naiSetMore:after {display:none}
    .right #grid #naiArrangeSet[aria-pressed=true]{background:#6155d9}
    .right #grid .naiSetBrowserActions {align-items:center}
    .right #grid .naiSetBrowserActions #naiCreateSet {background:#5148af}
    @container (max-width:560px) {
      .right .panel-head .row {gap:4px}
      .right .panel-head #characterSelect {flex-basis:98px;min-width:82px}
      .right #mediaModes button {padding-inline:8px}
      .right .panel-head .row>button {padding-inline:7px}
      .right #grid .naiSetSubnav .naiSetReminders .muted {display:none}
      .right #grid .naiSetSubnav select {width:108px}
      .right #grid .naiSetSubnav {gap:4px}
      .right #grid .naiSetSubnav .naiSetReminders {gap:4px}
      .right #grid .naiSetSubnav button {padding-inline:6px!important}
      .right #grid .naiSetSubnav .naiSetReminders {margin-left:0}
      .right #grid .naiSetBreadcrumb .naiSetTitle {flex-basis:calc(100% - 112px)}
      .right .toolbar {gap:5px}
      .right .toolbar>button {padding:7px 8px}
    }
    @media (max-height:650px) { .right .panel-head{padding-block:4px} }
  `;
  root.append(style);
  // Native popovers provide Escape, light dismissal and keyboard focus restoration.
  function menu(parent,id,text,label=text){
    const trigger=document.createElement('button'),popup=document.createElement('div');
    trigger.id=id;trigger.type='button';trigger.className='naiLibTrigger';trigger.textContent=text;
    trigger.setAttribute('aria-label',label);trigger.setAttribute('aria-expanded','false');
    popup.id=id+'Panel';popup.className='naiLibPopup';popup.popover='auto';
    popup.setAttribute('role','group');popup.setAttribute('aria-label',label);
    trigger.popoverTargetElement=popup;trigger.setAttribute('aria-controls',popup.id);
    function place(){
      const r=trigger.getBoundingClientRect(),below=innerHeight-r.bottom-14,above=r.top-14;
      const up=below<popup.scrollHeight && above>below;
      popup.style.maxHeight=Math.max(0,up?above:below)+'px';
      popup.style.left=Math.max(8,Math.min(innerWidth-popup.offsetWidth-8,r.right-popup.offsetWidth))+'px';
      popup.style.top=(up?r.top-popup.offsetHeight-5:r.bottom+5)+'px';
    }
    popup.addEventListener('toggle',()=>{
      const opened=popup.matches(':popover-open');
      trigger.setAttribute('aria-expanded',String(opened));
      if(opened){place();window.addEventListener('resize',place)}
      else window.removeEventListener('resize',place);
    });
    popup.addEventListener('click',e=>{
      if(e.target.closest('button') && !e.target.closest('#naiUpdateStatus') && popup.matches(':popover-open'))popup.hidePopover();
    },true);
    parent.append(trigger,popup);
    return {trigger,popup};
  }
  root.naiLibraryMenu=menu;
  byId('characterSelect').after(byId('mediaModes'));
  const status=byId('status');
  function connected(){
    const ok=status.textContent.trim()==='Local library connected' && !status.classList.contains('bad');
    status.classList.toggle('naiOnline',ok);
    status.parentElement.querySelector('.row').title=ok?'Local library connected':'';
  }
  new MutationObserver(connected).observe(status,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:['class']});
  connected();
  if(byId('naiBattlesBtn')){
    byId('naiCollectionBtn')?.remove();
  }
  const view=menu(bar,'naiLibView','View').popup;
  const columns=byId('naiThumbColumns'),rank=byId('naiRankBadges');
  if(columns){const label=document.createElement('label');label.append('Thumbnails',columns);view.append(label)}
  if(rank)view.append(rank);
  const tools=menu(bar,'naiLibTools','Tools').popup;
  if(byId('naiProjectTools'))tools.append(byId('naiProjectTools'));
  const updates=byId('naiUpdateStatus');
  if(updates){
    const apply=updates.querySelector('button');
    const syncUpdate=()=>{
      if(apply.hidden){if(updates.parentElement!==tools)tools.append(updates)}
      else if(updates.parentElement!==status.parentElement)status.after(updates);
    };
    new MutationObserver(syncUpdate).observe(apply,{attributes:true,attributeFilter:['hidden']});
    syncUpdate();
  }
  // Keep the original category buttons, their counts and click handlers inside the popover.
  // renderCategories replaces the entire row whenever a view or character changes.
  const categories=byId('categories');
  const flags=menu(categories,'naiFlagViews','⋯','More image views');
  function syncFlags(){
    const anchor=categories.querySelector('[data-cat="purgatory"]');
    const items=[...categories.querySelectorAll('[data-cat="needs_replacement"],[data-cat="flagged_removal"]')];
    if(!anchor || !items.length){
      flags.trigger.remove();flags.popup.remove();
      return;
    }
    if(anchor.nextElementSibling!==flags.trigger)anchor.after(flags.trigger,flags.popup);
    if(items.some(item=>item.parentElement!==flags.popup))flags.popup.replaceChildren(...items);
    const shown=items.filter(item=>!item.classList.contains('hidden'));
    flags.trigger.classList.toggle('hidden',shown.length===0);
    const active=shown.find(item=>item.classList.contains('active'));
    flags.trigger.classList.toggle('active',!!active);
    const label=shown.map(item=>item.textContent).join(' · ');
    flags.trigger.title=label;
    flags.trigger.setAttribute('aria-label',active?'Current view: '+active.textContent+'. More image views':'More image views: '+label);
  }
  const flagWatcher=new MutationObserver(syncFlags);
  flagWatcher.observe(categories,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});
  syncFlags();
  // The Set manager is mounted on demand when the library finishes loading.
  function syncManager(){
    const manage=byId('naiManageSetsBtn');
    if(manage && manage.parentElement!==tools){manage.textContent='Manage Sets';tools.prepend(manage)}
  }
  new MutationObserver(syncManager).observe(bar,{childList:true});
  syncManager();
})();
