// Standalone Library actions. Keep less common operations off the browsing toolbar.
(() => {
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root?.naiLibraryMenu)return;
  const id=key=>root.getElementById(key),grid=id('grid'),tools=id('naiLibToolsPanel');
  const library=()=>root.naiGetLibrary(),owner=()=>id('characterSelect').value;
  const item=mid=>root.naiFindMedia(mid,library());
  function add(parent,tag,text=''){
    const el=document.createElement(tag);
    el.textContent=text;
    parent.append(el);
    return el;
  }
  function button(parent,key,label,fn){
    const el=add(parent,'button',label);
    el.type='button';el.id=key;el.onclick=fn;
    return el;
  }
  const style=add(root,'style');
  style.textContent=`
    .naiLibPopup#naiSetFiltersPanel label {display:grid;gap:5px;justify-content:stretch}
    #naiSetFiltersPanel label select {width:100%;max-width:100%}
    #naiSetFiltersPanel {min-width:min(245px,85vw)}
    #naiDeleteOpenSet {color:#ffb3bc}
    .naiReviewedLabel,.naiDeleteOption {display:flex;align-items:center;gap:5px;cursor:pointer}
    .naiReviewedLabel {font-size:12px;white-space:nowrap}
    .naiReviewedLabel input,.naiDeleteOption input,#naiLibViewPanel input {width:auto;accent-color:#8073fa}
    .naiSetQuick label.naiDeleteOption {flex-direction:row;color:#ffb5b8;font-size:14px;padding:8px 0}
    .naiMergeCovers {display:grid;grid-template-columns:1fr 1fr;gap:14px}
    .naiMergeCovers div {display:grid;gap:4px;background:#101329;padding:8px;border-radius:8px}
    .naiMergeCovers span {font-size:12px;color:#babde0}
    .naiMergeCovers img {width:100%;height:100px;object-fit:contain}
    .naiDeleteOption[hidden],#naiBulk[hidden],#naiBulk select[hidden] {display:none!important}
    .naiRemovalPreview {display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:8px;overflow:auto;max-height:32vh}
    .naiRemovalPreview div {overflow-wrap:anywhere;font-size:11px}
    .naiRemovalPreview img {width:100%;height:95px;object-fit:contain;background:#0a0d1d}
    .naiPlan {line-height:1.45;overflow-wrap:anywhere}
    .naiPlan select {display:block;width:100%;margin:6px 0}
    .naiInfo {background:#151932;color:#f3f3ff;border:1px solid #4e557e;border-radius:12px;padding:20px;width:min(390px,86vw);font:14px/1.5 system-ui}
    .naiInfo::backdrop {background:#040718aa}
    .naiInfo h2 {font-size:18px;margin:0 0 12px}
    .naiInfo p {color:#c4c9e4}
    .naiInfo div>div {display:flex;justify-content:space-between;padding:4px 0;gap:8px}
    .naiInfo button {float:right;margin-top:12px}
    #naiBulk {display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px;font-size:12px;background:#20274a}
    #naiBulk input {min-width:90px;flex:1;max-width:200px;padding:6px 9px;border-radius:6px;background:#10142a;border:1px solid #535a86;color:#f3f4ff}
    #grid .tile.naiPicked .naiPickMain{visibility:hidden}
    #naiBulk [hidden] {display:none!important}
    #naiBulk #naiCancelImages {order:5;margin-left:auto}
    #naiBulk #naiMakeCard {background:#574bbe}
    #naiBulk progress {width:85px;accent-color:#968bff}
    #naiBulk [role=status] {color:#ffe1b6}
    #naiBulk select {width:auto;min-width:75px;max-width:175px;flex:1}
    #grid .tile.naiPicked {box-shadow:inset 0 0 0 3px #afa4ff;outline:3px solid #afa4ff;outline-offset:-3px}
    #grid .tile.naiPicked::after {content:attr(data-pick-order);position:absolute;inset:5px auto auto 50%;transform:translateX(-50%);color:white;background:#5649cc;border:1px solid white;border-radius:50%;width:22px;text-align:center;line-height:22px;z-index:12}
  `;
  function info(title){
    const dialog=add(root,'dialog');dialog.className='naiInfo';
    dialog.setAttribute('aria-label',title);
    add(dialog,'h2',title);
    const body=add(dialog,'div');
    button(dialog,'','Close',()=>dialog.close());
    dialog.onclose=()=>dialog.remove();
    dialog.showModal();
    return body;
  }
  button(tools,'naiUndoActions','Undo history',()=>id('undoBtn').click());
  id('search').title='Search this view by name or saved outfit words. Try “black dress”. See Tools → Search help for filters.';
  button(tools,'naiSearchHelp','Search help',()=>{
    const body=info('Search photos');
    add(body,'p','Search within the current image view or open Set. Try black dress to find Sets and their media by saved Wardrobe wording. Combine words and filters to narrow the results.');
    add(body,'p','Sort by Photo date to browse oldest first. A tilde (~) marks an estimate. Sets use their earliest dated photo. Date searches match any member and never assign a date to the rest.');
    for(const s of ['date:2022','date:2022-11','before:2023','from:2022-11 to:2023-01','date:unknown','date:estimated','date:post','excluded:yes','set:"Blue Hour" excluded:no','category:"Summer" main:no','category:none replacement:yes','width:>2000 height:>=1500'])add(body,'div',s);
    add(body,'p','Reference exclusions are manual flags. They are separate from date rules and categories. Use category:"Old" to search your Old category. A Set button changes all its current photos.');
    add(body,'p','Use yes or no for flags. All shows Main photos only. For Sets, use Filters to find Sets without Main photos or with a specific image category.');
  });
  root.naiSearchTerms=(q,lib,within=null,plain=null)=>{
    const dates=root.naiDateSearch?.(q);
    const tests=dates?[dates.match]:[];
    const rest=(dates?dates.rest:q).toLowerCase().replace(/(?:^|\s)(main|favorite|replacement|excluded|old|category|set|width|height):("[^"]+"|\S+)/g,(term,key,raw)=>{
      const val=raw.replace(/^"|"$/g,'');
      if(key==='set'){
        const ids=matchingSets(lib,val);
        tests.push(m=>ids.has(m.id));
      }else if(key==='category'){
        const cats=lib.characters.find(c=>c.id===owner())?.categories||[];
        const ids=new Set(cats.filter(c=>c.name.toLowerCase()===val).map(c=>c.id));
        tests.push(m=>val==='none'?!m.categories?.length:m.categories?.some(c=>ids.has(c)));
      }else if(key==='width'||key==='height'){
        const match=/^(>=|<=|>|<|=)?(\d+)$/.exec(val);
        if(!match)return term;
        const [,op,n]=match;
        tests.push(m=>m[key]>0 && (op==='>'?m[key]>+n:op==='<'?m[key]<+n:op==='>='?m[key]>=+n:op==='<='?m[key]<=+n:m[key]===+n));
      }else{
        if(!['yes','no'].includes(val))return term;
        if(key==='excluded'||key==='old')tests.push(m=>m.media_type==='image'&&!!m.reference_old===(val==='yes'));
        else tests.push(m=>(key==='main'?m.in_all!==false:!!m[key==='favorite'?'favorite':'needs_replacement'])===(val==='yes'));
      }
      return ' ';
    }).trim();
    const outfits=rest&&root.naiOutfitSearch?.(lib,rest);
    if(!tests.length&&!outfits)return null;
    if(rest){
      const ids=tests.length?matchingSets(lib,rest):null;
      const links=new Map();
      if(outfits)for(const group of lib.sets||[]){
        if(!outfits.has(group.id)||(within&&group.id!==within))continue;
        for(const mid of group.media_ids||[])links.set(mid,group.character_id);
      }
      const literal=ids?m=>ids.has(m.id)||(m.original_name||'').toLowerCase().includes(rest)
        :plain||normalText(lib,rest);
      tests.push(m=>literal(m)||links.get(m.id)===m.character_id);
    }
    return m=>tests.every(test=>test(m));
  };
  function normalText(lib,text){
    const members=new Set((lib.sets||[]).filter(g=>(g.kind||'set')==='set'&&(g.name||'').toLowerCase().includes(text)).flatMap(g=>g.media_ids||[]));
    return m=>(m.original_name||'').toLowerCase().includes(text)||members.has(m.id);
  };
  function matchingSets(lib,text){
    return new Set((lib.sets||[]).filter(s=>[s.name,...(s.aliases||[])].some(name=>name?.toLowerCase().includes(text))).flatMap(s=>s.media_ids));
  }

  // Selection is bound to the saved snapshot that the user actually saw.
  const bar=document.createElement('div');bar.hidden=true;bar.id='naiBulk';grid.before(bar);
  const count=add(bar,'strong'),action=add(bar,'select'),category=add(bar,'select');
  action.setAttribute('aria-label','Image action');category.setAttribute('aria-label','Image category');
  for(const [key,on,off] of [['main','Add to Main','Remove from Main'],['reference_old','Exclude from references','Clear exclusion'],['favorite','Favorite','Unfavorite'],['needs_replacement','Needs replacement','Clear replacement flag'],['category','Add category','Remove category']]){
    action.append(new Option(on,key+'+'),new Option(off,key+'-'));
  }
  action.onchange=()=>category.hidden=!action.value.startsWith('category');
  const apply=button(bar,'naiApplyImages','Apply',save);
  const cancel=button(bar,'naiCancelImages','Cancel',end);
  const outfit=button(bar,'naiQueuePicked','Outfit queue',()=>{
    const target=root.naiOutfitTarget?.([...chosen]);
    if(target && !selection?.saving)root.naiOpenOutfitQueue(target);
  });
  const chosen=new Set();
  let selection=null,last=null;
  root.naiSelectingImages=()=>!!selection;
  // Only advance over our own queue-only writes, never an intervening media edit.
  root.naiAdvanceOutfitSelection=(before,after)=>{
    if(selection?.revision===before && library().revision===after)selection.revision=after;
  };
  const selectable=m=>m?.media_type==='image' && m.character_id===owner() && !m.in_review && !m.in_purgatory;
  const target=add(bar,'select');
  target.setAttribute('aria-label','Card Set');
  const name=add(bar,'input');
  name.setAttribute('aria-label','Trio title');
  name.maxLength=80;
  name.placeholder='Trio title';
  const showSet=button(bar,'naiShowCardSet','Show Set',async()=>{
    const ids=[...chosen], groupId=target.value;
    end();
    await root.naiOpenGroup(groupId);
    if(root.naiOpenGroupId()===groupId) startCards(ids);
  });
  const create=button(bar,'naiMakeCard','',saveCard);
  const message=add(bar,'span');
  message.setAttribute('role','status');
  const wait=add(bar,'progress');
  wait.setAttribute('aria-label','Saving selection');
  wait.hidden=true;
  target.onchange=()=>{name.value=target.selectedOptions[0].textContent.slice(0,80);};
  function groupsFor(ids){
    return root.naiCardTargets?.(ids,library(),root.naiOpenGroupId?.()) || [];
  }
  function startCards(ids=[]) {
    if (selection?.saving) return;
    if (selection) end();
    start();
    if (!selection) return;
    selection.cards=true;
    for(const id of ids) chosen.add(id);
    paint();
  }
  root.naiPickCardPhotos=()=>startCards();
  function cardActions() {
    const ids=[...chosen], groups=groupsFor(ids);
    const picking=!!selection?.cards;
    outfit.hidden=picking||!root.naiOutfitTarget?.(ids);
    action.hidden=apply.hidden=picking;
    category.hidden=picking || !action.value.startsWith('category');
    if (picking) count.textContent=ids.length===0?'Choose the first photo':
      ids.length===1?'Choose the second photo':ids.length===2?'Front → back · Pick a third for Trio':'Trio · 1 → 2 → 3';
    const prior=target.value;
    target.replaceChildren(...groups.map(g=>new Option(g.name,g.id)));
    if (groups.some(g=>g.id===prior)) target.value=prior;
    else if(groups.length)target.onchange();
    target.hidden=groups.length<2;
    showSet.hidden=!picking || !groups.length || !!root.naiOpenGroupId?.();
    name.hidden=ids.length!==3 || !groups.length;
    create.hidden=!groups.length || ids.length<2;
    create.textContent=ids.length===3?'Save Trio':'Save Duo';
    if(picking && ids.length && !groups.length) message.textContent='Choose available photos from one Set.';
  }
  async function saveCard(){
    if(!selection || selection.saving)return;
    const ids=[...chosen], group=groupsFor(ids).find(g=>g.id===target.value);
    if(!group || ids.length<2) return;
    if(ids.length===3 && !name.value.trim()){name.focus();return;}
    const draft=selection;
    draft.saving=true;
    draft.slot ||= crypto.randomUUID().replaceAll('-','');
    bar.inert=true;
    wait.hidden=false;
    message.textContent='Saving…';
    try {
      await root.naiCreateThumbnailCard(group,ids,name.value,draft.slot);
      if(selection===draft)end();
    } catch(error) {
      message.textContent=error.message;
    } finally {
      draft.saving=false;
      bar.inert=false;
      wait.hidden=true;
    }
  }
  grid.addEventListener('contextmenu',event=>{
    const tile=event.target.closest('.tile[data-id]');
    if (!tile || root.naiSetArranging?.() || !groupsFor([tile.dataset.id]).length) return;
    event.preventDefault();
    event.stopPropagation();
    if(selection?.cards) tile.click();
    else startCards([tile.dataset.id]);
  },true);

  function paint(){
    message.textContent='';
    count.textContent=chosen.size+' selected';
    cardActions();
    paintTiles();
  }
  function paintTiles(){
    apply.disabled=!chosen.size||!!selection?.saving;
    const order=new Map([...chosen].map((id,i)=>[id,i+1]));
    for(const tile of grid.querySelectorAll('.tile[data-id]')){
      const position=order.get(tile.dataset.id);
      tile.classList.toggle('naiPicked',!!position);
      if(position)tile.dataset.pickOrder=position;
      else delete tile.dataset.pickOrder;
    }
  }
  function end(){
    selection=null;last=null;chosen.clear();bar.hidden=true;paint();
  }
  function start(){
    if(selection||root.naiSetBrowserActive?.()||root.naiSetArranging?.())return;
    const char=library()?.characters.find(c=>c.id===owner());
    if(!char||![...grid.querySelectorAll('.tile[data-id]')].some(t=>selectable(item(t.dataset.id))))return;
    root.naiEndShortlistPicking?.();
    selection={character_id:owner(),revision:library().revision};
    category.replaceChildren(new Option('Choose category',''));
    for(const c of char.categories||[])if(c.media_type!=='video')category.append(new Option(c.name,c.id));
    action.selectedIndex=0;action.onchange();
    bar.hidden=false;paint();
  }
  const select=button(tools,'naiSelectImages','Select images',start);
  // Keep quick marking optional. The normal tile still opens the Set or viewer.
  style.textContent+=`
    #naiOldBar[hidden], #grid:not(.tagOld) .naiOldChip:not(.isOld),
    #grid .naiSetSelect~.naiOldChip, #grid .naiPicked .naiOldChip {display:none!important}
    #naiOldBar {display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:6px 10px;font-size:12px;color:var(--ink,#eee)}
    #naiOldBar span {order:1;flex-basis:100%}
    #naiOldBar small {margin-left:auto}
    .app #grid button.naiOldChip {position:absolute;z-index:6;top:34px;left:4px;background:#24232ced;
      color:#fff;border:1px solid #ffffff60;padding:4px 7px!important;border-radius:6px;font:600 11px/1.1 system-ui;min-width:0;width:auto;height:auto}
    .app #grid button.naiOldChip.isOld {color:#281f0d;background:#f2d39b;border-color:#ffe9bd}
    .app #grid:not(.tagOld) button.naiOldChip {pointer-events:none;top:28px;font-size:9px;padding:2px 4px!important;max-width:calc(100% - 8px);overflow:hidden;white-space:nowrap}
    .app #grid.tagOld .naiSetTile :is(.naiSetCoverStatus,.naiSetReminders) {visibility:hidden}
    .app #grid.tagOld .naiSetTile button.naiOldChip {top:4px;left:auto;right:4px;max-width:calc(100% - 30px);padding:3px!important;font-size:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .app #grid.tagOld .tile button.naiOldChip {top:auto;bottom:5px;padding:4px!important}
    .app #grid.tagOld button.naiOldChip:hover {outline:2px solid white}
  `;
  const oldBar=add(grid.parentNode,'div');oldBar.id='naiOldBar';oldBar.hidden=true;grid.before(oldBar);
  add(oldBar,'strong','Reference exclusions');
  add(oldBar,'span','Set buttons affect every photo in the Set. Categories stay unchanged.');
  const feedback=add(oldBar,'small');feedback.setAttribute('role','status');
  button(oldBar,'naiFinishOld','Done',()=>setTagging(false));
  function setTagging(active){
    if(selection?.saving)return;
    if(active){end();root.naiEndShortlistPicking?.()}
    grid.classList.toggle('tagOld',active);oldBar.hidden=!active;feedback.textContent='';
    id('naiTagOld')?.setAttribute('aria-pressed',String(active));
    for(const chip of grid.querySelectorAll('.naiOldChip'))chip.tabIndex=active?0:-1;
  }
  root.naiToggleOld=()=>setTagging(oldBar.hidden);
  button(tools,'naiOldTools','Reference exclusions',()=>setTagging(true));
  id('characterSelect').addEventListener('change',()=>setTagging(false));
  root.naiOldPhotos=groups=>[...new Set(groups.flatMap(g=>g.media_ids||[]))].map(item).filter(m=>m?.media_type==='image');
  let oldWrites=Promise.resolve(),pendingOld=0;
  root.naiSaveOld=(photos,value,done)=>{
    if(!photos.length)return;
    feedback.textContent='Saving · '+(++pendingOld);
    oldWrites=oldWrites.then(()=>saveOld(photos,value,done));
    return oldWrites;
  };
  async function saveOld(photos,value,done){
    try{
      const snapshot=library();
      if(photos.some(m=>m.character_id!==owner()||item(m.id)?.sha256!==m.sha256))throw Error('These photos changed. Refresh and try again.');
      const result=await root.naiOutfitRequest('/api/images/edit-selection',{
        character_id:owner(),revision:snapshot.revision,ids:photos.map(m=>m.id),field:'reference_old',value,partial:true});
      done?.();
      await root.naiApplyLibraryPatch(result);
      feedback.textContent=result.changed+(value?' excluded from references':' cleared');
    }catch(e){feedback.textContent='';alert(e.message)}
    finally{if(--pendingOld)feedback.textContent='Saving · '+pendingOld}
  }
  root.naiOldChip=(tile,photos)=>{
    if(!photos.length||tile.querySelector('.naiOldChip'))return;
    const n=photos.filter(m=>m.reference_old).length,all=n===photos.length;
    const chip=add(tile,'button',all?'Excluded':n?'Mixed':'Exclude');
    chip.type='button';chip.className='naiOldChip'+(n?' isOld':'');
    chip.setAttribute('aria-pressed',all?'true':n?'mixed':'false');
    chip.title=(all?'Clear reference exclusion on ':'Exclude from references · ')+photos.length+(photos.length===1?' photo':' photos')+' · '+n+' manually excluded';
    chip.tabIndex=oldBar.hidden?-1:0;
    chip.onclick=e=>{e.preventDefault();e.stopPropagation();if(!oldBar.hidden)root.naiSaveOld(photos,!all)};
  };
  tools.addEventListener('beforetoggle',e=>{
    if(e.newState==='open')select.hidden=!!selection||root.naiSetBrowserActive?.()||root.naiSetArranging?.()||![...grid.querySelectorAll('.tile[data-id]')].some(t=>selectable(item(t.dataset.id)));
  });
  grid.addEventListener('click',e=>{
    const tile=e.target.closest('.tile[data-id]');
    if(!tile||(!selection&&!e.ctrlKey&&!e.metaKey))return;
    if(!selection)start();
    if(!selection)return;
    e.preventDefault();e.stopImmediatePropagation();
    const mid=tile.dataset.id;
    if(selection.saving||!selectable(item(mid)))return;
    let ids=[mid];
    if(e.shiftKey&&last){
      const all=root.naiViewerCollectionIds?.()||root.naiVisibleImageIds();
      const a=all.indexOf(last),b=all.indexOf(mid);
      if(a>=0&&b>=0)ids=all.slice(Math.min(a,b),Math.max(a,b)+1);
    }
    if(selection.cards){
      ids=[mid];
      if(!chosen.has(mid) && !groupsFor([...chosen,mid]).length){
        message.textContent=chosen.size===3?'Remove a pick before adding another.':'Pick available photos from the same Set. Duo and Trio photos are reserved.';
        return;
      }
    }
    const remove=chosen.has(mid);
    for(const i of ids)if(selectable(item(i)))remove?chosen.delete(i):chosen.add(i);
    last=mid;paint();
  },true);
  new MutationObserver(()=>{if(selection)paintTiles()}).observe(grid,{childList:true,subtree:true});
  for(const key of ['search','characterSelect'])id(key).addEventListener('input',()=>{if(selection)end()},true);
  root.addEventListener('click',e=>{
    if(selection&&e.target.closest('#categories,.naiSetBreadcrumb,.naiSetSubnav,#mediaModes,.right .toolbar')&&!e.target.closest('#naiLibToolsPanel'))end();
  },true);
  async function save(){
    if(!chosen.size||selection?.saving)return;
    if(!category.hidden&&!category.value){category.focus();return}
    const payload={character_id:selection.character_id,revision:selection.revision,ids:[...chosen],field:action.value.slice(0,-1),value:action.value.endsWith('+'),category:category.value};
    selection.saving=true;apply.disabled=cancel.disabled=true;
    try{
      const result=await root.naiOutfitRequest('/api/images/edit-selection',{...payload,partial:true});
      end();
      await root.naiApplyLibraryPatch(result);
    }catch(e){alert(e.message)}
    finally{cancel.disabled=false;if(selection){selection.saving=false;paint()}}
  }
})();
