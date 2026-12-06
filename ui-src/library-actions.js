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
    #naiBulk select {width:auto;min-width:75px;max-width:175px;flex:1}
    #grid .tile.naiPicked {box-shadow:inset 0 0 0 3px #afa4ff;outline:3px solid #afa4ff;outline-offset:-3px}
    #grid .tile.naiPicked::after {content:'✓';position:absolute;inset:5px auto auto 5px;color:white;background:#5649cc;border:1px solid white;border-radius:50%;width:22px;text-align:center;line-height:22px;z-index:12}
    .naiPeek {position:fixed;pointer-events:none;background:#0b0d20;box-shadow:0 10px 48px #0009;padding:7px;border:1px solid #5d6285;border-radius:10px;z-index:2147483645}
    .naiPeek img {display:block;object-fit:contain;width:100%;height:100%}
    .naiPeek span {position:absolute;right:12px;bottom:12px;background:#0a0c22db;color:#fff;padding:3px 8px;border-radius:8px}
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
  const bytes=n=>{
    const i=Math.min(4,Math.floor(Math.log(Math.max(1,n))/Math.log(1024)));
    return (n/1024**i).toFixed(i?1:0)+' '+['B','KiB','MiB','GiB','TiB'][i];
  };
  button(tools,'naiUndoActions','Undo history',()=>id('undoBtn').click());
  button(tools,'naiStorage','Storage',async()=>{
    const body=info('Library storage');
    body.textContent='Measuring files for all characters…';
    try{
      const {sizes,skipped,free}=await root.naiOutfitRequest('/api/storage-overview',null,{timeout:120000});
      body.replaceChildren();
      const row=(key,n)=>{const r=add(body,'div');add(r,'span',key);add(r,'strong',bytes(n))};
      row('Library total',Object.values(sizes).reduce((a,b)=>a+b,0));
      for(const [key,label] of Object.entries({originals:'Originals',thumbnails:'Thumbnails',retained:'Retained originals',backups:'Backups',other:'Other files'}))row(label,sizes[key]);
      row('Free on this drive',free);
      add(body,'p','Read-only estimate. Retained originals may be needed for Undo or replacement recovery.'+(skipped?' Skipped '+skipped+' inaccessible paths.':''));
    }catch(e){body.textContent=e.message}
  });
  id('search').title='Search within this view. See Tools → Search help for optional filters.';
  button(tools,'naiSearchHelp','Search help',()=>{
    const body=info('Search photos');
    add(body,'p','Search within the current image view or open Set. Combine words and filters to narrow the results.');
    for(const s of ['set:"Blue Hour" favorite:yes','category:"Summer" main:no','category:none replacement:yes','width:>2000 height:>=1500'])add(body,'div',s);
    add(body,'p','Use yes or no for flags. All shows Main photos only. For Sets, use Filters to find Sets without Main photos or with a specific image category.');
  });
  root.naiSearchTerms=(q,lib)=>{
    const tests=[];
    const rest=q.toLowerCase().replace(/(?:^|\s)(main|favorite|replacement|category|set|width|height):("[^"]+"|\S+)/g,(term,key,raw)=>{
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
        tests.push(m=>(key==='main'?m.in_all!==false:!!m[key==='favorite'?'favorite':'needs_replacement'])===(val==='yes'));
      }
      return ' ';
    }).trim();
    if(!tests.length)return null;
    if(rest){
      const ids=matchingSets(lib,rest);
      tests.push(m=>ids.has(m.id)||(m.original_name||'').toLowerCase().includes(rest));
    }
    return m=>tests.every(test=>test(m));
  };
  function matchingSets(lib,text){
    return new Set((lib.sets||[]).filter(s=>[s.name,...(s.aliases||[])].some(name=>name?.toLowerCase().includes(text))).flatMap(s=>s.media_ids));
  }

  // Selection is bound to the saved snapshot that the user actually saw.
  const bar=document.createElement('div');bar.hidden=true;bar.id='naiBulk';grid.before(bar);
  const count=add(bar,'strong'),action=add(bar,'select'),category=add(bar,'select');
  action.setAttribute('aria-label','Image action');category.setAttribute('aria-label','Image category');
  for(const [key,on,off] of [['main','Add to Main','Remove from Main'],['favorite','Favorite','Unfavorite'],['needs_replacement','Needs replacement','Clear replacement flag'],['category','Add category','Remove category']]){
    action.append(new Option(on,key+'+'),new Option(off,key+'-'));
  }
  action.onchange=()=>category.hidden=!action.value.startsWith('category');
  const apply=button(bar,'naiApplyImages','Apply',save);
  const cancel=button(bar,'naiCancelImages','Cancel',end);
  const chosen=new Set();
  let selection=null,last=null;
  root.naiSelectingImages=()=>!!selection;
  const selectable=m=>m?.media_type==='image' && m.character_id===owner() && !m.in_review && !m.in_purgatory;
  function paint(){
    count.textContent=chosen.size+' selected';
    apply.disabled=!chosen.size||!!selection?.saving;
    for(const tile of grid.querySelectorAll('.tile[data-id]'))tile.classList.toggle('naiPicked',chosen.has(tile.dataset.id));
  }
  function end(){
    selection=null;last=null;chosen.clear();bar.hidden=true;paint();
  }
  function start(){
    if(selection||root.naiSetBrowserActive?.()||root.naiSetArranging?.())return;
    const char=library()?.characters.find(c=>c.id===owner());
    if(!char||![...grid.querySelectorAll('.tile[data-id]')].some(t=>selectable(item(t.dataset.id))))return;
    hide();
    selection={character_id:owner(),revision:library().revision};
    category.replaceChildren(new Option('Choose category',''));
    for(const c of char.categories||[])if(c.media_type!=='video')category.append(new Option(c.name,c.id));
    action.selectedIndex=0;action.onchange();
    bar.hidden=false;paint();
  }
  const select=button(tools,'naiSelectImages','Select images',start);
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
    const remove=chosen.has(mid);
    for(const i of ids)if(selectable(item(i)))remove?chosen.delete(i):chosen.add(i);
    last=mid;paint();
  },true);
  new MutationObserver(()=>{if(selection)paint()}).observe(grid,{childList:true,subtree:true});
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
      await root.naiOutfitRequest('/api/images/edit-selection',payload);
      end();
      await root.naiReloadLibrary();
      root.naiRefreshCollectionView?.(library());
    }catch(e){alert(e.message)}
    finally{cancel.disabled=false;if(selection){selection.saving=false;paint()}}
  }

  // A single delayed preview reuses cached thumbnails. Never replace a saved cover.
  const prefs={};
  for(const [key,label] of [['image','Photo previews'],['set','Set previews']]){
    const row=add(id('naiLibViewPanel'),'label',label),box=add(row,'input');
    box.type='checkbox';box.id='naiPeek'+key;
    box.checked=prefs[key]=localStorage.getItem('nai.preview.'+key)!=='off';
    box.onchange=()=>{prefs[key]=box.checked;localStorage.setItem('nai.preview.'+key,box.checked?'on':'off');hide()};
  }
  let anchor=null,timer,panel;
  function hide(){
    clearTimeout(timer);panel?.remove();panel=null;anchor=null;
  }
  function preview(tile){
    if(!tile.isConnected||tile!==anchor||selection||root.naiSetArranging?.())return hide();
    const setId=tile.dataset.setId;
    const group=setId&&library().sets?.find(s=>s.id===setId);
    const mids=group?group.media_ids.filter(i=>{const m=item(i);return m?.media_type==='image'&&!m.in_review&&!m.in_purgatory}):[tile.dataset.id];
    if(!mids.length||item(mids[0])?.media_type!=='image')return hide();
    const rect=grid.getBoundingClientRect(),w=Math.min(420,rect.left-34),h=Math.min(innerHeight-50,500);
    if(w<165)return hide();
    panel=add(root,'div');panel.className='naiPeek';panel.setAttribute('aria-hidden','true');
    Object.assign(panel.style,{width:w+'px',height:h+'px',left:rect.left-w-27+'px',top:Math.max(8,Math.min(innerHeight-h-25,tile.getBoundingClientRect().top-h/3))+'px'});
    const img=add(panel,'img'),position=group?add(panel,'span'):null;
    let index=0;
    async function next(){
      const current=panel;
      if(!tile.isConnected||tile!==anchor||!current)return hide();
      await root.naiLoadThumbnail(mids[index],img);
      if(current!==panel)return;
      if(position)position.textContent=(index+1)+' / '+mids.length;
      if(mids.length>1){index=(index+1)%mids.length;timer=setTimeout(next,1250)}
    }
    next();
  }
  grid.addEventListener('pointerover',e=>{
    const tile=e.target.closest('.naiSetTile[data-set-id],.tile[data-id]');
    if(!tile||e.pointerType!=='mouse'||e.target.closest('button')||selection||!prefs[tile.dataset.setId?'set':'image'])return hide();
    if(anchor===tile)return;
    hide();anchor=tile;timer=setTimeout(()=>preview(tile),650);
  });
  grid.addEventListener('pointerout',e=>{if(anchor&&!anchor.contains(e.relatedTarget))hide()});
  for(const type of ['scroll','pointerdown','keydown','input'])root.addEventListener(type,hide,true);
  window.addEventListener('blur',hide);
  window.addEventListener('resize',hide);
})();
