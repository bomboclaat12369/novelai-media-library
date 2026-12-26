// NovelAI Media Library v2.8.33: stable set-relative viewer numbering and Featured results
(() => {
  'use strict';

  const API = 'http://127.0.0.1:8765';
  const UI_STATE_KEY = 'nai-media-v1-ui';
  const host = document.getElementById('nai-media-host');
  const root = host?.shadowRoot;
  if (!root || document.documentElement.dataset.naiMediaV250 === '1') return;
  document.documentElement.dataset.naiMediaV250 = '1';

  const catWrap = root.getElementById('categories');
  const grid = root.getElementById('grid');
  const charSelect = root.getElementById('characterSelect');
  const searchInput = root.getElementById('search');
  const modalRoot = root.getElementById('modalRoot');
  const lightRoot = root.getElementById('lightRoot');
  const toolbar = root.querySelector('.right .toolbar');
  const counter = root.getElementById('counter');
  const prevBtn = root.getElementById('prevBtn');
  const nextBtn = root.getElementById('nextBtn');
  const randomBtn = root.getElementById('randomBtn');
  if (!catWrap || !grid || !charSelect || !searchInput || !modalRoot || !toolbar || !lightRoot) return;

  const RECENT_SET_ID = "__recent_set_items__";
  let recentOnlyOutsideMain = false, recentType = "image";
  // A Workbench receipt is a temporary view, never a saved Set or a date range.
  let latestImport = null;
  const isInMain = m => !!m && !m.in_review && !m.in_purgatory && (m.media_type==='video' ? m.in_videos!==false : m.in_all!==false);
  let library = null;
  let setsView = false;
  let favoriteSetsOnly = false;
  let videoPresence='any', collectionSort='default', setCategory='';
  let setPurgatory=false;
  let searchScope='files';
  const scopeSelect=document.createElement('select');scopeSelect.id='naiSearchScope';scopeSelect.setAttribute('aria-label','Search in');
  scopeSelect.innerHTML='<option value="sets">Sets</option><option value="files">Media</option>';scopeSelect.style.cssText='flex:0 0 65px;width:65px;min-width:65px;padding:7px 4px;font-size:11px';searchInput.before(scopeSelect);
  function syncSearchScope(){scopeSelect.value=searchScope;searchInput.placeholder=searchScope==='sets'?'Search Sets…':'Search filenames or set names…';searchInput.setAttribute('aria-label',searchScope==='sets'?'Search Sets':'Search media');}
  function defaultMediaSearch(){searchScope='files';syncSearchScope();}
  function defaultSetSearch(){searchScope='sets';syncSearchScope();}
  scopeSelect.onchange=()=>{
    if(setsView)rememberSetSearch();searchScope=scopeSelect.value;syncSearchScope();clearSetSearchFromMedia();
    if(searchScope==='files'&&setsView){setsView=false;openSetId=null;root.naiRenderNormalGrid(library);ensureControls();}
    else if(setsView)renderSetsView();else if(openSetId)renderOpenSet();
    searchInput.focus({preventScroll:true});
  };
  syncSearchScope();
  const setSearches=new Map();
  function rememberSetSearch(){
    const id=charSelect.value,value=searchInput.value||'';setSearches.set(id,value);
    try{sessionStorage.setItem('nai-set-search:'+id,value);}catch(_){}
  }
  function restoreSetSearch(){
    let value=setSearches.get(charSelect.value);
    if(value===undefined)try{value=sessionStorage.getItem('nai-set-search:'+charSelect.value);}catch(_){}
    searchInput.value=value||'';
  }
  const labelOf = () => 'Set';
  function collectionStats(s) {
    let images=0,videos=0,main=0,eligible=false;
    for (const id of new Set(s.media_ids || [])) {
      const m=mediaById(id);
      if (!m || m.in_review) continue;
      if (m.media_type==='video') videos++;
      else {
        images++;
        if (isInMain(m)) main++;
        else if (!m.in_purgatory && !m.needs_replacement && !m.flagged_for_removal) eligible=true;
      }
    }
    return {images,videos,main,eligible};
  }
  function counts(s) {
    const {images,videos,main}=collectionStats(s);
    const old=s.id===openSetId&&root.naiOldPhotos?root.naiOldPhotos([s]).filter(m=>m.reference_old).length:0;
    return [images && images+' image'+(images===1?'':'s'),images && main+' Main',
      videos && videos+' video'+(videos===1?'':'s'),old&&old+' excluded'].filter(Boolean).join(' · ') || 'Empty';
  }

  const ALICE_CHARACTER_ID = '744a53a2ad5b4aa59696ea97e7c645f4';
  let aliceSetSort = 'set-order';
  let openSetId = null;
  // A temporary place in the list, independent of selections and review status.
  let returnedSetId=null, returnedTile=null;
  function clearReturnMark(){
    returnedTile?.removeAttribute('aria-current');
    returnedSetId=returnedTile=null;
  }
  function markReturnedSet(tile,entry){
    if(returnedSetId && entry.value.id===returnedSetId && returnedTile!==tile){
      returnedTile?.removeAttribute('aria-current');
      returnedTile=tile;
      tile.setAttribute('aria-current','location');
    }
  }
  window.addEventListener('click',event=>{
    if(returnedSetId && !internalNavigation && !event.composedPath().includes(returnedTile))clearReturnMark();
  },true);
  function returnToSetList(setId,scrollTop){
    clearReturnMark();
    returnedSetId=setId;
    renderSetsView();
    const index=pendingOrder.indexOf(setId);
    if(index<0)clearReturnMark();
    root.naiVirtualGrid.restoreScroll(scrollTop,index);
  }
  function usesAliceSetSort(set) {
    return set?.character_id === ALICE_CHARACTER_ID && set.id !== RECENT_SET_ID;
  }
  let arranging=false,orderSaving=false,draggedId=null;
  const reminderFields = [['possible_duo', 'Possible Duo'], ['possible_evolution', 'Possible Evolution']];
  const searchText=s=>[s.name,...(s.aliases||[]),s.notes||'',...reminderFields.filter(([key])=>s[key]).map(([,label])=>label)].join(' ').toLowerCase();
  let internalNavigation = false;
  let internalSearch = false;
  let returnView = { categoryKey: 'all', search: '' };
  let syncQueued = false;
  let refreshQueued = false;
  const thumbUrls = new Map();
  let coverSaving = false;

  const style = document.createElement('style');
  style.id = 'nai-media-v250-style';
  style.textContent = `
    .naiSetCover216{position:absolute;top:5px;left:5px;z-index:3;padding:2px 5px!important;font-size:18px!important;line-height:1.2;background:rgba(8,10,25,.85)!important;color:#fff}
    #grid .tile .naiPickMain{position:absolute;top:5px;left:50%;transform:translateX(-50%);z-index:4;display:grid;place-items:center;min-width:19px;height:19px;box-sizing:border-box;padding:0 4px;color:#dcfff3;background:#12483df5;border:1px solid #71d7bd;border-radius:6px;font:700 12px system-ui;white-space:nowrap;pointer-events:none}
    #grid .naiShortlistActions{display:inline-flex;align-items:stretch}
    #grid .naiSetBreadcrumb:has(#naiShortlistPick[aria-pressed=true]){position:sticky;top:0;background:#13162d;z-index:12;box-shadow:0 3px 0 #13162d}
    #grid #naiShortlistOnly{border-radius:6px 0 0 6px}
    #grid #naiShortlistPick{border-radius:0 6px 6px 0;min-width:46px;margin-left:-1px}
    #grid .naiShortlistActions button[aria-pressed=true]{background:#17554a;border-color:#77ddc4;color:#defff6;z-index:1}
    #grid:has(#naiShortlistPick[aria-pressed=true]) .tile.libInsideSet:not(.naiPickEligible){opacity:.5;cursor:default}
    #grid:has(#naiShortlistPick[aria-pressed=true]) .tile.naiPickEligible:is(:hover,:focus-visible){outline:2px solid #9df7df;outline-offset:-2px}
    #grid:has(#naiShortlistPick[aria-pressed=true]) .tile.naiPickEligible:has(.naiPickMain){outline:3px solid #67e2bf;outline-offset:-3px}
    #grid:has(#naiShortlistPick[aria-pressed=true]) .tile .naiSetCover216{visibility:hidden}
    .naiSetCover216[aria-pressed="true"]{color:#ffdb66}
    .naiSetsCat { white-space:nowrap; }
    .naiSetTile .naiSetCoverStatus{position:absolute;top:4px;right:4px;z-index:3;padding:3px 4px;border-radius:4px;background:rgba(12,15,32,.9);color:#ffd78c;font:600 9px system-ui}
    .naiSetTile .naiSetFavorite{position:absolute;left:4px;top:4px;z-index:4;padding:2px 4px!important;background:rgba(12,15,32,.9);font:16px/1.1 system-ui!important;color:#ddd}
    .naiSetFavorite[aria-pressed="true"]{color:#ffdb66!important}
    .naiSetReminders{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
    .naiSetReminderBadge{border:1px solid #bba27366;border-radius:4px;padding:3px 6px;background:#30283aeF;color:#f4dca5;font:600 10px/1.3 system-ui}
    .naiSetTile>.naiSetReminders{position:absolute;right:4px;top:4px;z-index:4;pointer-events:none}
    .naiSetTile .naiSetReminderBadge{font-size:8px;padding:2px 3px}
    .naiSetHasReminders .naiSetCoverStatus{display:none}
    .naiReviewSetRow{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:10px 0;border-bottom:1px solid #45435a}
    .naiReviewSetRow>strong{flex:1;min-width:100px;overflow-wrap:anywhere}
    .naiHeldSetPreview{flex-basis:100%;display:flex;gap:4px;overflow:hidden}
    .naiHeldSetPreview img{width:48px;height:52px;object-fit:contain;background:#101221;border-radius:4px}
    .naiSetQuick .naiSetReminders{margin:8px 0}
    .naiSetQuick .naiSetReminders label{flex-direction:row;align-items:center;gap:7px}
    .naiSetBreadcrumb{flex-wrap:wrap}
    .naiSetBreadcrumb>.naiSetReminders{flex-basis:100%}
    .naiSetReminders button[aria-pressed="true"]{border-color:#c4a877;background:#443347;color:#ffe3a8}
    .naiSetTile .naiSetStack{display:none}
    .naiSetTile div.naiSetCount{top:auto;bottom:21px;left:4px;right:4px;min-width:0;width:auto;border-radius:4px}

    #naiManageSetsBtn { white-space:nowrap; }

    .naiSetTile {
      position:relative;
      aspect-ratio:1/1;
      border-radius:8px;
      overflow:hidden;
      background:#0e1025;
      border:1px solid rgba(255,255,255,.10);
      cursor:pointer;
    }
    .naiSetTile:hover { outline:1px solid rgba(124,112,255,.75); }
    .naiSetTile img { width:100%; height:100%; object-fit:cover; display:block; }
    .naiSetTile .naiSetFallback {
      position:absolute; inset:0; display:grid; place-items:center;
      font:700 22px system-ui; color:#9fa4d3; background:#161a38;
    }
    .naiSetTile .naiSetStack {
      position:absolute; top:4px; left:5px; z-index:2;
      padding:2px 5px; border-radius:5px; background:rgba(8,10,24,.78);
      font:700 10px/1.25 system-ui; color:#fff;
    }
    .naiSetTile .naiSetCaption {
      position:absolute; left:0; right:0; bottom:0; z-index:2;
      padding:16px 5px 5px;
      background:linear-gradient(transparent,rgba(4,5,14,.94));
      color:#fff; font:700 9px/1.15 system-ui;
      white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
      text-align:center;
    }
    .naiSetTile .naiSetCount {
      position:absolute; top:4px; right:5px; z-index:2;
      min-width:19px; padding:2px 5px; border-radius:999px;
      background:rgba(8,10,24,.82); color:#fff; text-align:center;
      font:700 9px/1.25 system-ui;
    }

    .naiSetBreadcrumb {
      grid-column:1/-1;
      min-height:34px;
      display:flex; align-items:center; gap:7px;
      padding:2px 3px 5px;
    }
    .naiSetBreadcrumb .naiSetTitle {
      flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
      font:700 12px system-ui; color:#ececff;
    }
    .naiSetBreadcrumb button { padding:5px 8px !important; font-size:10px !important; }

    .naiSetManagerBody {
      flex:1; min-height:0; display:grid;
      grid-template-columns:220px minmax(0,1fr);
      gap:12px; padding:12px;
    }
    .naiSetList {
      min-height:0; overflow:auto; border-right:1px solid rgba(255,255,255,.09); padding-right:10px;
    }
    .naiSetList button { width:100%; margin-bottom:6px; text-align:left; }
    .naiSetList button.active { background:#6155d9; border-color:#7268e5; }
    .naiSetEditor { min-width:0; min-height:0; display:flex; flex-direction:column; gap:9px; }
    .naiSetEditorTop { display:flex; flex-direction:column; gap:8px; align-items:stretch; flex-shrink:0; }
    .naiSetEditorTop label { display:flex; flex-direction:column; gap:4px; font:600 12px system-ui; }
    .naiSetEditorTop input,.naiSetEditorTop select { box-sizing:border-box; width:100%; min-width:0; }
    .naiSetEditorTop input { padding:9px 11px; border:1px solid rgba(255,255,255,.15); border-radius:7px; background:#101329; color:#fff; font:13px system-ui; }
    .naiSetEditorTop #naiDeleteSetBtn { align-self:flex-end; }
    .naiSetSearchRow {position:relative;display:flex;align-items:center;gap:7px;flex-wrap:wrap;flex-shrink:0;}
    .naiSetSearchRow input,.naiSetSearchRow select {box-sizing:border-box;min-width:0;width:auto;padding:7px 9px;border:1px solid rgba(255,255,255,.15);border-radius:7px;background:#101329;color:#fff;font:12px system-ui;}
    #naiGroupSearch {flex:1 1 180px;}
    #naiGroupMediaType {flex:0 1 140px;}
    #naiGroupCategory {flex:0 1 180px;max-width:210px;}
    #naiGroupFiltersBtn {padding:7px 9px;white-space:nowrap;}
    #naiGroupFilterPanel {position:absolute;right:0;top:calc(100% + 6px);z-index:30;width:300px;max-width:100%;box-sizing:border-box;padding:12px;border:1px solid #55547a;border-radius:8px;background:#191c35;box-shadow:0 8px 24px #0008;}
    #naiGroupFilterPanel[hidden] {display:none;}
    #naiGroupFilterPanel label {display:flex;align-items:center;justify-content:space-between;gap:8px;font:12px system-ui;margin-bottom:9px;}
    #naiGroupFilterPanel select {max-width:170px;flex:1 1 150px;}
    #naiGroupFilterPanel .naiFilterActions {display:flex;justify-content:space-between;gap:8px;}
    #naiGroupFilterPanel button {font-size:11px;padding:5px 9px;}
    .naiSetGallery {
      flex:1; min-height:0; overflow:auto; display:grid;
      grid-template-columns:repeat(6,minmax(0,1fr)); grid-auto-rows:max-content;
      gap:6px; align-content:start; padding:3px;
    }
    .naiSetPick {
      position:relative; aspect-ratio:1/1; overflow:hidden; border-radius:7px;
      border:1px solid rgba(255,255,255,.10); background:#0d1024; cursor:pointer;
    }
    .naiSetPick.selected { outline:2px solid #7c70ff; outline-offset:1px; }
    .naiSetPick.cover { box-shadow:inset 0 0 0 2px #f1ca58; }
    .naiSetPick img { width:100%; height:100%; object-fit:cover; display:block; }
    .naiSetPick .naiSetPickName {
      position:absolute; left:0; right:0; bottom:0; padding:12px 4px 3px;
      background:linear-gradient(transparent,rgba(3,5,14,.92)); color:#fff;
      font:600 8px/1.1 system-ui; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
      pointer-events:none;
    }
    .naiSetPick .naiSetPickCheck {
      position:absolute; top:4px; left:4px; min-width:18px; height:18px; padding:0 4px;
      display:grid; place-items:center; border-radius:5px; background:rgba(8,10,24,.82);
      color:#fff; font:700 10px/1 system-ui; pointer-events:none;
    }
    .naiSetPick .naiSetCoverBtn {
      position:absolute; top:3px; right:3px; width:22px; height:22px; min-width:22px;
      padding:0 !important; display:grid; place-items:center; border-radius:5px !important;
      font-size:12px !important; z-index:3;
    }
    .naiSetPick .naiOtherSetBadge {
      position:absolute; left:3px; top:27px; max-width:calc(100% - 6px); padding:2px 4px;
      border-radius:4px; background:rgba(74,50,29,.88); color:#ffdca8;
      font:600 7px/1 system-ui; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
      pointer-events:none;
    }
    .naiSetManagerFoot {
      display:flex; gap:8px; align-items:center; justify-content:flex-end;
      padding:10px 12px; border-top:1px solid rgba(255,255,255,.09);
    }

    .naiFullscreenThumbRow { display:flex !important; justify-content:center !important; }
    .naiFullscreenMarkerRail .naiFsThumb {
      width:50px !important; min-width:50px !important; max-width:50px !important;
      height:22px !important; padding:0 !important; border-radius:4px !important;
      display:flex !important; align-items:center !important; justify-content:center !important;
      text-align:center !important; font:700 9px/1 system-ui !important;
    }
  `;
  style.textContent+=`
    .naiSetQuick.naiSetToolsDialog{width:min(1000px,94vw);max-height:90vh;display:flex;flex-direction:column}
    .naiSetToolsDialog .modalBody{overflow:hidden;min-height:0;flex:1}
    .naiSetToolsDialog .modalHead,.naiSetToolsDialog .modalFoot{flex-shrink:0}
    #naiSetToolsList{min-height:0;overflow:auto;scrollbar-gutter:stable;scrollbar-width:thin;scrollbar-color:#626482 #171a31;display:flex;flex-direction:column;gap:8px;padding-right:6px;max-height:60vh}
    #naiSetToolsList::-webkit-scrollbar{width:8px}#naiSetToolsList::-webkit-scrollbar-thumb{background:#626482;border-radius:6px}#naiSetToolsList::-webkit-scrollbar-track{background:#171a31}
    .naiSetToolsRow{padding:12px;border:1px solid #44445c;border-radius:7px;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 16px;align-items:center;flex-shrink:0;box-sizing:border-box}.naiSetToolsRow>.muted{grid-column:1;overflow-wrap:anywhere}.naiSetToolsRow>.naiSetToolsActions{grid-column:2;grid-row:1/3}.naiSetToolsRow .naiSetToolsName{background:transparent;border:0;padding:0;justify-self:start;white-space:normal;font-size:14px}.naiSetToolsRow .naiSetToolsName:hover{text-decoration:underline}@media(max-width:650px){.naiSetToolsRow{grid-template-columns:minmax(0,1fr)}.naiSetToolsRow>.naiSetToolsActions{grid-column:1;grid-row:auto}}
    .naiSetToolsName{text-align:left;font-weight:600;overflow-wrap:anywhere}
    .naiSetToolsActions{display:flex;gap:6px;flex-wrap:wrap}
    .naiSetToolsActions button{font-size:11px}
    .naiSetSelect{position:absolute;left:5px;top:30px;z-index:5;width:20px!important;height:20px}
    .naiReviewActions{display:flex;align-items:center;gap:2px;border-radius:6px;background:#272944;padding-left:6px}
    .naiReviewActions label{color:#ffcf94}
    .naiReviewActions:has(input:checked) label{color:#91eed7}
    #grid #naiReviewedNext{background:transparent;border:none;font-size:15px!important;padding:2px 6px!important}
    #grid #naiOnlyNew[aria-pressed=true]{background:#5148af}
    #grid .naiSetSubnav .naiSetReminders .muted{display:none}
    #grid #naiReviewResume{margin-left:auto;color:#c4c8ec;background:transparent}
    #grid .naiNewSetPhoto{position:absolute;left:5px;bottom:5px;z-index:3;background:#503314;color:#ffe1a5;padding:3px 5px;border-radius:5px;font:600 11px system-ui;pointer-events:none}
    #grid .tile:has(.naiLibraryRank) .naiNewSetPhoto{bottom:37px}
    .naiSetBrowserActions{display:flex;gap:6px;flex-wrap:wrap;width:100%}
    .naiSetBreadcrumb{flex-wrap:wrap}
    .naiSetManagerBody{grid-template-columns:minmax(0,1fr)!important}
    .naiSetEditorTop label[hidden]{display:none}
    .naiShowSetMedia{display:flex;align-items:center;gap:7px;font:12px system-ui;flex-shrink:0}
    .naiShowSetMedia input{width:auto}
    .naiSetQuick{width:min(540px,94vw)}
    .naiSetQuick .modalBody{display:flex;flex-direction:column;gap:14px}
    .naiSetQuick label{display:flex;flex-direction:column;gap:6px;font:12px system-ui}
    .naiSetQuick input,.naiSetQuick select{box-sizing:border-box;min-width:0;width:100%;padding:9px;background:#101329;color:white;border:1px solid #494965;border-radius:6px}
    .naiSetQuick .naiCategoryChoices{max-height:260px;overflow:auto;display:flex;flex-direction:column;gap:7px}
    .naiSetQuick .naiCategoryChoices label{flex-direction:row;align-items:center;padding:7px;background:#232641;border-radius:6px}
    .naiSetQuick input[type=checkbox]{width:auto}
    .naiQuickLabel{font-weight:600}
    .naiSetDialogStatus{color:#ffe29b;font:12px system-ui}
    .naiCategoryCreate,.naiCategoryManageRow{display:flex;gap:7px;align-items:center}
    .naiCategoryCreate input,.naiCategoryManageRow input{flex:1;min-width:0}
    .naiCategoryCreate button,.naiCategoryManageRow button{white-space:nowrap;font-size:11px}
    #naiCategoryManagerList{display:flex;flex-direction:column;gap:8px;max-height:320px;overflow:auto}
  `;
  root.appendChild(style);

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
  }

  function gmRequest({method='GET', path, data=null, headers={}, responseType='text', timeout=120000}) {
    return new Promise((resolve, reject) => GM_xmlhttpRequest({
      method,
      url:`${API}${path}`,
      data,
      headers:{Origin:'https://novelai.net', ...headers},
      responseType,
      timeout,
      onload:res => {
        if (res.status >= 200 && res.status < 300) {
          if (responseType === 'blob') return resolve(res.response);
          const text = res.responseText || '';
          if (!text) return resolve(null);
          try { return resolve(JSON.parse(text)); } catch (_) { return resolve(text); }
        }
        let message = `Request failed (${res.status})`;
        try { message = JSON.parse(res.responseText || '{}').error || message; } catch (_) {}
        reject(new Error(message));
      },
      onerror:()=>reject(new Error('Could not connect to the local NovelAI Media Library program.')),
      ontimeout:()=>reject(new Error('The local media request timed out.')),
    }));
  }

  async function refreshLibrary() {
    library = await gmRequest({path:'/api/library'});
    if (!Array.isArray(library?.sets)) library.sets = [];
    return library;
  }

  // Opening a dialog needs current data, but usually the loaded copy is
  // still current. Never trust an unverified or optimistically reordered Set.
  async function refreshForSetEditor() {
    const snapshot=library, revision=snapshot?.revision;
    if(typeof revision==='string' && revision && !orderSaving){
      try{
        const latest=await gmRequest({path:'/api/library/revision',timeout:3000});
        if(latest?.revision===revision && library===snapshot && library.revision===revision && !orderSaving)return;
      }catch(_){ /* Older companions may only support the complete read. */ }
    }
    await refreshLibrary();
  }

  // Keep set collapsing and set-only navigation in sync with edits made from the
  // viewer, without waiting for a second manual refresh.
  root.naiSetsApplyLibrary216 = (snapshot, refresh=true) => {
    if (!snapshot) return;
    library = snapshot;
    if (!Array.isArray(library.sets)) library.sets = [];
    if(!refresh){ensureControls();return;}
    if (openSetId) renderOpenSet();
    else if (setsView) renderSetsView();
    else {
      ensureControls();
      collapseNormalGrid();
    }
  };

  function currentCharacter() {
    const id = charSelect.value || '';
    return (library?.characters || []).find(c => c.id === id) || null;
  }

  function mediaById(id) {
    return root.naiFindMedia(id,library);
  }

  function setsForCurrentCharacter(includeHeld=true) {
    const id = charSelect.value || '';
    return (library?.sets || []).filter(s => s.character_id === id && (s.kind || 'set') === 'set' && (includeHeld || !s.in_purgatory)).map(preferMainCover);
  }

  function preferMainCover(set){
    if(set?.cover_source==='auto'){
      const preferred=(set.media_ids||[]).filter(id=>{const m=mediaById(id);return m && m.media_type!=='video' && isInMain(m);});
      if(preferred.length && !preferred.includes(set.cover_media_id))set.cover_media_id=preferred[0];
    }
    return set;
  }

  function setById(id) {
    if(id===RECENT_SET_ID){
      if(latestImport){
        const ids=latestImport.owner===charSelect.value && latestImport.revision===library?.revision ? latestImport.ids : [];
        return {id,character_id:charSelect.value,name:'Latest import',media_ids:ids};
      }
      const ids=[...new Set(setsForCurrentCharacter(false).flatMap(s=>s.media_ids||[]))].filter(id=>mediaById(id)?.character_id===charSelect.value);
      ids.sort((a,b)=>(Date.parse(mediaById(b).set_added_at)||0)-(Date.parse(mediaById(a).set_added_at)||0) || a.localeCompare(b));
      return {id,character_id:charSelect.value,name:'Recent Set items',media_ids:ids};
    }

    const set=root.naiFindSet(id,library);return set && (set.kind || 'set')==='set' ? preferMainCover(set) : null;
  }

  root.naiViewerCollectionIds=()=>openSetId ? visibleSetIds(setById(openSetId)) : null;

  function availableSetIds(set) {
    const ids = (set?.media_ids || []).filter(id => {
      const m = mediaById(id);
      return m && m.character_id === set.character_id && (set.id===RECENT_SET_ID || !m.in_review);
    });
    const cover = ids.indexOf(set?.cover_media_id);
    const pinCover = set?.organizer_member_order !== 'post-v1' || set.cover_source === 'manual';
    if (cover > 0 && pinCover && !set.manual_order && !arranging) ids.unshift(ids.splice(cover, 1)[0]);
    return ids;
  }

  function replacementPhotosLast(items, set) {
    const pinnedId = set.cover_source === 'manual' ? set.cover_media_id : null;
    const moveLast = m => m && m.needs_replacement && (m.media_type || 'image') === 'image'
      && m.id !== pinnedId && !isInMain(m);
    const normal = [], replacements = [];
    for (const item of items) {
      if (moveLast(item)) {
        const partner = root.naiDuoPartner?.(item.id, library);
        if (!partner || moveLast(mediaById(partner.id))) {
          replacements.push(item);
          continue;
        }
      }
      normal.push(item);
    }
    return normal.concat(replacements);
  }

  function visibleSetIds(set){
    const q=String(searchInput.value || '').trim().toLowerCase();
    let items=availableSetIds(set).map(mediaById);
    if(newOnly && !arranging && set.id===openSetId) items=items.filter(item=>set.review_new_ids?.includes(item.id));
    if(shortlistOnly && !arranging && set.id===openSetId && set.id!==RECENT_SET_ID)
      items=items.filter(item=>picks(set)[item.id]);
    if(set?.id===RECENT_SET_ID){
      const type=latestImport?.type ?? recentType, outside=latestImport?.outside ?? recentOnlyOutsideMain;
      const names=new Map();for(const group of setsForCurrentCharacter())for(const id of group.media_ids||[])names.set(id,(names.get(id)||'')+' '+searchText(group));
      const plain=m=>String(searchScope==='sets' ? names.get(m.id)||'' : m.original_name||'').toLowerCase().includes(q);
      const match=q&&root.naiSearchTerms?.(q,library,null,plain)||plain;
      items=items.filter(m=>(type==='all'||(m.media_type||'image')===type)&&(!outside||!isInMain(m))&&(!q||match(m)));
    }else if(q){
      const plain=m=>String(m.original_name||'').toLowerCase().includes(q);
      items=items.filter(root.naiSearchTerms?.(q,library,set.id,plain)||plain);
    }
    items = root.naiApplyCombinedFilters?.(items,library) || items;
    const dateMode=usesAliceSetSort(set)?aliceSetSort:root.naiImageDateMode?.();
    if(!arranging && dateMode?.startsWith('photo_date') && set.id!==RECENT_SET_ID)
      return root.naiChronological(items,dateMode.endsWith('desc')?-1:1).map(m=>m.id);
    if (usesAliceSetSort(set) && !arranging && aliceSetSort !== 'set-order') {
      const pixels = m => (Number(m.width) || 0) * (Number(m.height) || 0);
      const direction = aliceSetSort === 'pixels-desc' ? -1 : 1;
      items = [...items].sort((a,b) => {
        const left = pixels(a), right = pixels(b);
        return Number(!left) - Number(!right) || direction * (left - right);
      });
    }
    return (arranging ? items : orderedPhotos(items,set)).map(m=>m.id);
  }
  function orderedPhotos(items,set) {
    if(set.id===RECENT_SET_ID && latestImport)return items;
    if (root.naiOrderDuos) items = root.naiOrderDuos(items,library);
    return set.id===RECENT_SET_ID ? items : replacementPhotosLast(items,set);
  }
  // Preserve the order the user saw, including offscreen tiles in a virtualized Set.
  // Keep the rest available when the Set view had a search or filter applied.
  root.naiCardPickerOrder = set => {
    const members = availableSetIds(set).map(mediaById);
    if (openSetId !== set.id) return root.naiSortLibraryMedia(members).map(item => item.id);
    return [...new Set([...visibleSetIds(set), ...set.media_ids])];
  };
  root.naiRefreshCollectionView=(snapshot)=>{if(snapshot)library=snapshot;if(openSetId){renderOpenSet();return true;}if(setsView){renderSetsView();return true;}return false;};

  function baseCatButtons() {
    return [...catWrap.querySelectorAll('.cat:not(.naiSetsCat):not(.naiReviewCat270)')];
  }

  function currentCategoryKey() {
    return uiState().categoryId || 'all';
  }

  function buttonForCategoryKey(key) {
    const buttons = baseCatButtons();
    if (key === 'all') return buttons[0] || null;
    if (key === 'favorites') return buttons[1] || null;
    if (key === 'videos') return buttons[2] || null;
    return [...root.querySelectorAll('.cat[data-cat]')].find(b=>b.dataset.cat===key) || buttons[0] || null;
  }

  function uiState() {
    try { return JSON.parse(localStorage.getItem(UI_STATE_KEY) || '{}') || {}; }
    catch (_) { return {}; }
  }

  function activeSelectedMediaId() {
    const state = uiState();
    const activeSlot = state.activeSlot === 1 ? 1 : 0;
    const ids = Array.isArray(state.slotMediaIds) ? state.slotMediaIds : [];
    return ids[activeSlot] || state.selectedMediaId || null;
  }

  function revokeThumb(mediaId) {
    root.naiInvalidateThumbnail?.(mediaId);
    const old = thumbUrls.get(mediaId);
    if (old) URL.revokeObjectURL(old);
    thumbUrls.delete(mediaId);
  }
  root.naiInvalidateSetThumb = revokeThumb;

  async function loadThumb(mediaId,img,force=false){
    if(force)revokeThumb(mediaId);
    return root.naiLoadThumbnail(mediaId,img);
  }

  // Small, task-specific dialogs keep organization separate from media selection.
  let selectingSets=false;
  const chosenSets=new Set();
  const postSet=(path,body)=>gmRequest({method:'POST',path,headers:{'Content-Type':'application/json'},data:JSON.stringify(body)});
  root.naiApplyLibraryPatch = async patch => {
    const snapshot = root.naiGetLibrary();
    if (!patch.revision || snapshot?.revision !== patch.previous_revision ||
        library?.revision !== patch.previous_revision) {
      await root.naiReloadLibrary();
      return;
    }
    const changed = new Map(patch.media.map(m=>[m.id,m]));
    const imageBoardChanged = patch.card_created || patch.media.some(m=>isInMain(m)!==isInMain(mediaById(m.id)));
    const groups = new Map(patch.sets.map(g=>[g.id,g]));
    if (changed.size) snapshot.media = snapshot.media.map(m=>changed.get(m.id) || m);
    snapshot.sets = snapshot.sets.map(g=>groups.get(g.id) || g);
    snapshot.revision = patch.revision;
    library = snapshot;
    if (changed.size) {
      root.naiRenderCategories();
      root.naiRefreshSelectedMetadata?.();
      root.naiReviewApplyLibrary270?.(snapshot,false);
      root.naiSetVisibilityApplyLibrary281?.(snapshot,false);
    }
    root.naiRenderNormalGrid(snapshot);
    if (imageBoardChanged) root.naiRefreshImageRanks?.();
  };

  async function applySetChanges(){
    await refreshLibrary();root.naiRenderNormalGrid(library);root.naiRefreshSelectedMetadata?.();
  }
  function setDialog(title,body,saveText='Save changes'){
    const wrap=document.createElement('div');wrap.className='modalWrap';
    wrap.innerHTML=`<div class="modal naiSetQuick"><div class="modalHead"><div class="modalTitle"></div><button data-close aria-label="Close">×</button></div><div class="modalBody">${body}<div class="naiSetDialogStatus" role="status"></div></div><div class="modalFoot"><button data-close>Cancel</button><button class="primary" data-save>${saveText}</button></div></div>`;
    wrap.querySelector('.modalTitle').textContent=title;
    let busy=false;
    const close=()=>{if(!busy)wrap.remove();};
    wrap.querySelectorAll('[data-close]').forEach(b=>b.onclick=close);wrap.onclick=e=>{if(e.target===wrap)close();};
    wrap.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();close();}};
    modalRoot.replaceChildren(wrap);
    wrap.querySelector('input:not([type=checkbox])')?.focus({preventScroll:true});
    return {wrap,close,save:wrap.querySelector('[data-save]'),run:async task=>{
      if(busy)return;busy=true;const controls=[...wrap.querySelectorAll('button,input,select,textarea')];controls.forEach(b=>b.disabled=true);
      try{await task();busy=false;close();}catch(e){wrap.querySelector('.naiSetDialogStatus').textContent=e.message||String(e);}
      finally{busy=false;controls.forEach(b=>b.disabled=false);}
    }};
  }
  function categoryChecklist(wrap,owner,selected){
    const search=wrap.querySelector('.naiCategorySearch'),list=wrap.querySelector('.naiCategoryChoices');
    function paint(){
      list.replaceChildren();const cats=(owner.set_categories||[]).filter(c=>c.name.toLowerCase().includes(search.value.toLowerCase()));
      for(const c of cats){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.dataset.setCategory=c.id;input.checked=selected.has(c.id);input.onchange=()=>input.checked?selected.add(c.id):selected.delete(c.id);label.append(input,document.createTextNode(c.name));list.append(label);}
      if(!cats.length)list.textContent=owner.set_categories?.length?'No matching categories.':'No categories yet. Use Manage categories in Sets to create one.';
    }
    search.oninput=paint;paint();
  }
  const categoryFields='<label>Find a category<input class="naiCategorySearch" type="search" placeholder="Search categories…"></label><div class="naiCategoryChoices"></div>';
  function reminderBadges(set,compact=false) {
    const strip=document.createElement('div');
    strip.className='naiSetReminders';
    if(compact) {
      const active=reminderFields.filter(([key])=>set[key]);
      if(active.length) {
        const badge=document.createElement('span');
        badge.className='naiSetReminderBadge';
        badge.textContent=active.length===2?'D/E?':(active[0][0]==='possible_duo'?'Duo?':'Evo?');
        badge.title=active.map(([,label])=>label).join(' · ');
        strip.append(badge);
      }
      return strip;
    }
    for(const [key,label] of reminderFields) {
      if(!set[key])continue;
      const badge=document.createElement('span');
      badge.className='naiSetReminderBadge';
      badge.textContent=label;
      badge.title=label;
      strip.append(badge);
    }
    return strip;
  }
  function reminderControls(set) {
    const controls=document.createElement('div');
    controls.className='naiSetReminders';
    const label=document.createElement('span');
    label.className='muted';label.textContent='Review later';
    controls.append(label);
    for(const [key,text] of reminderFields) {
      const button=document.createElement('button');
      button.type='button';button.textContent=text;
      button.dataset.reminder=key;
      button.setAttribute('aria-pressed',String(!!set[key]));
      button.title='Flag this Set to review later. Click again to clear.';
      button.onclick=async()=>{
        if(button.disabled)return;
        button.disabled=true;
        try {
          const next=!set[key];
          const updated=await postSet('/api/sets/'+set.id,{[key]:next});
          if(updated[key]!==next)throw Error('Update and restart the companion to save Set reminders.');
          await applySetChanges();
        } catch(error) { alert(error.message || String(error)); }
        finally { button.disabled=false; }
      };
      controls.append(button);
    }
    return controls;
  }
  root.naiStartPhotoDuo=async(photoId,setId,isOpen,onSaved)=>{
    await refreshLibrary();
    if(!isOpen())return;
    const set=root.naiDuoSetsForPhoto(photoId,library).find(group=>group.id===setId);
    if(!set)throw Error('This photo or its partner is no longer available for a Duo in this Set.');
    const slot=set.after_hours_duo ? crypto.randomUUID().replaceAll('-','') : null;
    root.naiEditSetDuo(set,library,gmRequest,async()=>{
      onSaved();
      await applySetChanges();
    },slot,photoId);
  };
  async function editSetDetails(id,focusCategories=false){
    if(root.naiViewerOnly)return;
    try{await refreshLibrary();}catch(e){alert(e.message);return;}
    const set=setById(id);if(!set)return;const owner=library.characters.find(c=>c.id===set.character_id),selected=new Set(set.categories||[]);
    const dialog=setDialog('Edit Set','<label>Set name<input id="naiQuickSetName" type="text"></label><label>Color(s)<input id="naiSetColors" placeholder="Blue, white"></label><label>Aliases (comma-separated)<input id="naiSetAliases" placeholder="Alternate names or search terms"></label><label>Notes<textarea id="naiSetNotes" rows="3" style="width:100%;box-sizing:border-box"></textarea></label><label><input id="naiSetPurgatory" type="checkbox"> Keep this Set in Set Purgatory</label><div class="naiQuickLabel">Categories</div>'+categoryFields);
    const name=dialog.wrap.querySelector('#naiQuickSetName');name.value=set.name;dialog.wrap.querySelector('#naiSetPurgatory').checked=!!set.in_purgatory;
    dialog.wrap.querySelector('#naiSetColors').value=(set.colors||[]).join(', ');dialog.wrap.querySelector('#naiSetAliases').value=(set.aliases||[]).join(', ');dialog.wrap.querySelector('#naiSetNotes').value=set.notes||'';
    categoryChecklist(dialog.wrap,owner,selected);
    const reminders=document.createElement('div');
    reminders.className='naiSetReminders';
    const reminderChecks=new Map();
    for(const [key,text] of reminderFields) {
      const label=document.createElement('label'),input=document.createElement('input');
      input.type='checkbox';input.checked=!!set[key];input.dataset.reminder=key;
      label.append(input,document.createTextNode(text));reminders.append(label);reminderChecks.set(key,input);
    }
    const reminderHeading=document.createElement('div');
    reminderHeading.className='naiQuickLabel';reminderHeading.textContent='Review later';
    dialog.wrap.querySelector('#naiSetNotes').closest('label').after(reminderHeading,reminders);
    const evolutionButton=document.createElement('button');
    evolutionButton.type='button';evolutionButton.id='naiCurateEvolution';
    const duoButton=document.createElement('button');
    duoButton.type='button';duoButton.id='naiCurateDuo';
    const moreDuos=document.createElement('div');
    moreDuos.className='naiSetReminders';
    const trios=document.createElement('div');trios.className='naiSetReminders';
    function labelCards(group){
      const status=group.after_hours_evolution?.status;
      evolutionButton.textContent='Curate After Hours evolution'+(status==='ready'?' · Ready':status==='candidate'?' · Candidate':'');
      duoButton.textContent=group.after_hours_duo?'Edit Duo':'Create Duo';
      trios.replaceChildren();
      const addTrioAction=(label,slot)=>{
        const button=document.createElement('button');button.type='button';button.textContent=label;
        button.onclick=()=>editCards(root.naiEditSetTrio,slot || crypto.randomUUID().replaceAll('-',''));
        trios.append(button);
      };
      for(const [slot,recipe] of Object.entries(group.after_hours_trios || {})){
        addTrioAction('Edit Trio · '+(recipe?.name || 'Trio'),slot);
      }
      addTrioAction('Create Trio');
      moreDuos.replaceChildren();
      const addButton=(text,slot)=>{
        const button=document.createElement('button');
        button.type='button';button.textContent=text;
        button.onclick=()=>editCards(root.naiEditSetDuo,slot || crypto.randomUUID().replaceAll('-',''));
        moreDuos.append(button);
      };
      for(const [slot,recipe] of Object.entries(group.after_hours_duos || {})){
        const names=(recipe?.media_ids || []).map(id=>mediaById(id)?.original_name || 'Unavailable photo');
        addButton('Edit Duo · '+names.join(' / '),slot);
      }
      if(group.after_hours_duo)addButton('Create another Duo');
    }
    labelCards(set);
    async function editCards(editor,slot){
      try{
        await refreshLibrary();
        const current=setById(id);
        if(!current)throw Error('This Set is no longer available.');
        editor(current,library,gmRequest,async updated=>{
          labelCards(updated);
          await applySetChanges();
        },slot);
      }catch(error){dialog.wrap.querySelector('.naiSetDialogStatus').textContent=error.message;}
    }
    evolutionButton.onclick=()=>editCards(root.naiEditSetEvolution);
    duoButton.onclick=()=>editCards(root.naiEditSetDuo);
    dialog.wrap.querySelector('.naiSetDialogStatus').before(evolutionButton,duoButton,moreDuos,trios);
    dialog.save.onclick=()=>dialog.run(async()=>{
      if(!name.value.trim())throw Error('Enter a Set name.');
      const changes={};
      for(const [key,input] of reminderChecks)if(input.checked!==!!set[key])changes[key]=input.checked;
      const updated=await postSet('/api/sets/'+id,{...changes,in_purgatory:dialog.wrap.querySelector('#naiSetPurgatory').checked,name:name.value.trim(),categories:[...selected],colors:dialog.wrap.querySelector('#naiSetColors').value.split(',').map(s=>s.trim()).filter(Boolean),aliases:dialog.wrap.querySelector('#naiSetAliases').value.split(',').map(s=>s.trim()).filter(Boolean),notes:dialog.wrap.querySelector('#naiSetNotes').value});
      if(Object.entries(changes).some(([key,value])=>updated[key]!==value))throw Error('Update and restart the companion to save Set reminders.');
      await applySetChanges();
    });
    (focusCategories?dialog.wrap.querySelector('.naiCategorySearch'):name).focus();if(!focusCategories)name.select();
  }
  async function editSelectedSetCategories(){
    const ids=[...chosenSets];if(!ids.length)return;
    try{await refreshLibrary();}catch(e){alert(e.message);return;}
    const owner=currentCharacter();if(!owner)return;const selected=new Set();
    const dialog=setDialog(`Categories for ${ids.length} Sets`,'<label>Action<select id="naiBulkCategoryAction"><option value="add">Add categories</option><option value="remove">Remove categories</option></select></label>'+categoryFields,'Apply');
    categoryChecklist(dialog.wrap,owner,selected);
    dialog.save.onclick=()=>dialog.run(async()=>{
      if(!selected.size)throw Error('Choose at least one category.');
      await postSet('/api/sets/categories-bulk',{character_id:owner.id,set_ids:ids,categories:[...selected],action:dialog.wrap.querySelector('#naiBulkCategoryAction').value});
      chosenSets.clear();selectingSets=false;await applySetChanges();
    });
  }
  async function manageSetCategories(){
    if(root.naiViewerOnly)return;
    try{await refreshLibrary();}catch(e){alert(e.message);return;}
    const owner=currentCharacter();if(!owner)return;
    const dialog=setDialog('Manage Set categories','<div class="naiCategoryCreate"><input id="naiNewCategoryName" aria-label="New category name" placeholder="New category name"><button id="naiCreateCategory">Create category</button></div><div id="naiCategoryManagerList"></div>');
    dialog.save.remove();dialog.wrap.querySelector('.modalFoot [data-close]').textContent='Done';
    let saving=false;
    async function change(task){
      if(saving)return;saving=true;dialog.wrap.querySelectorAll('button').forEach(b=>b.disabled=true);
      try{await task();await applySetChanges();paint();dialog.wrap.querySelector('.naiSetDialogStatus').textContent='Saved';}
      catch(e){dialog.wrap.querySelector('.naiSetDialogStatus').textContent=e.message||String(e);}
      finally{saving=false;dialog.wrap.querySelectorAll('button').forEach(b=>b.disabled=false);}
    }
    function paint(){
      const list=dialog.wrap.querySelector('#naiCategoryManagerList');list.replaceChildren();
      const cats=library.characters.find(c=>c.id===owner.id)?.set_categories||[];
      for(const c of cats){
        const row=document.createElement('div');row.className='naiCategoryManageRow';row.dataset.categoryId=c.id;
        const input=document.createElement('input');input.value=c.name;input.setAttribute('aria-label','Category name');
        const save=document.createElement('button');save.textContent='Rename category';save.onclick=()=>change(()=>postSet('/api/set-categories/'+c.id,{name:input.value.trim()}));
        const remove=document.createElement('button');remove.textContent='Delete';remove.className='danger';remove.onclick=()=>{if(confirm(`Delete category “${c.name}”? Sets and their media will stay in the library.`))change(()=>gmRequest({method:'DELETE',path:'/api/set-categories/'+c.id}));};
        row.append(input,save,remove);list.append(row);
      }
      if(!cats.length)list.textContent='No Set categories yet.';
    }
    dialog.wrap.querySelector('#naiCreateCategory').onclick=()=>change(async()=>{const input=dialog.wrap.querySelector('#naiNewCategoryName');await postSet('/api/set-categories',{character_id:owner.id,name:input.value.trim()});input.value='';});
    paint();dialog.wrap.querySelector('#naiNewCategoryName').focus();
  }
  async function openSetTools(){
    if(root.naiViewerOnly)return;
    try{await refreshForSetEditor();}catch(e){alert(e.message);return;}
    const owner=currentCharacter();if(!owner){alert('Choose a character first.');return;}
    const dialog=setDialog('Manage Sets',`<input id="naiManageSetSearch" type="search" placeholder="Search Sets…" aria-label="Search Sets to manage"><div class="naiSetBrowserActions"><button id="naiToolsNewSet">+ New Set</button><button id="naiToolsCategories">Manage categories</button><button id="naiToolsBrowse">Browse thumbnails</button><button id="naiToolsReviewSets">Sets under review</button><button id="naiToolsRecent">Recent Set items</button><button id="naiToolsScanSets">Scan for Sets</button></div><div id="naiSetToolsList"></div>`);
    dialog.wrap.querySelector('.naiSetQuick').classList.add('naiSetToolsDialog');
    dialog.save.remove();dialog.wrap.querySelector('.modalFoot [data-close]').textContent='Close';
    dialog.wrap.querySelector('#naiToolsReviewSets').onclick=openReviewSets;
    const search=dialog.wrap.querySelector('#naiManageSetSearch'),list=dialog.wrap.querySelector('#naiSetToolsList');
    const evolution=document.createElement('select');
    evolution.setAttribute('aria-label','Filter Sets by evolution status');
    for(const [value,label] of [['','All Sets'],...reminderFields,['candidate','Evolution candidates'],['ready','Ready evolutions']]){
      const option=document.createElement('option');option.value=value;option.textContent=label;evolution.append(option);
    }
    search.after(evolution);evolution.onchange=paint;
    const go=fn=>{dialog.close();fn();};
    function paint(){
      list.replaceChildren();const terms=search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      const reminder=reminderFields.some(([key])=>key===evolution.value);
      const curating=['candidate','ready'].includes(evolution.value);
      const sets=setsForCurrentCharacter(true).filter(s=>(!evolution.value || (reminder ? s[evolution.value] : s.after_hours_evolution?.status===evolution.value)) && terms.every(t=>searchText(s).includes(t)));
      for(const set of sets){
        const row=document.createElement('div');row.className='naiSetToolsRow';row.dataset.setId=set.id;
        const title=document.createElement('button');title.className='naiSetToolsName';title.textContent=set.name+(set.in_purgatory?' · Purgatory':'');title.title=`Open Set · ${counts(set)}`;title.onclick=()=>go(()=>openSet(set.id));row.append(title);
        const labels=document.createElement('div');labels.className='muted';labels.textContent=(owner.set_categories||[]).filter(c=>(set.categories||[]).includes(c.id)).map(c=>c.name).join(' · ')||'Uncategorized';row.append(labels);
        labels.append(reminderBadges(set));
        const buttons=document.createElement('div');buttons.className='naiSetToolsActions';
        for(const [text,fn] of [[curating?'Curate evolution':'Rename',()=>curating?root.naiEditSetEvolution(set,library,gmRequest,applySetChanges):editSetDetails(set.id)],['Categories',()=>editSetDetails(set.id,true)],['Edit contents',()=>openSetManager(set.id)],[set.in_purgatory?'Restore Set':'Move to Purgatory',async()=>{await postSet('/api/sets/'+set.id,{in_purgatory:!set.in_purgatory});await applySetChanges();}]]){
          const b=document.createElement('button');b.textContent=text;b.onclick=()=>go(fn);buttons.append(b);
        }
        row.append(buttons);list.append(row);
      }
      if(!sets.length)list.textContent='No matching Sets.';
    }
    search.oninput=paint;paint();search.focus({preventScroll:true});
    dialog.wrap.querySelector('#naiToolsScanSets').onclick=()=>go(()=>root.naiScanForSets(owner.id));
    dialog.wrap.querySelector('#naiToolsNewSet').onclick=()=>go(()=>openSetManager());
    dialog.wrap.querySelector('#naiToolsCategories').onclick=()=>go(manageSetCategories);
    dialog.wrap.querySelector('#naiToolsBrowse').onclick=()=>go(showSetBrowser);
    dialog.wrap.querySelector('#naiToolsRecent').onclick=()=>go(openRecentSetItems);
  }

  async function openReviewSets() {
    if(root.naiViewerOnly)return;
    const owner=charSelect.value;
    const dialog=setDialog('Sets under review', '<input type="search" aria-label="Search Sets under review" placeholder="Search by Set name"><div class="naiReviewSetList"></div>');
    dialog.wrap.querySelector('.naiSetQuick').classList.add('naiSetToolsDialog');
    dialog.save.remove();
    dialog.wrap.querySelector('.modalFoot [data-close]').textContent='Close';
    const list=dialog.wrap.querySelector('.naiReviewSetList');
    const search=dialog.wrap.querySelector('input');
    const status=dialog.wrap.querySelector('[role=status]');
    let groups=[];
    function render() {
      list.replaceChildren();
      const matches=groups.filter(group=>searchText(group).includes(search.value.trim().toLowerCase()));
      for(const group of matches) {
        const row=document.createElement('section');
        row.className='naiReviewSetRow';row.dataset.reviewSetId=group.id;
        const title=document.createElement('strong');
        title.textContent=group.target_set_id?'Additions to '+(setById(group.id)?.name||group.name):group.name;
        const count=document.createElement('span');
        count.className='muted';count.textContent=group.media_ids.length+' file'+(group.media_ids.length===1?'':'s');
        const edit=document.createElement('button');
        edit.textContent='Review files';edit.onclick=()=>openSetManager(group.id,[],group);
        const promote=document.createElement('button');
        promote.className='primary';promote.textContent=group.target_set_id?'Apply additions':'Promote to regular Set';
        promote.onclick=async()=>{
          edit.disabled=promote.disabled=true;
          try {
            await postSet('/api/review-sets/'+group.id+'/promote',{review_revision:group.review_revision});
            groups=groups.filter(item=>item.id!==group.id);
            await applySetChanges();render();status.textContent=group.name+' is a regular Set.';
          } catch(error) {status.textContent=error.message;edit.disabled=promote.disabled=false;}
        };
        row.append(title,count,edit,promote);
        const preview=document.createElement('div');preview.className='naiHeldSetPreview';
        for(const id of group.media_ids.slice(0,6)){
          const media=mediaById(id);
          if(!media)continue;
          const img=document.createElement('img');img.alt=media.original_name||'Set file';preview.append(img);
          root.naiLoadThumbnail(id,img);
        }
        if(preview.childElementCount)row.append(preview);
        list.append(row);
      }
      if(!matches.length)list.textContent=groups.length?'No matching Sets.':'No Sets under review.';
    }
    search.oninput=render;
    status.textContent='Loading…';
    try {
      const result=await gmRequest({path:'/api/review-sets?character_id='+encodeURIComponent(owner)});
      groups=result.sets;status.textContent='';render();
    } catch(error) {status.textContent=error.message;}
  }
  root.naiOpenReviewSets=openReviewSets;

  function showSetBrowser(){setPurgatory=false;openSetId=null;setsView=true;favoriteSetsOnly=false;defaultSetSearch();restoreSetSearch();renderSetsView();}

  function favoriteButton(set) {
    const button=document.createElement('button');button.type='button';button.className='naiSetFavorite';
    button.textContent=set.favorite?'★':'☆';button.setAttribute('aria-pressed',String(!!set.favorite));
    button.title=button.ariaLabel=set.favorite?'Remove from Favorite Sets':'Add to Favorite Sets';
    button.onclick=async event=>{
      event.preventDefault();event.stopPropagation();if(button.disabled)return;button.disabled=true;
      try{
        const updated=await gmRequest({method:'POST',path:`/api/sets/${encodeURIComponent(set.id)}`,headers:{'Content-Type':'application/json'},data:JSON.stringify({favorite:!set.favorite})});
        if(typeof updated.favorite!=='boolean')throw Error('Restart the companion to enable Favorite Sets.');
        await refreshLibrary();
        root.naiRenderNormalGrid(library);
      }catch(error){alert(error.message || String(error));}finally{button.disabled=false;}
    };return button;
  }

  function createSetTile(set) {
    const tile = document.createElement('div');
    tile.className = 'naiSetTile';
    tile.dataset.setId = set.id;
    const published = availableSetIds(set);
    tile.dataset.coverId = published.includes(set.cover_media_id) ? set.cover_media_id : (published[0] || '');
    tile.title = `${labelOf(set)}: ${set.name} — ${counts(set)}`;
    const reminders=reminderFields.filter(([key])=>set[key]).map(([,label])=>label);
    if(reminders.length){tile.classList.add('naiSetHasReminders');tile.title+=' · '+reminders.join(' · ');}

    const img = document.createElement('img');
    img.loading = 'lazy';
    img.alt = '';
    if (tile.dataset.coverId) {
      tile.appendChild(img);
      img.dataset.mid=tile.dataset.coverId;
      const cached=root.naiCachedThumbnail?.(tile.dataset.coverId);
      if(cached)img.src=cached;else root.naiObserveGridTile(tile);
    } else {
      const empty = document.createElement('div');
      empty.textContent = 'Empty set';
      empty.style.cssText = 'display:grid;place-items:center;height:100%;color:#a8abc4';
      tile.appendChild(empty);
    }

    tile.appendChild(favoriteButton(set));
    const source=tile.dataset.coverId!==set.cover_media_id?'auto':(set.cover_source || 'unknown');
    if(tile.dataset.coverId && source!=='manual'){
      if(reminders.length)tile.title+=' · '+(source==='auto'?'Automatic thumbnail':'Unconfirmed thumbnail');
      const badge=document.createElement('span');badge.className='naiSetCoverStatus';
      badge.textContent=source==='auto'?'Auto':'?';
      badge.setAttribute('aria-label',source==='auto'?'Automatic thumbnail':'Unconfirmed thumbnail');
      badge.title=source==='auto'?'Automatically selected thumbnail. Open the set and use the pin to choose one.':'This older set has no record of how its thumbnail was chosen. Use the pin to confirm your choice.';
      tile.appendChild(badge);
    }
    const stack = document.createElement('div');
    stack.className = 'naiSetStack';
    stack.innerHTML = root.naiIconSvg('link');
    tile.appendChild(stack);

    const count = document.createElement('div');
    count.className = 'naiSetCount';
    count.textContent = (set.reviewed?'✓ ':'')+counts(set);
    if(set.reviewed){count.title='Reviewed';tile.title+=' · Reviewed';}
    else if(set.review_new_ids?.length){
      count.textContent+=' · '+set.review_new_ids.length+' new';
      tile.title+=' · Pending · '+set.review_new_ids.length+' new photos';
    }
    tile.appendChild(count);

    const caption = document.createElement('div');
    caption.className = 'naiSetCaption';
    caption.textContent = `${labelOf(set)}: ${set.name || 'Untitled'}`;
    tile.appendChild(caption);
    root.naiPaintDate?.(tile,set,true);
    root.naiStyleCover?.(tile,set,caption,count);
    tile.append(reminderBadges(set,true));
    if(!selectingSets&&root.naiOldChip)root.naiOldChip(tile,root.naiOldPhotos([set]));
    if(selectingSets){const check=document.createElement('input');check.type='checkbox';check.className='naiSetSelect';check.checked=chosenSets.has(set.id);check.setAttribute('aria-label',`Select Set ${set.name}`);check.onclick=e=>e.stopPropagation();check.onchange=()=>{check.checked?chosenSets.add(set.id):chosenSets.delete(set.id);renderSetsView();};tile.append(check);}


    tile.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      if(selectingSets){chosenSets.has(set.id)?chosenSets.delete(set.id):chosenSets.add(set.id);renderSetsView();}else openSet(set.id);
    });
    if(root.naiOpenSetViewerPreview){
      tile.title+=' · Right-click to preview photos';
      tile.addEventListener('contextmenu',event=>{
        event.preventDefault();
        event.stopPropagation();
        const photos=availableSetIds(set).map(mediaById).filter(m=>m?.media_type==='image' && !m.in_purgatory);
        root.naiOpenSetViewerPreview(set.name,orderedPhotos(photos,set),tile);
      });
    }
    root.naiDecorateRanking?.(tile,set,'sets');
    return tile;
  }

  function ensureControls() {
    syncSearchScope();
    root.naiSetFilterBrowserMode?.(setsView && !openSetId);
    for(const id of ['sortSelect','sortDirectionBtn'])root.getElementById(id)?.classList.toggle('hidden',(setsView && !openSetId) || openSetId===RECENT_SET_ID || (!!openSetId && charSelect.value===ALICE_CHARACTER_ID));
    if (!library) return;
    // Both media modes share the same collection browser.
    const selectedCharacter = charSelect.value;
    const suppressSets = selectedCharacter === '__nai_featured__' || selectedCharacter === '__nai_featured_videos__';

    let regular = 0, favorites = 0, held = 0;
    for (const group of library.sets || []) {
      if (group.character_id !== selectedCharacter || (group.kind || 'set') !== 'set') continue;
      if (group.in_purgatory) held++;
      else { regular++; if (group.favorite) favorites++; }
    }
    let setsButton = root.getElementById('naiSetsCat');
    if (!setsButton) {
      setsButton = document.createElement('button');
      setsButton.type = 'button';
      setsButton.id = 'naiSetsCat';
      setsButton.className = 'cat naiSetsCat';
      setsButton.addEventListener('click', event => {
        event.preventDefault();
        event.stopImmediatePropagation();
        enterSetList(false,false);
      });
      const buttons = baseCatButtons();
      const anchor = buttons[2]?.nextSibling || null;
      catWrap.insertBefore(setsButton, anchor);
    }
    setsButton.innerHTML = `${root.naiIconSvg?.('link') || ''} Sets ${regular}`;
    setsButton.classList.toggle('hidden', suppressSets);
    setsButton.classList.toggle('active', setsView && !openSetId && !favoriteSetsOnly);
    let favoritesButton=root.getElementById('naiFavoriteSetsCat');
    if(!favoritesButton){
      favoritesButton=document.createElement('button');favoritesButton.type='button';favoritesButton.id='naiFavoriteSetsCat';favoritesButton.className='cat naiSetsCat';
      favoritesButton.onclick=event=>{event.preventDefault();event.stopImmediatePropagation();enterSetList(true,false);};
      setsButton.after(favoritesButton);
    }
    favoritesButton.textContent=`★ Favorite Sets ${favorites}`;
    favoritesButton.classList.toggle('hidden',suppressSets);
    favoritesButton.classList.toggle('active',setsView && !openSetId && favoriteSetsOnly);
    let heldButton=root.getElementById('naiSetPurgatoryCat');
    if(!heldButton){heldButton=document.createElement('button');heldButton.id='naiSetPurgatoryCat';heldButton.className='cat naiSetsCat';heldButton.onclick=event=>{event.preventDefault();event.stopImmediatePropagation();enterSetList(false,true);};favoritesButton.after(heldButton);}
    heldButton.textContent='Set Purgatory '+held;
    heldButton.classList.toggle('hidden',suppressSets);heldButton.classList.toggle('active',setsView&&!openSetId&&setPurgatory);
    setsButton.classList.toggle('active',setsView&&!openSetId&&!favoriteSetsOnly&&!setPurgatory);
    let reviewButton=root.getElementById('naiSetsUnderReview');
    if(!reviewButton){
      reviewButton=document.createElement('button');reviewButton.type='button';reviewButton.id='naiSetsUnderReview';
      reviewButton.className='cat naiSetsCat';reviewButton.textContent='Sets under review';
      reviewButton.onclick=event=>{event.stopImmediatePropagation();openReviewSets();};heldButton.after(reviewButton);
    }
    reviewButton.classList.toggle('hidden',suppressSets||!!root.naiViewerOnly);
    let recentButton=root.getElementById('naiRecentSetItemsCat');
    if(!recentButton){
      recentButton=document.createElement('button');recentButton.type='button';recentButton.id='naiRecentSetItemsCat';recentButton.className='cat naiSetsCat';
      recentButton.textContent='Recent Set items';recentButton.onclick=event=>{event.preventDefault();event.stopImmediatePropagation();openRecentSetItems();};favoritesButton.after(recentButton);
    }
    recentButton.classList.toggle('hidden',suppressSets);
    recentButton.classList.toggle('active',openSetId===RECENT_SET_ID && !latestImport);
    if(document.documentElement.dataset.naiStandalone==='1' && !root.naiViewerOnly){
      let latest=root.getElementById('naiLatestImportCat');
      if(!latest){
        latest=document.createElement('button');latest.id='naiLatestImportCat';latest.type='button';
        latest.className='cat naiSetsCat';latest.textContent='Latest import';
        latest.onclick=e=>{e.preventDefault();e.stopImmediatePropagation();openRecentSetItems(true);};
        recentButton.before(latest);
      }
      latest.classList.toggle('hidden',suppressSets);
      latest.classList.toggle('active',openSetId===RECENT_SET_ID && !!latestImport);
    }
    if ((setsView && !openSetId) || openSetId===RECENT_SET_ID) baseCatButtons().forEach(b => b.classList.remove('active'));

    if (!root.getElementById('naiManageSetsBtn')) {
      const manage = document.createElement('button');
      manage.type = 'button';
      manage.id = 'naiManageSetsBtn';
      manage.textContent = 'Sets';
      manage.title = 'Manage Sets: search, rename, categories, and contents';
      manage.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        openSetTools();
      });
      const random = root.getElementById('randomBtn');
      if (random?.parentElement===toolbar) toolbar.insertBefore(manage, random);
      else toolbar.appendChild(manage);
    }
    root.getElementById('naiManageSetsBtn')?.classList.toggle('hidden', suppressSets);
  }
  root.naiSyncSetsVisibility = ensureControls;

  function setChangeTime(set) {
    for (const stamp of [set.recent_updated_at,set.updated_at,set.created_at]) {
      if (typeof stamp !== 'string') continue;
      const millis=Date.parse(stamp);
      if (Number.isFinite(millis)) {
        const fraction=(stamp.match(/\.(\d+)/)?.[1] || '').padEnd(6,'0');
        return millis*1000+Number(fraction.slice(3,6));
      }
    }
    return 0;
  }

  let shortlistOnly = false, newOnly = false;
  const pendingPicks = new Map();
  function picks(set) {
    return pendingPicks.get(set.id)?.desired || set.main_shortlist || {};
  }
  let pickingSetId = null;
  function setPicking(button, active) {
    pickingSetId = active ? openSetId : null;
    button.textContent = active ? 'Done' : 'Pick';
    button.title = active ? 'Finish picking. Changes save automatically.' : 'Click Set-only photos to add or remove them from the shortlist';
    button.setAttribute('aria-label',active ? 'Done picking for Main shortlist' : 'Pick photos for Main shortlist');
    button.setAttribute('aria-pressed',String(active));
  }
  root.naiEndShortlistPicking = () => {
    const button = grid.querySelector('#naiShortlistPick');
    if (button) setPicking(button,false);
    else pickingSetId = null;
  };
  function shortlistButton(set) {
    const wrap = document.createElement('div');
    wrap.className = 'naiShortlistActions';
    const b = document.createElement('button');
    b.type = 'button';
    b.id = 'naiShortlistOnly';
    b.textContent = 'Shortlist · ' + Object.keys(picks(set)).length;
    b.title = shortlistOnly ? 'Show all photos' : 'Show shortlisted photos only';
    b.setAttribute('aria-pressed', String(shortlistOnly));
    b.disabled = arranging;
    b.onclick = () => { shortlistOnly = !shortlistOnly; newOnly=false; renderOpenSet(); };
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.id = 'naiShortlistPick';
    toggle.disabled = arranging || !set.media_ids.some(id=>canPick(set,mediaById(id)));
    const active = pickingSetId === set.id && !toggle.disabled;
    setPicking(toggle, active);
    if (toggle.disabled && !arranging) toggle.title = 'No available Set-only photos';
    toggle.onclick = () => {
      const start = pickingSetId !== set.id;
      setPicking(toggle,start);
      if (start && shortlistOnly && !Object.keys(picks(set)).length) {
        shortlistOnly = false;
        renderOpenSet();
      }
    };
    wrap.append(b,toggle);
    return wrap;
  }
  async function savePicks(queue) {
    queue.busy = true;
    try {
      while (queue.changes.size) {
        const changes = Object.fromEntries(queue.changes);
        queue.changes.clear();
        const updated = await postSet('/api/sets/shortlist', {
          set_id:queue.id, character_id:queue.owner, members:queue.members, expected:queue.saved, changes
        });
        queue.saved = updated.main_shortlist;
        for (const snapshot of new Set([library,root.naiGetLibrary?.()])) {
          const group = snapshot?.sets?.find(g => g.id === queue.id);
          if (group) {
            group.main_shortlist = queue.saved;
            if (snapshot.revision === updated.previous_revision) snapshot.revision = updated.revision;
          }
        }
      }
    } catch (error) {
      alert('Could not save the latest shortlist changes. ' + error.message);
      await root.naiReloadLibrary();
    } finally {
      pendingPicks.delete(queue.id);
      if (openSetId === queue.id) renderOpenSet();
      else if (setsView && !openSetId) renderSetsView();
    }
  }
  function canPick(set, photo) {
    return photo?.media_type === 'image' && !isInMain(photo) && !photo.in_review &&
      !photo.in_purgatory && !photo.flagged_for_removal && !set.in_purgatory;
  }
  function decoratePick(tile, set, photo) {
    tile.querySelector('.naiPickMain')?.remove();
    const eligible = !arranging && canPick(set,photo);
    tile.classList.toggle('naiPickEligible',eligible);
    const state = eligible && picks(set)[photo.id];
    if (!state) return;
    const label = document.createElement('span');
    label.className = 'naiPickMain';
    label.textContent = state === 'switched' ? '✓ Switched' : '✓';
    label.setAttribute('aria-label',state === 'switched' ? 'Switched, on Main shortlist' : 'On Main shortlist');
    tile.append(label);
  }
  grid.addEventListener('click', event => {
    if (!openSetId || pickingSetId !== openSetId || arranging || root.naiSelectingImages?.()) return;
    const tile = event.target.closest('.tile[data-id]');
    if (!tile) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const set = setById(openSetId), photo = mediaById(tile.dataset.id);
    if (!set || !canPick(set,photo) || !set.media_ids.includes(photo.id)) return;
    const queue = pendingPicks.get(set.id) || {
      id:set.id, owner:set.character_id, members:[...set.media_ids],
      saved:set.main_shortlist || {}, desired:{...set.main_shortlist}, changes:new Map()
    };
    pendingPicks.set(set.id,queue);
    const add = !queue.desired[photo.id];
    if (add) queue.desired[photo.id] = queue.saved[photo.id] || 'shortlisted';
    else delete queue.desired[photo.id];
    queue.changes.set(photo.id,add);
    decoratePick(tile,set,photo);
    const count = grid.querySelector('#naiShortlistOnly');
    if (count) count.textContent = 'Shortlist · ' + Object.keys(queue.desired).length;
    if (!queue.busy) queue.promise = savePicks(queue);
  },true);
  root.naiFinishShortlists = () => Promise.all([...pendingPicks.values()].map(q => q.promise));

  let reviewChoice='', mainChoice='', imageCategory='', shortlistChoice='', oldChoice='';
  function setFilterKey(){return JSON.stringify([reviewChoice,mainChoice,imageCategory,shortlistChoice,oldChoice]);}
  function moreSetFilters(controls){
    if(!root.naiLibraryMenu)return;
    const count=[reviewChoice,mainChoice,imageCategory,shortlistChoice,oldChoice].filter(Boolean).length;
    const {trigger,popup}=root.naiLibraryMenu(controls,'naiSetFilters',count?'Filters · '+count:'Filters','Filter Sets');
    trigger.classList.toggle('primary',!!count);
    const fields=[];
    function field(title,id,items,value){
      const label=document.createElement('label'),select=document.createElement('select');
      label.textContent=title;select.id=id;select.setAttribute('aria-label',title);
      for(const [v,name] of items)select.append(new Option(name,v));
      select.value=value;label.append(select);popup.append(label);fields.push(select);
    }
    field('Review status','naiReviewedFilter',[['','Any status'],['no','Pending'],['new','New since review'],['yes','Reviewed']],reviewChoice);
    field('Main images','naiMainFilter',[['','Any number'],['no','No Main images'],['yes','Has Main images'],['eligible','Has unflagged Set-only photos']],mainChoice);
    field('Contains a photo in','naiMemberCategory',[['','Any image category'],...(currentCharacter()?.categories||[]).filter(c=>c.media_type!=='video').map(c=>[c.id,c.name])],imageCategory);
    field('Main shortlist','naiShortlistFilter',[['','Any shortlist'],['yes','Has shortlisted photos'],['switched','Has switched photos']],shortlistChoice);
    field('Reference exclusions','naiOldFilter',[['','Any'],['all','All excluded'],['mixed','Mixed'],['none','None excluded'],['any','Any excluded']],oldChoice);
    const apply=clear=>{[reviewChoice,mainChoice,imageCategory,shortlistChoice,oldChoice]=fields.map(f=>clear?'':f.value);renderSetsView();};
    for(const text of ['Apply filters','Clear filters']){
      const b=document.createElement('button');b.type='button';b.textContent=text;b.onclick=()=>apply(text==='Clear filters');popup.append(b);
    }
  }
  const reviewResumeKey = () => 'nai-pending-set:' + charSelect.value;
  let pendingOrder = [];
  async function saveReviews(groups, reviewed) {
    const patch = await postSet('/api/sets/reviewed',{
      groups:groups.map(g=>({id:g.id,members:g.media_ids})), character_id:charSelect.value,
      reviewed, partial:true
    });
    if (!patch.sets) throw Error('Restart the updated companion to save Set reviews.');
    if (reviewed && groups.some(group=>group.id===openSetId)) newOnly=false;
    await root.naiApplyLibraryPatch(patch);
  }
  function reviewControls(set) {
    const controls=document.createElement('div');
    controls.className='naiReviewActions';
    const label=document.createElement('label'),box=document.createElement('input');
    box.type='checkbox';box.id='naiReviewedSet';box.checked=!!set.reviewed;
    label.className='naiReviewedLabel';
    label.title='Reviewed for Main. New photos return this Set to Pending.';
    box.setAttribute('aria-label','Reviewed for Main');
    label.append(box,set.reviewed?'Reviewed':'Pending');
    controls.append(label);
    const next=document.createElement('button');
    next.type='button';next.id='naiReviewedNext';
    next.textContent='→';
    next.title=set.reviewed?'Next pending Set':'Mark reviewed and open the next pending Set';
    next.setAttribute('aria-label',next.title);
    controls.append(next);
    async function mark(advance) {
      box.disabled=next.disabled=true;
      try {
        if (!advance || !set.reviewed) await saveReviews([set],advance || box.checked);
        if (!advance || openSetId!==set.id) return;
        const index=pendingOrder.indexOf(set.id);
        const order=pendingOrder.slice(index+1).concat(pendingOrder.slice(0,Math.max(0,index)));
        const target=order.map(setById).find(g=>g && !g.reviewed && !g.in_purgatory && g.character_id===charSelect.value);
        if (target) await openSet(target.id,true);
        else returnToPreviousView();
      } catch (e) { box.checked=!!set.reviewed;alert(e.message); }
      finally { box.disabled=next.disabled=false; }
    }
    box.onchange=()=>mark(false);
    next.onclick=()=>mark(true);
    if (set.review_new_ids?.length) {
      const fresh=document.createElement('button');
      fresh.type='button';fresh.textContent=set.review_new_ids.length+' new';
      fresh.id='naiOnlyNew';fresh.title='Show only photos added since the last review';
      fresh.setAttribute('aria-pressed',String(newOnly));
      fresh.disabled=arranging;
      fresh.onclick=()=>{newOnly=!newOnly;shortlistOnly=false;renderOpenSet();};
      controls.append(fresh);
    }
    return controls;
  }

  function planSetAction(a,b=null){
    const merging=!!b;
    const d=setDialog(merging?'Merge two Sets':'Delete Set',`
      <div class="naiPlan"></div>`,merging?'Merge Sets':'Delete Set');
    const area=d.wrap.querySelector('.naiPlan');
    const line=(tag,text,parent=area)=>{const el=document.createElement(tag);el.textContent=text;parent.append(el);return el};
    const ids=merging?[a,b]:[a];
    const keep=merging?line('select','',line('label','Keep this Set')):null;
    if(keep){keep.id='naiMergeKeep';for(const g of ids)keep.append(new Option(g.name,g.id))}
    const summary=line('div','');
    const choice=line('label','');choice.className='naiDeleteOption';
    const del=document.createElement('input');del.type='checkbox';del.id='naiDeleteSetPhotos';
    const delLabel=document.createElement('span');choice.append(del,delLabel);choice.hidden=true;
    const details=line('div','');details.className='naiDeleteDetails';
    let seq=0,confirmed=null;
    if(!merging)d.save.className='danger';
    async function preview(){
      const ticket=++seq;
      const target=keep && ids.find(g=>g.id===keep.value),source=ids.find(g=>g!==target);
      const body={action:merging?'merge':'delete',source:source.id,target:target?.id,delete_photos:del.checked};
      confirmed=null;d.save.disabled=true;summary.textContent='Checking membership…';details.replaceChildren();
      try{
        const data=await postSet('/api/sets/operation',body);
        if(seq!==ticket||!d.wrap.isConnected)return;
        summary.replaceChildren();
        if(merging){
          const before=line('div','',summary);before.className='naiMergeCovers';
          for(const g of [source,target]){
            const card=line('div','',before);
            const mid=g.cover_media_id||g.media_ids[0];
            if(mid){
              const img=line('img','',card);img.alt='';root.naiLoadThumbnail(mid,img);
            }
            line('strong',g.name,card);
            line('span',(g===target?'Keep':'Merge')+' · '+g.media_ids.length+(g.media_ids.length===1?' item':' items'),card);
          }
          line('p',data.members+(data.members===1?' item':' items')+' after merging · '+data.main+(data.main===1?' Main photo':' Main photos'),summary);
          line('p','Keep the selected Set’s name, cover, cards and leaderboard entry ('+data.votes[target.id]+' comparisons). Append the other photos in order. Combine categories, notes and aliases.',summary);
          line('p','The other Set leaves the leaderboard. Its '+data.votes[source.id]+' comparisons stay in history. Individual image ratings stay unchanged.',summary);
        }else{
          line('strong',data.removed+' · '+data.members+(data.members===1?' item':' items'),summary);
          line('p','The Set leaves the Library and the Set leaderboard. Main photos, videos and photos held elsewhere stay where they are.',summary);
          if(data.cards.length)line('p','This also removes the saved card definitions: '+data.cards.join(', ')+'.',summary);
          choice.hidden=!data.eligible.length;
          del.disabled=!data.workbench_discard;
          const quantity=data.eligible.length+' Set-only photo'+(data.eligible.length===1?'':'s');
          delLabel.textContent=data.workbench_discard?'Move '+quantity+' to Workbench Discard':'Update the Library companion to use Workbench Discard';
          if(del.checked&&!data.workbench_discard)throw Error('Reopen this preview with the updated Library companion.');
          if(del.checked){
            line('p','These photos leave the Library. Open or refresh the linked collection in Workbench to see them in Discarded. Restore them there even after Library Undo expires.',details);
            const list=line('div','',details);list.className='naiRemovalPreview';
            const observer=new IntersectionObserver(entries=>{
              for(const entry of entries)if(entry.isIntersecting){
                observer.unobserve(entry.target);
                root.naiLoadThumbnail(entry.target.dataset.mid,entry.target);
              }
            },{root:list,rootMargin:'120px'});
            for(const id of data.eligible){
              const photo=mediaById(id),card=line('div','',list),img=line('img','',card);
              img.alt='';img.loading='lazy';img.dataset.mid=id;
              line('span',photo?.original_name||id,card);observer.observe(img);
            }
            d.save.textContent='Delete Set and discard '+quantity;
          }else{
            line('p','Keep all files. Unassigned photos stay outside Main and can be found in their categories or Unfiled.',details);
            d.save.textContent='Delete Set only';
          }
        }
        confirmed={...body,token:data.token};d.save.disabled=false;
      }catch(e){if(seq===ticket)summary.textContent=e.message;}
    }
    if(keep)keep.onchange=preview;
    del.onchange=preview;
    d.save.onclick=()=>d.run(async()=>{
      if(!confirmed)throw Error('Review this action first.');
      const body=confirmed;confirmed=null;
      const started=Date.now(),activity=document.createElement('div');
      let timer;
      if(body.delete_photos){
        const meter=line('progress','',activity),label=line('span','',activity);
        meter.setAttribute('aria-label','Verifying photos for Workbench Discard');
        area.prepend(activity);
        const elapsed=()=>label.textContent=' Verifying and saving photos · '+Math.floor((Date.now()-started)/1000)+'s';
        elapsed();timer=setInterval(elapsed,1000);
      }
      try{await postSet('/api/sets/operation',body)}catch(e){confirmed=body;throw e}
      finally{clearInterval(timer);activity.remove()}
      selectingSets=false;chosenSets.clear();openSetId=null;setsView=true;arranging=false;
      defaultSetSearch();restoreSetSearch();await root.naiReloadLibrary();await applySetChanges();
    });
    preview();
  }

  function visibleCollections(stats=new Map()) {
    const q=String(searchInput.value || '').trim().toLowerCase();
    const dates=root.naiDateSearch?.(q);
    const text=dates?dates.rest:q;
    const outfits=text&&root.naiOutfitSearch?.(library,text);
    let sets=setsForCurrentCharacter(true).filter(s=>{
      if(!!s.in_purgatory!==setPurgatory)return false;
      if(favoriteSetsOnly && !s.favorite)return false;
      if(setCategory && (setCategory==='__none' ? (s.categories||[]).length : !(s.categories||[]).includes(setCategory)))return false;
      if(reviewChoice==='new' && !s.review_new_ids?.length)return false;
      if(reviewChoice && !!s.reviewed!==(reviewChoice==='yes'))return false;
      if(shortlistChoice === 'yes' && !Object.keys(picks(s)).length)return false;
      if(shortlistChoice === 'switched' && !Object.values(picks(s)).includes('switched'))return false;
      const count=collectionStats(s);stats.set(s.id,count);
      if(oldChoice){
        const photos=root.naiOldPhotos([s]),n=photos.filter(m=>m.reference_old).length;
        if(!photos.length||!(oldChoice==='any'?n:oldChoice==='none'?!n:oldChoice==='all'?n===photos.length:n&&n<photos.length))return false;
      }
      if(mainChoice==='eligible' && !count.eligible)return false;
      if(mainChoice==='yes' && !count.main || mainChoice==='no' && count.main)return false;
      if(imageCategory && !s.media_ids.some(id=>{
        const m=mediaById(id);
        return m && !m.in_review && m.media_type!=='video' && m.categories?.includes(imageCategory);
      }))return false;
      if(videoPresence==='yes' && !count.videos || videoPresence==='no' && count.videos)return false;
      if(text&&!searchText(s).includes(text)&&!outfits?.has(s.id))return false;
      return !dates||s.media_ids.some(mid=>dates.match(mediaById(mid)));
    });
    const name=(a,b)=>String(a.name||'').localeCompare(String(b.name||''),undefined,{numeric:true,sensitivity:'base'});
    if(collectionSort==='images-desc')sets.sort((a,b)=>stats.get(b.id).images-stats.get(a.id).images || name(a,b));
    if(collectionSort==='images-asc')sets.sort((a,b)=>stats.get(a.id).images-stats.get(b.id).images || name(a,b));
    if(collectionSort==='name')sets.sort(name);
    if(collectionSort==='reminders' || reminderFields.some(([field])=>field===collectionSort)){
      const flagged=set=>collectionSort==='reminders'
        ? reminderFields.some(([field])=>set[field]) : !!set[collectionSort];
      sets.sort((a,b)=>Number(flagged(b))-Number(flagged(a)) || name(a,b));
    }
    if(collectionSort==='updated'){
      const updated=new Map(sets.map(set=>[set.id,setChangeTime(set)]));
      sets.sort((a,b)=>updated.get(b.id)-updated.get(a.id)||name(a,b));
    }
    if(collectionSort.startsWith('photo_date'))return root.naiChronological(sets,collectionSort.endsWith('desc')?-1:1,true);
    return root.naiSortRankedSets?.(sets,collectionSort) || sets;
  }

  function renderSetsView() {
    if (!library) return;
    openSetId = null;
    setsView = true;
    ensureControls();
    baseCatButtons().forEach(b => b.classList.remove('active'));
    root.getElementById(setPurgatory?'naiSetPurgatoryCat':favoriteSetsOnly?'naiFavoriteSetsCat':'naiSetsCat')?.classList.add('active');

    rememberSetSearch();
    const q = String(searchInput.value || '').trim().toLowerCase();
    const categories=currentCharacter()?.set_categories||[];
    if(setCategory && setCategory!=='__none' && !categories.some(c=>c.id===setCategory))setCategory='';
    if(imageCategory && !(currentCharacter()?.categories||[]).some(c=>c.id===imageCategory))imageCategory='';
    const stats=new Map();
    root.naiDateView?.(collectionSort,q,library,'sets');
    const sets = visibleCollections(stats);
    pendingOrder=sets.map(g=>g.id);

    const head=document.createElement('div'); head.className='naiSetBreadcrumb';head.style.flexWrap='wrap';
    const controls=document.createElement('div');controls.style.cssText='display:flex;gap:6px;flex:1 0 100%;min-width:0';
    const addSelect=(id,label,choices,value,change)=>{
      const select=document.createElement('select');select.id=id;select.setAttribute('aria-label',label);select.title=label;select.style.cssText='flex:1;min-width:0;font-size:11px;padding:5px 7px';
      for(const [v,text] of choices){const o=document.createElement('option');o.value=v;o.textContent=text;select.appendChild(o);}select.value=value;select.onchange=()=>{change(select.value);renderSetsView();};controls.appendChild(select);
    };
    addSelect('naiSetCategoryFilter','Set category',[['','All Set categories'],['__none','Uncategorized Sets'],...categories.map(c=>[c.id,c.name])],setCategory,value=>setCategory=value);
    addSelect('naiSetVideoPresence','Filter collections by videos',[['any','Any media'],['yes','With videos'],['no','Without videos']],videoPresence,value=>videoPresence=value);
    addSelect('naiSetSort','Sort collections',[['default','Default order'],['photo_date_asc','Oldest photo'],['photo_date_desc','Newest photo'],['updated','Recently updated'],['images-desc','Most images first'],['images-asc','Fewest images first'],['name','Name A–Z'],
      ['reminders','Possible Duo or Evo first'],['possible_duo','Possible Duo first'],['possible_evolution','Possible Evo first'],
      ...(root.naiSortRankedSets?[['rank_high','Highest MMR'],['rank_low','Lowest MMR'],['rank_few','Fewest comparisons']]:[])],collectionSort,value=>collectionSort=value);
    const actions=document.createElement('div');actions.className='naiSetBrowserActions';
    const action=(id,text,fn)=>{const b=document.createElement('button');b.id=id;b.textContent=text;b.onclick=fn;actions.append(b);return b;};
    action('naiCreateSet','+ New Set',()=>openSetManager());
    if(root.naiLibraryMenu)action('naiBrowseManage','Manage Sets',()=>root.getElementById('naiManageSetsBtn')?.click());
    if(!root.naiStyleCover){
      action('naiManageCategories','Manage categories',manageSetCategories);
      action('naiScanSets','Scan for Sets',()=>root.naiScanForSets(charSelect.value));
    }
    action('naiSelectSets',selectingSets?'Done selecting':'Select Sets',()=>{selectingSets=!selectingSets;chosenSets.clear();renderSetsView();});
    if(root.naiToggleOld&&!selectingSets){
      const toggle=action('naiTagOld','References',root.naiToggleOld);
      toggle.title='Exclude all photos in a Set or individual photos from references';
      toggle.setAttribute('aria-pressed',String(grid.classList.contains('tagOld')));
    }
    if(selectingSets&&root.naiSaveOld){
      const photos=root.naiOldPhotos([...chosenSets].map(setById).filter(Boolean));
      for(const value of [true,false]){
        const b=action(value?'naiMarkSetsOld':'naiClearSetsOld',value?'Exclude from references':'Clear exclusions',()=>
          root.naiSaveOld(photos,value,()=>{chosenSets.clear();selectingSets=false}));
        b.disabled=!photos.some(m=>!!m.reference_old!==value);
        b.title='Apply to all '+photos.length+' current photos in the selected Sets';
      }
    }
    if(selectingSets){action('naiBulkSetCategories',`Categories (${chosenSets.size})`,editSelectedSetCategories).disabled=!chosenSets.size;
      action('naiBulkSetPurgatory',setPurgatory?'Restore selected Sets':'Move selected Sets to Purgatory',async()=>{try{await postSet('/api/sets/purgatory-bulk',{character_id:charSelect.value,set_ids:[...chosenSets],in_purgatory:!setPurgatory});chosenSets.clear();await applySetChanges();}catch(e){alert(e.message);}}).disabled=!chosenSets.size;}
    if(setPurgatory)head.append(Object.assign(document.createElement('span'),{textContent:'Set Purgatory · Membership, categories and ratings are kept. Restore a Set whenever you want.'}));
    if(selectingSets && chosenSets.size===2 && !setPurgatory && root.naiLibraryMenu){
      action('naiMergeSets','Merge Sets…',()=>{
        const pair=[...chosenSets].map(setById);
        if(pair.some(g=>!g))return alert('The selection changed. Choose both Sets again.');
        planSetAction(...pair);
      });
    }
    const pending = sets.filter(s=>!s.reviewed);
    if (!setPurgatory && !selectingSets && sets.length) {
      const resume=action('naiReviewResume', (sets.length-pending.length)+' / '+sets.length+' reviewed'+(pending.length?'  →':''),()=>{
        const last=localStorage.getItem(reviewResumeKey());
        const target=pending.find(s=>s.id===last) || pending[0];
        if(target)openSet(target.id);
      });
      resume.title='Resume pending Sets in this view';
      resume.disabled=!pending.length;
    }
    if (selectingSets && !setPurgatory && chosenSets.size) {
      const mark=action('naiBulkReviewed','Mark reviewed',async()=>{
        mark.disabled=true;
        try {
          await saveReviews([...chosenSets].map(setById),true);
          chosenSets.clear();selectingSets=false;renderSetsView();
        } catch(e) { alert(e.message);mark.disabled=false; }
      });
    }
    moreSetFilters(controls);
    head.append(actions,controls);
    const empty=document.createElement('div'); empty.className='empty';
    empty.textContent=favoriteSetsOnly?'No favorite sets match this view. Use the star on a set to add it.':'No collections match this view.';
    root.naiVirtualGrid.render(`sets:${setFilterKey()}:${setPurgatory}:${charSelect.value}:${setCategory}:${favoriteSetsOnly}:${videoPresence}:${collectionSort}:${q}`,sets.map(set=>({key:`set:${set.id}:${set.review_new_ids?.length}:${stats.get(set.id).main}:${!!set.reviewed}:${set.name}:${set.cover_media_id}:${set.cover_source}:${!!set.favorite}:${!!set.possible_duo}:${!!set.possible_evolution}:${set.updated_at || ''}:${availableSetIds(set).join(',')}:${(set.categories||[]).join(',')}:${selectingSets}:${chosenSets.has(set.id)}`,value:set})),{decorationKey:root.naiDateKey?.(),create:entry=>createSetTile(entry.value),onVisibleEntry:markReturnedSet,empty,header:head,headerKey:`${setFilterKey()}:${sets.length}:${pending.length}:${q}:${setPurgatory}:${videoPresence}:${collectionSort}:${setCategory}:${JSON.stringify(categories)}:${selectingSets}:${chosenSets.size}`});
  }

  root.naiCreateSetTile = createSetTile;
  // Normal categories always show individual files; collection cards belong
  // exclusively to the Sets browser.
  root.naiGroupGridItems = items => items.map(m=>({key:'media:'+m.id,value:m,type:'media'}));

  function collapseNormalGrid() {
    if (!library || setsView || openSetId) return;
    ensureControls();
    root.naiRenderNormalGrid(library);
  }

  function openRecentSetItems(imported=false){
    latestImport=imported===true ? {owner:charSelect.value,ids:[],type:'all',outside:false} : null;
    if(openSetId===RECENT_SET_ID){renderOpenSet();return;}
    if(setsView)rememberSetSearch();
    openSet(RECENT_SET_ID);
  }

  async function readLatestImport(view){
    const {owner}=view;
    const request={};
    Object.assign(view,{request,revision:library.revision,ids:[],loading:true,message:'Checking the Workbench receipt…',rapid:0});
    const current=()=>view===latestImport && view.request===request && owner===charSelect.value;
    try{
      const response=await fetch('/api/organizer/latest?character_id='+encodeURIComponent(owner),{cache:'no-store',signal:AbortSignal.timeout(20000)});
      if(!current())return;
      if(!response.ok)throw Error();
      const result=await response.json();
      if(!current())return;
      const {receipt_id:receipt,media_ids:ids,rapid_ids:queue}=result;
      if(result.owner!==owner || !result.revision || !Array.isArray(ids) || !Array.isArray(queue) ||
         (receipt===null ? ids.length : !/^[a-f0-9]{32}$/.test(receipt) || !ids.length))throw Error();
      // A Library left open during transfer may still have the previous snapshot.
      if(result.revision!==library.revision){
        view.message='Refreshing the Library…';
        await root.naiReloadLibrary();
        if(!current())return;
      }
      view.revision=library.revision;
      if(result.revision!==library.revision){
        view.message='The Library changed. Refresh to check the latest import.';
        return;
      }
      if(view.receipt && view.receipt!==receipt){
        view.message='This import changed or is no longer available. Refresh to open the latest import.';
        return;
      }
      const all=new Set(ids),rapid=new Set(queue);
      if(all.size!==ids.length || rapid.size!==queue.length || queue.some(id=>!all.has(id)))throw Error();
      const available=[];
      for(const id of ids){
        if(typeof id!=='string'||!id)throw Error();
        const m=mediaById(id);
        if(rapid.has(id)){if(m)throw Error();continue;}
        if(!m || m.character_id!==owner)throw Error();
        if(!m.in_review && !m.in_purgatory && !m.flagged_for_removal)available.push(id);
      }
      const held=ids.length-available.length-rapid.size;
      view.receipt=receipt;view.ids=available;view.rapid=rapid.size;
      view.message=receipt ? [ids.length+' in the last Workbench import, including reused items',
        held && held+' held for review or removal',rapid.size && rapid.size+' in Rapid Review',
        result.missing_count && result.missing_count+' no longer available'].filter(Boolean).join(' · ')
        : 'No verified Workbench import for this character. Earlier imports may predate receipts.';
    }catch{
      if(current())view.message='Could not verify the latest import. Check the companion update and retry.';
    }finally{
      if(current()){
        view.loading=false;
        if(openSetId===RECENT_SET_ID)renderRecentSetItems();
      }
    }
  }

  function renderRecentSetItems(){
    ensureControls();
    const view=latestImport;
    if(view && !view.loading && view.revision!==library.revision)readLatestImport(view);
    root.naiDateView?.('',searchInput.value,library,'recent');
    const ids=visibleSetIds(setById(RECENT_SET_ID)),head=document.createElement('div');head.className='naiSetBreadcrumb';
    head.innerHTML=`<button type="button" id="naiSetBackBtn">← Back</button><div class="naiSetTitle">Recent Set items · ${ids.length}</div><select id="naiRecentSetType" aria-label="Recent Set item type"><option value="image">Images</option><option value="video">Videos</option><option value="all">Images &amp; videos</option></select><label><input type="checkbox" id="naiRecentOutsideMain"> Only outside Main</label><div class="muted" style="flex-basis:100%">Newest Set additions first. Older items without a recorded addition date appear last.</div>`;
    head.querySelector('#naiSetBackBtn').onclick=returnToPreviousView;
    const type=head.querySelector('#naiRecentSetType');type.value=view?.type ?? recentType;
    type.onchange=()=>{if(view)view.type=type.value;else recentType=type.value;renderOpenSet();};
    const outside=head.querySelector('#naiRecentOutsideMain');outside.checked=view?.outside ?? recentOnlyOutsideMain;
    outside.onchange=()=>{if(view)view.outside=outside.checked;else recentOnlyOutsideMain=outside.checked;renderOpenSet();};
    if(view){
      head.querySelector('.naiSetTitle').textContent='Latest import · '+ids.length+' shown';
      const note=head.querySelector('.muted');note.setAttribute('role','status');note.textContent=view.message;
      type.setAttribute('aria-label','Import item type');
      const refresh=document.createElement('button');refresh.type='button';refresh.id='naiRefreshImport';
      refresh.textContent='Refresh import';refresh.disabled=view.loading;
      refresh.onclick=()=>{view.receipt=null;readLatestImport(view);renderRecentSetItems();};
      note.before(refresh);
      if(view.loading){
        const progress=document.createElement('progress');progress.setAttribute('aria-label','Checking import');note.prepend(progress);
      }
      if(view.rapid){
        const resume=root.getElementById('naiResumeRapid');
        if(resume && !resume.disabled && !resume.hidden){
          const button=document.createElement('button');button.type='button';button.textContent='Open full Rapid Review queue';
          button.onclick=()=>resume.click();note.before(button);
        }
      }
    }
    const groups=new Map();for(const group of setsForCurrentCharacter())for(const id of group.media_ids||[]){if(!groups.has(id))groups.set(id,[]);groups.get(id).push(group);}
    const decorate=tile=>{
      tile.querySelectorAll('.naiRecentSetCaption,.naiMainBadge').forEach(el=>el.remove());
      const m=mediaById(tile.dataset.id),members=groups.get(m.id)||[],caption=document.createElement('button');
      caption.type='button';caption.className='naiRecentSetCaption';caption.textContent=members.map(s=>s.name).join(' · ');
      const stamp=Date.parse(m.set_added_at);caption.title=`${caption.textContent} · ${stamp ? 'Added '+new Date(stamp).toLocaleString() : 'Addition date not recorded'} · Open Set`;
      caption.style.cssText='position:absolute;bottom:0;left:0;right:0;width:100%;border:0;border-radius:0;background:#111c;color:#fff;padding:4px;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;z-index:3';
      caption.onclick=event=>{event.preventDefault();event.stopPropagation();if(members[0])openSet(members[0].id);};
      if(members.length)tile.append(caption);
      if(isInMain(m)){const badge=document.createElement('span');badge.className='naiMainBadge';badge.innerHTML=root.naiIconSvg('home');badge.title='Also in Main';tile.append(badge);}
    };
    const empty=document.createElement('div');empty.className='empty';empty.textContent='No Set items match these filters.';
    const q=searchInput.value||'',filter=root.naiCombinedFilterKey?.()||'';
    if(view)empty.textContent=view.ids.length?'No imported items match these filters.':'';
    const key=`${view?'latest-import':'recent-sets'}:${charSelect.value}:${type.value}:${outside.checked}`;
    root.naiRenderSetMedia216(library,ids,{key:`${key}:${searchScope}:${q}:${filter}`,header:head,
      headerKey:`${key}:${ids.length}:${view?.message||''}:${head.childElementCount}`,
      decorationKey:JSON.stringify(ids.map(id=>{const m=mediaById(id);return [id,m.set_added_at,isInMain(m),groups.get(id)?.map(s=>s.name)];})),includeReview:!view,decorate,empty});
    updateSetCounter();
  }

  function renderOpenSet() {
    if(openSetId===RECENT_SET_ID){renderRecentSetItems();return;}

    if (!library || !openSetId) return;
    const set = setById(openSetId);
    if (!set) {
      openSetId = null;
      returnToPreviousView();
      return;
    }

    ensureControls();
    root.getElementById('naiSetsCat')?.classList.remove('active');
    root.getElementById('naiFavoriteSetsCat')?.classList.remove('active');

    root.naiDateView?.(arranging?'':usesAliceSetSort(set)?aliceSetSort:root.naiImageDateMode?.(),searchInput.value,library,'open');
    const ids = visibleSetIds(set);
    const head = document.createElement('div');
    head.className = 'naiSetBreadcrumb';
    head.innerHTML = `
      <button type="button" id="naiSetBackBtn">← Back</button>
      <div class="naiSetTitle">${labelOf(set)}: ${escapeHtml(set.name || 'Untitled')} · ${counts(set)}</div>
      <button type="button" id="naiSetRenameBtn">Edit details</button><button type="button" id="naiSetCategoriesBtn">Categories</button><button type="button" id="naiSetEditBtn">Edit contents</button><button type="button" id="naiArrangeSet" aria-pressed="${arranging}">${arranging?'Arrange: On':'Arrange: Off'}</button><button type="button" id="naiFindMissingMembers">Find missing images</button>
    `;
    const arrange=head.querySelector('#naiArrangeSet');arrange.disabled=orderSaving;arrange.onclick=()=>{arranging=!arranging;renderOpenSet();};
    head.querySelector('#naiFindMissingMembers').onclick=()=>root.naiScanForSets(set.character_id,set.id);
    let subnav=head;
    if(root.naiLibraryMenu){
      head.querySelector('#naiSetCategoriesBtn').remove();
      head.querySelector('.naiSetTitle').after(favoriteButton(set));
      const {popup}=root.naiLibraryMenu(head,'naiSetMore','⋯','More Set actions');
      popup.append(head.querySelector('#naiFindMissingMembers'));
      if(root.naiOldPhotos){
        const photos=root.naiOldPhotos([set]);
        for(const value of [true,false]){
          if(!photos.some(m=>!!m.reference_old!==value))continue;
          const b=document.createElement('button');
          b.textContent=(value?'Exclude Set from references':'Clear Set exclusions')+' · '+photos.length+' photos';
          b.onclick=()=>root.naiSaveOld(photos,value);popup.append(b);
        }
        const tag=document.createElement('button');tag.textContent='Reference exclusions';
        tag.onclick=()=>{if(!grid.classList.contains('tagOld'))root.naiToggleOld()};popup.append(tag);
      }
      const remove=document.createElement('button');remove.type='button';remove.id='naiDeleteOpenSet';
      remove.textContent='Delete Set…';remove.onclick=()=>planSetAction(set);popup.append(remove);
      subnav=document.createElement('div');subnav.className='naiSetSubnav';
      subnav.append(arrange);
      if(!set.in_purgatory)subnav.append(reviewControls(set));
      if(!set.in_purgatory)subnav.append(shortlistButton(set));
      if(root.naiPickCardPhotos && !set.in_purgatory && !arranging && collectionStats(set).images>=2){
        const cards=document.createElement('button');
        cards.type='button';cards.id='naiPickCards';cards.textContent='Duo / Trio';
        cards.title='Select photos in order on the grid. You can also right-click the first photo.';
        cards.onclick=()=>root.naiPickCardPhotos();
        subnav.append(cards);
      }
      head.append(subnav);
    }
    if (usesAliceSetSort(set)) {
      const sort = document.createElement('select');
      sort.setAttribute('aria-label','Sort media in this Set');
      sort.append(new Option('Set order','set-order'), new Option('Oldest photo','photo_date_asc'), new Option('Newest photo','photo_date_desc'), new Option('Pixel count - highest first','pixels-desc'),
        new Option('Pixel count - lowest first','pixels-asc'));
      sort.value = arranging ? 'set-order' : aliceSetSort;
      sort.disabled = arranging;
      sort.onchange = () => { aliceSetSort = sort.value; renderOpenSet(); };
      subnav.prepend(sort);
    }
    if(subnav===head)head.appendChild(favoriteButton(set));
    subnav.append(reminderControls(set));
    head.querySelector('#naiSetRenameBtn').onclick=()=>editSetDetails(set.id);
    if(subnav===head)head.querySelector('#naiSetCategoriesBtn').onclick=()=>editSetDetails(set.id,true);
    head.querySelector('#naiSetBackBtn')?.addEventListener('click', event => {
      event.preventDefault(); event.stopPropagation(); returnToPreviousView();
    });
    head.querySelector('#naiSetEditBtn')?.addEventListener('click', event => {
      event.preventDefault(); event.stopPropagation(); openSetManager(set.id);
    });
    const decorate = tile => {
      tile.draggable=arranging&&!orderSaving;tile.querySelectorAll('img').forEach(img=>img.draggable=false);
      if(arranging){
        tile.style.cursor='grab';
        tile.addEventListener('dragstart',event=>{if(orderSaving||event.target.closest('button')){event.preventDefault();return;}draggedId=tile.dataset.id;event.dataTransfer.setData('application/x-nai-set-member',draggedId);event.dataTransfer.effectAllowed='move';tile.style.opacity='.5';});
        tile.addEventListener('dragend',()=>{tile.style.opacity='';clearSetDrop();});
        const controls=document.createElement('div');controls.style.cssText='position:absolute;left:3px;bottom:3px;display:flex;gap:3px;z-index:4';
        for(const [label,delta] of [['←',-1],['→',1]]){const button=document.createElement('button');button.textContent=label;button.title=delta<0?'Move earlier':'Move later';button.disabled=orderSaving;button.onclick=e=>{e.stopPropagation();const ids=[...set.media_ids],index=ids.indexOf(tile.dataset.id),target=index+delta;if(target<0||target>=ids.length)return;[ids[index],ids[target]]=[ids[target],ids[index]];saveSetOrder(set,ids);};controls.append(button);}tile.append(controls);
      }

      let cover = tile.querySelector('.naiSetCover216');
      if (!cover) {
        cover = document.createElement('button');
        cover.type = 'button';
        cover.className = 'naiSetCover216';
        cover.addEventListener('click', async event => {
          event.preventDefault(); event.stopPropagation();
          if (coverSaving) return;
          coverSaving = true;
          grid.querySelectorAll('.naiSetCover216').forEach(button => button.disabled = true);
          try {
            const updated = await gmRequest({method:'POST',path:`/api/sets/${encodeURIComponent(set.id)}`,
              headers:{'Content-Type':'application/json'},data:JSON.stringify({cover_media_id:tile.dataset.id,cover_source:'manual'})});
            library.sets = library.sets.map(item => item.id === updated.id ? updated : item);
          } catch (err) { alert(err?.message || String(err)); }
          finally {
            coverSaving = false;
            if (openSetId === set.id) renderOpenSet();
          }
        });
        tile.appendChild(cover);
      }
      const chosen = tile.dataset.id === set.cover_media_id;
      cover.innerHTML = root.naiIconSvg('pin');
      let main=tile.querySelector('.naiMainBadge');
      const m=mediaById(tile.dataset.id);
      if(isInMain(m)) { if(!main){main=document.createElement('span');main.className='naiMainBadge';main.innerHTML=root.naiIconSvg('home');main.title=m.media_type==='video'?'Also in main Videos':'Also in main Images';tile.appendChild(main);} } else main?.remove();
      if(m?.media_type==='video') {
        tile.classList.add('naiCollectionVideo');
        if(!tile.querySelector('.naiVideoBadge')){const badge=document.createElement('span');badge.className='naiVideoBadge';badge.innerHTML=root.naiIconSvg('play');badge.title='Video';badge.setAttribute('aria-label','Video');tile.appendChild(badge);}
      }
      cover.title = chosen ? (set.cover_source==='manual'?'Current set thumbnail':'Confirm as set thumbnail') : 'Use as set thumbnail';
      cover.setAttribute('aria-label', cover.title);
      cover.setAttribute('aria-pressed', String(chosen));
      cover.disabled = coverSaving;
      if(set.review_new_ids?.includes(m?.id)){
        const badge=document.createElement('span');
        badge.className='naiNewSetPhoto';badge.textContent='New';
        tile.append(badge);
      }
      decoratePick(tile,set,m);
      root.naiQuietBadges?.(tile,m);
    };
    const q=String(searchInput.value || '').trim().toLowerCase();
    const shown=ids;
    const empty=document.createElement('div'); empty.className='empty';
    empty.textContent=newOnly ? 'No new photos match these filters.' : shortlistOnly ? 'No matching picks. Use Pick to select Set-only photos.' :
      q ? 'No matching media in this collection.' : 'This collection has no media.';
    root.naiRenderSetMedia216(library,shown,{
      key:`set:${set.id}:${q}:${root.naiCombinedFilterKey?.() || ''}`, header:head, headerKey:`${set.id}:${counts(set)}:${newOnly}:${set.review_new_ids?.length}:${shortlistOnly}:${Object.keys(picks(set)).length}:${!!set.reviewed}:${set.name}:${ids.length}:${aliceSetSort}:${!!set.favorite}:${!!set.possible_duo}:${!!set.possible_evolution}:${arranging}:${orderSaving}`,
      decorationKey:`${root.naiDateKey?.()}:${set.id}:${set.review_new_ids?.join(',')}:${JSON.stringify(picks(set))}:${set.cover_media_id}:${set.cover_source}:${coverSaving}:${arranging}:${orderSaving}:${set.media_ids.join(',')}`,decorate,empty,
    });
    root.naiDecorateOpenSet?.();
    updateSetCounter();
  }

  async function saveSetOrder(set,ids){
    if(orderSaving||ids.every((id,index)=>id===set.media_ids[index]))return;orderSaving=true;set.media_ids=[...ids];renderOpenSet();
    try{const updated=await postSet('/api/sets/order',{set_id:set.id,media_ids:ids});library.sets=library.sets.map(s=>s.id===updated.id?updated:s);}
    catch(e){alert(e.message);await refreshLibrary();}
    finally{orderSaving=false;if(openSetId===set.id)renderOpenSet();}
  }
  let setDrop=null,dropMarker=null;
  function clearSetDrop(){draggedId=null;setDrop=null;dropMarker?.remove();dropMarker=null;}
  function locateSetDrop(x,y){
    const tiles=[...grid.querySelectorAll('.tile[data-id]')];if(!tiles.length)return null;
    let chosen=null,best=Infinity;
    for(const tile of tiles){const r=tile.getBoundingClientRect();const dx=Math.max(r.left-x,0,x-r.right),dy=Math.max(r.top-y,0,y-r.bottom);const d=dx*dx+dy*dy;if(d<best){chosen={tile,r};best=d;}}
    const {tile,r}=chosen,ids=setById(openSetId)?.media_ids||[];
    const after=y>r.bottom?true:y<r.top?false:Math.abs(x-(r.left+r.width/2))<r.width*.1?ids.indexOf(draggedId)<ids.indexOf(tile.dataset.id):x>r.left+r.width/2;
    return {id:tile.dataset.id,after,r};
  }
  grid.addEventListener('dragover',event=>{
    if(!arranging||orderSaving||!draggedId||!openSetId||event.target.closest('.naiSetBreadcrumb'))return;
    event.preventDefault();event.stopPropagation();event.dataTransfer.dropEffect='move';
    setDrop=locateSetDrop(event.clientX,event.clientY);if(!setDrop)return;
    if(!dropMarker){dropMarker=document.createElement('div');dropMarker.style.cssText='position:fixed;width:4px;background:#b4a7ff;border-radius:3px;box-shadow:0 0 7px #8e7eff;pointer-events:none;z-index:2147484400';root.append(dropMarker);}
    const r=setDrop.r;dropMarker.style.left=(setDrop.after?r.right-2:r.left-2)+'px';dropMarker.style.top=r.top+'px';dropMarker.style.height=r.height+'px';
  });
  grid.addEventListener('dragleave',event=>{if(!grid.contains(event.relatedTarget)){setDrop=null;dropMarker?.remove();dropMarker=null;}});
  grid.addEventListener('drop',event=>{
    if(!arranging||orderSaving||!draggedId||!openSetId)return;
    event.preventDefault();event.stopPropagation();
    const target=event.target.closest('.naiSetBreadcrumb')?null:locateSetDrop(event.clientX,event.clientY),from=draggedId,set=setById(openSetId);clearSetDrop();
    if(!target||!set||from===target.id)return;
    const ids=[...set.media_ids];if(!ids.includes(from)||!ids.includes(target.id))return;
    ids.splice(ids.indexOf(from),1);ids.splice(ids.indexOf(target.id)+(target.after?1:0),0,from);saveSetOrder(set,ids);
  });

  function filterOpenSetBySearch() { renderOpenSet(); }

  function updateSetCounter() {
    if (!openSetId || !counter) return;
    const set = setById(openSetId);
    if (!set) return;
    const id = activeSelectedMediaId();
    const ids = visibleSetIds(set);
    const idx = ids.indexOf(id);
    counter.textContent = idx >= 0 ? `${idx + 1} / ${ids.length}` : `— / ${ids.length}`;
  }

  // The base viewer updates its category-relative counter again after an original
  // finishes loading. Keep the counter set-relative while a set is open. This is
  // deliberately scoped to the one counter node, not the page or media grid.
  const setCounterObserver = counter ? new MutationObserver(() => {
    if (!openSetId) return;
    const set = setById(openSetId);
    if (!set) return;
    const ids = visibleSetIds(set);
    const idx = ids.indexOf(activeSelectedMediaId());
    const expected = idx >= 0 ? `${idx + 1} / ${ids.length}` : `— / ${ids.length}`;
    if (counter.textContent !== expected) counter.textContent = expected;
  }) : null;
  setCounterObserver?.observe(counter, {childList:true, characterData:true, subtree:true});

  function clickCategoryKey(key) {
    const button = buttonForCategoryKey(key);
    if (!button) return;
    internalNavigation = true;
    try { button.click(); }
    finally { internalNavigation = false; }
  }

  // Browsing is independent of marking a Set reviewed. Keep the filtered order.
  function browseOrder() {
    const current=setById(openSetId);
    if (!current) return [];
    return pendingOrder.filter(id=>{
      const s=setById(id);
      return s && s.character_id===current.character_id && !!s.in_purgatory===!!current.in_purgatory;
    });
  }
  root.naiSetPosition=()=>{
    const ids=browseOrder();
    return {index:ids.indexOf(openSetId),total:ids.length};
  };
  root.naiStepSet=async delta=>{
    const from=openSetId;
    if(!from || orderSaving || root.naiSelectingImages?.())return;
    const ids=browseOrder(),idx=ids.indexOf(from);
    if(idx<0 || !ids[idx+delta])return;
    await root.naiFinishShortlists();
    if(openSetId===from)await openSet(ids[idx+delta],true);
  };
  root.naiOpenGroup = openSet;
  root.naiOpenGroupManager = openSetManager;
  root.naiOpenGroupId = () => openSetId;
  root.naiSetBrowserActive = () => setsView && !openSetId;
  root.naiSetArranging = () => arranging || selectingSets;
  root.naiOpenViewerSet = (setId, photoId) => {
    const group = root.naiFindSet(setId, root.naiGetLibrary());
    if (!group?.media_ids.includes(photoId)) return;
    if (charSelect.value !== group.character_id) {
      if (![...charSelect.options].some(o=>o.value===group.character_id)) return;
      charSelect.value = group.character_id;
      charSelect.dispatchEvent(new Event('change',{bubbles:true}));
    }
    return openSet(setId, !!openSetId && openSetId!==RECENT_SET_ID, photoId);
  };
  // Keep the result being inspected in view if the grid is resized or reordered
  // inside the Set. A viewer can also be showing a photo scrolled out of sight.
  function visibleResult(preferred) {
    const bounds = grid.getBoundingClientRect();
    let first;
    for (const tile of grid.querySelectorAll('.tile[data-id]')) {
      const rect = tile.getBoundingClientRect();
      if (!rect.height || rect.top < bounds.top || rect.bottom > bounds.bottom) continue;
      if (tile.dataset.id === preferred) return preferred;
      first ??= tile.dataset.id;
      if (!preferred) break;
    }
    return first;
  }
  async function openSet(setId, continuing = false, viewerPhoto = null) {
    const characterId = charSelect.value;
    if (!library?.revision || !setById(setId)) {
      try { await refreshLibrary(); } catch (err) { alert(err.message); return; }
    }
    if (charSelect.value !== characterId) return;
    const set = setById(setId);
    if (!set || set.character_id !== characterId) return;
    root.naiPrepareGroupOwner?.(library,characterId);
    if (!set.reviewed && !set.in_purgatory && setId!==RECENT_SET_ID)
      localStorage.setItem(reviewResumeKey(),set.id);
    if (!continuing) {
      if(!setsView)pendingOrder = setsForCurrentCharacter(false).map(g=>g.id);
      returnView = {
        categoryKey: openSetId===RECENT_SET_ID ? 'recent_set_items' : setsView ? (favoriteSetsOnly?'favorite_sets':'sets') : currentCategoryKey(),
        search: String(searchInput.value || ''), scrollTop:grid.scrollTop, searchScope,
        resultId: root.naiVirtualGrid.key.startsWith('normal:') ? visibleResult(viewerPhoto) : null
      };
    }
    pickingSetId = null;
    arranging = shortlistOnly = newOnly = false;
    aliceSetSort = 'set-order';
    clearReturnMark();
    openSetId = setId;
    setsView = false;
    defaultMediaSearch();
    if (searchInput.value) clearSetSearchFromMedia();
    renderOpenSet();
    if (setId === RECENT_SET_ID) return;
    const ids = availableSetIds(set);
    const cover = ids.includes(set.cover_media_id) ? set.cover_media_id : ids[0];
    if (viewerPhoto && ids.includes(viewerPhoto)) {
      // Following a viewer link should leave both originals and their zoom intact.
      root.naiVirtualGrid.restoreScroll(0,root.naiVirtualGrid.mediaIndex(viewerPhoto));
      updateSetCounter();
    } else if (cover) {
      const previous = uiState().activeSlot === 1 ? 1 : 0;
      const temporary = root.naiGetSplitView?.() && previous !== 1;
      if (temporary) root.naiSetActiveSlot(1);
      // selectMedia captures its slot before decoding. Restore focus immediately,
      // so a slow cover can never steal the next click.
      const display = root.naiSelectMedia(cover);
      if (temporary) root.naiSetActiveSlot(previous);
      await display;
    }
    const revision = library.revision;
    if (!revision || openSetId !== setId || root.naiSelectingImages?.()) return;
    try {
      const latest = await gmRequest({path:'/api/library/revision'});
      if (latest.revision && latest.revision !== revision && library.revision === revision &&
          openSetId === setId && charSelect.value === characterId && !root.naiSelectingImages?.() && !arranging)
        await root.naiReloadLibrary();
    } catch (_) { /* Browsing the loaded snapshot also works offline. */ }
  }

  function enterSetList(favorites,held){
    const leaving=openSetId;
    openSetId=null;
    setsView=true;
    favoriteSetsOnly=favorites;
    setPurgatory=held;
    defaultSetSearch();
    restoreSetSearch();
    if(leaving && leaving!==RECENT_SET_ID)returnToSetList(leaving,returnView?.scrollTop||0);
    else renderSetsView();
  }

  function returnToPreviousView() {
    const leaving=openSetId;
    const previous = returnView || {categoryKey:'all', search:''};
    openSetId = null;
    if(previous.categoryKey==='recent_set_items'){
      openSetId=RECENT_SET_ID;setsView=false;searchScope=previous.searchScope||'sets';syncSearchScope();searchInput.value=previous.search||'';
      returnView={categoryKey:'sets',search:''};renderOpenSet();root.naiVirtualGrid.restoreScroll(previous.scrollTop||0);return;
    }
    if (previous.categoryKey === 'sets' || previous.categoryKey === 'favorite_sets') {
      favoriteSetsOnly=previous.categoryKey==='favorite_sets';
      setsView = true;
      searchInput.value = previous.search || '';
      returnToSetList(leaving,previous.scrollTop||0);
      return;
    }
    setsView = false;
    clickCategoryKey(previous.categoryKey || 'all');
    searchScope=previous.searchScope||'sets';syncSearchScope();
    searchInput.value = previous.search || '';
    internalSearch=true;
    try{searchInput.dispatchEvent(new Event('input', {bubbles:true, composed:true}));}finally{internalSearch=false;}
    const virtual = root.naiVirtualGrid;
    virtual.restoreScroll(previous.scrollTop, virtual.mediaIndex(previous.resultId));
    scheduleSync(false, 0);
  }

  function selectSetRelative(delta) {
    const set = setById(openSetId);
    const ids = visibleSetIds(set);
    if (!ids.length) return;
    const current = activeSelectedMediaId();
    let idx = ids.indexOf(current);
    if (idx < 0) idx = 0;
    idx = (idx + delta + ids.length) % ids.length;
    root.naiSelectMedia(ids[idx]);
    updateSetCounter();
  }

  function selectRandomSetMember() {
    const set = setById(openSetId);
    const ids = visibleSetIds(set);
    if (!ids.length) return;
    const id = ids[Math.floor(Math.random() * ids.length)];
    root.naiSelectMedia(id);
    updateSetCounter();
  }

  function selectRandomCollectionMember() {
    let ids = [...new Set(visibleCollections().flatMap(availableSetIds))];
    if (ids.length > 1) ids = ids.filter(id => id !== activeSelectedMediaId());
    if (!ids.length) return;
    root.naiPrepareGroupOwner(library, charSelect.value);
    root.naiSelectMedia(ids[Math.floor(Math.random() * ids.length)]);
    // Keep the collection browser open so another Random uses the same pool.
  }

  async function syncUI(forceRefresh=false) {
    syncQueued = false;
    try {
      if (forceRefresh || !library) await refreshLibrary();
    } catch (_) {
      return;
    }
    ensureControls();
    if (openSetId) renderOpenSet();
    else if (setsView) renderSetsView();
    else collapseNormalGrid();
  }

  function scheduleSync(forceRefresh=false, delay=0) {
    refreshQueued = refreshQueued || forceRefresh;
    if (syncQueued && delay === 0) return;
    syncQueued = true;
    setTimeout(() => {
      const refresh = refreshQueued;
      refreshQueued = false;
      syncUI(refresh);
    }, delay);
  }

  function setMembershipMap() {
    const map = new Map();
    for (const set of setsForCurrentCharacter()) {
      for (const id of (set.media_ids || [])) map.set(id, set);
    }
    return map;
  }

  async function openSetManager(initialSetId=null, initialIds=[], reviewGroup=null, defaultUnderReview=false) {
    if(root.naiViewerOnly)return;
    try { await root.naiRequireCollections?.(); await refreshForSetEditor(); } catch (err) { alert(err?.message || String(err)); return; }
    const character = currentCharacter();
    if (!character) { alert('Choose a character first.'); return; }
    const images = (library.media || []).filter(m => m.character_id === character.id);
    const sets = setsForCurrentCharacter();

    let editingId = reviewGroup?.id || (initialSetId && sets.some(s => s.id === initialSetId) ? initialSetId : null);
    let reviewTarget=null;
    let selected = new Set();
    let coverId = null;
    let coverSource = 'auto';

    const wrap = document.createElement('div');
    wrap.className = 'modalWrap';
    wrap.innerHTML = `
      <div class="modal large" style="width:min(1180px,96vw);height:min(850px,92vh)">
        <div class="modalHead">
          <div class="modalTitle">${reviewGroup?'Edit Set under review':editingId?'Edit Set contents':'Create Set'} — ${escapeHtml(reviewGroup?.name || (editingId?setById(editingId)?.name:character.name))}</div>
          <button type="button" data-close>✕</button>
        </div>
        <div class="naiSetManagerBody">
          <div class="naiSetEditor">
            <div class="naiSetEditorTop">
              <label for="naiSetNameInput">Set name<input type="text" id="naiSetNameInput" placeholder="e.g. Pink bikini" /></label>
              <button type="button" class="danger" id="naiDeleteSetBtn">Delete set</button>
            </div>
            <div class="muted" id="naiSetManagerHelp">Click a selected thumbnail to remove it from this Set; click Save set to apply. Removed Set-only files return to Main. Use the pin to choose the cover. Media can belong to one Set. Adding to a Set moves membership from any previous Set and preserves main Images placement.</div>
            <div class="naiSetSearchRow">
              <input type="search" id="naiGroupSearch" placeholder="Search filenames…" aria-label="Search media">
              <select id="naiGroupMediaType" aria-label="Media type"><option value="all">Images & videos</option><option value="image">Images</option><option value="video">Videos</option></select>
              <select id="naiGroupCategory" aria-label="Filter by category"></select>
              <button id="naiEditorFindMatches" type="button">Find matching Sets</button>
              <button id="naiGroupFiltersBtn" type="button" aria-expanded="false" aria-controls="naiGroupFilterPanel">Filters</button>
              <div id="naiGroupFilterPanel" role="group" aria-label="Set media filters" hidden>
                <label>Favorites<select id="naiGroupFavorite"><option value="any">Any</option><option value="yes">Favorites only</option><option value="no">Not favorites</option></select></label>
                <label>Featured<select id="naiGroupFeatured"><option value="any">Any</option><option value="yes">Featured only</option><option value="no">Not featured</option></select></label>
                <label>Replacement<select id="naiGroupReplacement"><option value="any">Any</option><option value="yes">Needs replacement</option><option value="no">Not flagged</option></select></label>
                <label>Set membership<select id="naiGroupMembership"><option value="any">Any</option><option value="none">Not in any set</option><option value="in">In a set</option><option value="other">In another set</option></select></label>
                <label><span>Selected files only</span><input type="checkbox" id="naiGroupSelectedOnly"></label>
                <div class="naiFilterActions"><button type="button" id="naiGroupClearFilters">Clear all</button><button type="button" id="naiGroupFiltersDone">Done</button></div>
              </div>
            </div>
<label class="naiShowSetMedia"><input type="checkbox" id="naiShowOtherSetMedia"> Show media in other Sets</label>
            <div class="naiSetGallery" id="naiSetGallery"></div>
          </div>
        </div>
        <div class="naiSetManagerFoot">
          <div class="muted grow" id="naiSetSelectionSummary"></div>
          <button type="button" data-close>Cancel</button>
          <button type="button" class="primary" id="naiSaveSetBtn">Save set</button>
        </div>
      </div>
    `;
    modalRoot.innerHTML = '';
    modalRoot.appendChild(wrap);

    const close = () => { resizeGallery.disconnect();cancelAnimationFrame(galleryFrame);io?.disconnect(); modalRoot.innerHTML = ''; root.naiGroupManagerSelection=null; };
    wrap.querySelectorAll('[data-close]').forEach(btn => btn.addEventListener('click', close));
    wrap.addEventListener('click', e => { if (e.target === wrap) close(); });

    const gallery = wrap.querySelector('#naiSetGallery');
    const nameInput = wrap.querySelector('#naiSetNameInput');
    const deleteBtn = wrap.querySelector('#naiDeleteSetBtn');
    const summary = wrap.querySelector('#naiSetSelectionSummary');
    const membership = setMembershipMap();
    const destination=root.naiSetDestination(!!reviewGroup||defaultUnderReview);
    const reviewId=crypto.randomUUID().replaceAll('-','');
    const help=wrap.querySelector('#naiSetManagerHelp'),regularHelp=help.textContent;
    const saveButton=wrap.querySelector('#naiSaveSetBtn');
    nameInput.parentElement.after(destination);
    const showDestination=()=>{
      const held=destination.value==='under_review';
      help.textContent=held?'Choose the files that belong to this shoot. You can promote it later from Sets under review.':regularHelp;
      saveButton.textContent=held?'Save under review':'Save set';
    };
    destination.onchange=showDestination;
    root.naiGroupManagerSelection=()=>({setId:editingId,baseMediaIds:[...selected],coverId,coverSource,kind:'set',
      underReview:destination.value==='under_review',reviewId,reviewRevision:reviewGroup?.review_revision,reviewTarget:reviewTarget?.id});
    const search=wrap.querySelector('#naiGroupSearch'), mediaType=wrap.querySelector('#naiGroupMediaType');
    const category=wrap.querySelector('#naiGroupCategory'),filterButton=wrap.querySelector('#naiGroupFiltersBtn'),filterPanel=wrap.querySelector('#naiGroupFilterPanel');
    const favorite=wrap.querySelector('#naiGroupFavorite'),featured=wrap.querySelector('#naiGroupFeatured'),replacement=wrap.querySelector('#naiGroupReplacement'),setFilter=wrap.querySelector('#naiGroupMembership'),selectedOnly=wrap.querySelector('#naiGroupSelectedOnly');
    wrap.querySelector('#naiEditorFindMatches').onclick=()=>{
      const currentIds=new Set(setById(editingId)?.media_ids||[]);
      const additions=[...selected].filter(id=>!currentIds.has(id));
      const queries=additions.map(mediaById).filter(m=>m?.media_type==='image');
      if(!queries.length)return alert('Select an image that is not already in this Set to find where it belongs.');
      root.naiFindMatchingSets({queries,initialHeld:destination.value==='under_review',chooseLabel:'Use Set in editor',onChoose:async(id,query,choice)=>{
        await refreshLibrary();
        if(choice?.group?.under_review){
          await openSetManager(id,additions,choice.group);return;
        }
        reviewTarget=choice?.held?setById(id):null;
        if(reviewTarget){
          chooseSet(null);selected=new Set(additions);nameInput.value=reviewTarget.name;
          destination.value='under_review';destination.hidden=true;nameInput.readOnly=true;showDestination();
          wrap.querySelector('.modalTitle').textContent='Hold additions to '+reviewTarget.name;
        }else{
          reviewGroup=null;chooseSet(id);for(const mid of additions)selected.add(mid);
          wrap.querySelector('.modalTitle').textContent='Edit Set contents — '+(setById(id)?.name||'Set');
        }
        paintGallery();
      }});
    };
    const showOtherSets=wrap.querySelector('#naiShowOtherSetMedia');showOtherSets.onchange=()=>{gallery.scrollTop=0;paintGallery();};
    setFilter.onchange=()=>{if(setFilter.value==='in'||setFilter.value==='other')showOtherSets.checked=true;refilter();};
    let shownCount=0;
    function categoryOptions(){
      const previous=category.value;category.replaceChildren();
      const add=(value,text)=>{const o=document.createElement('option');o.value=value;o.textContent=text;category.appendChild(o);};
      add('','All categories');add('__none','No category');
      for(const cat of character.categories || [])if(mediaType.value==='all' || (cat.media_type||'image')===mediaType.value)add(cat.id,cat.name+(mediaType.value==='all'?` (${cat.media_type||'image'})`:''));
      category.value=[...category.options].some(o=>o.value===previous)?previous:'';
    }
    function filterLabel(){
      const n=Number(!!search.value.trim())+Number(mediaType.value!=='all')+Number(!!category.value)+[favorite,featured,replacement,setFilter].filter(el=>el.value!=='any').length+Number(selectedOnly.checked);
      filterButton.textContent=n?`Filters · ${n}`:'Filters';filterButton.classList.toggle('primary',!!n);
    }
    const closeFilters=()=>{filterPanel.hidden=true;filterButton.setAttribute('aria-expanded','false');};
    filterButton.onclick=()=>{filterPanel.hidden=!filterPanel.hidden;filterButton.setAttribute('aria-expanded',String(!filterPanel.hidden));};
    wrap.querySelector('#naiGroupFiltersDone').onclick=closeFilters;
    wrap.addEventListener('click',e=>{if(!filterPanel.hidden && !filterPanel.contains(e.target) && !filterButton.contains(e.target))closeFilters();});
    wrap.addEventListener('keydown',e=>{if(e.key==='Escape'&&!filterPanel.hidden){e.preventDefault();e.stopPropagation();closeFilters();filterButton.focus();}});
    const refilter=()=>{gallery.scrollTop=0;paintGallery();};
    search.oninput=refilter;category.onchange=refilter;
    mediaType.onchange=()=>{categoryOptions();refilter();};
    for(const el of [favorite,featured,replacement,selectedOnly])el.onchange=refilter;
    wrap.querySelector('#naiGroupClearFilters').onclick=()=>{search.value='';mediaType.value='all';categoryOptions();category.value='';for(const el of [favorite,featured,replacement,setFilter])el.value='any';selectedOnly.checked=false;showOtherSets.checked=false;refilter();};
    categoryOptions();

    const io = typeof IntersectionObserver === 'function'
      ? new IntersectionObserver(entries => entries.forEach(entry => {
          if (!entry.isIntersecting) return;
          const img = entry.target;
          io.unobserve(img);
          loadThumb(img.dataset.mediaId, img);
        }), {root:gallery, rootMargin:'150px'})
      : null;

    function chooseSet(id) {
      editingId = id || null;
      const set = reviewGroup || (editingId ? setsForCurrentCharacter().find(s => s.id === editingId) : null);
      const chosen=reviewGroup?[...reviewGroup.media_ids,...initialIds]:set?.media_ids||initialIds;
      selected = new Set(chosen.filter(id=>!reviewGroup || mediaById(id)));
      destination.hidden=!!editingId;
      if(editingId)destination.value=reviewGroup?'under_review':'regular';
      showDestination();
      if(reviewGroup && selected.size!==set.media_ids.length)help.textContent+=' Unavailable files will be removed when you save.';
      coverId = set?.cover_media_id || set?.media_ids?.[0] || initialIds[0] || null;
      coverSource = set?.cover_media_id ? (set.cover_source || 'unknown') : 'auto';
      nameInput.value = set?.name || '';
      nameInput.parentElement.hidden=!!editingId && (!reviewGroup || !!reviewGroup.target_set_id);
      deleteBtn.style.display = set && !reviewGroup ? '' : 'none';

      paintGallery();
    }

    function paintSummary() {
      summary.textContent = `${shownCount} of ${images.length} shown · ${selected.size} files selected${coverId ? (coverSource==='manual'?' · thumbnail chosen':coverSource==='auto'?' · automatic thumbnail':' · thumbnail unconfirmed') : ''}`;
    }

    let matches=[],galleryFrame=0;
    const visibleCards=new Map();
    const scheduleGallery=()=>{if(!galleryFrame)galleryFrame=requestAnimationFrame(()=>{galleryFrame=0;if(wrap.isConnected)paintWindow();else resizeGallery.disconnect();});};
    const resizeGallery=new ResizeObserver(scheduleGallery);resizeGallery.observe(gallery);
    gallery.addEventListener('scroll',scheduleGallery,{passive:true});
    function paintGallery() {
      const flag=(value,filter)=>filter==='any'||!!value===(filter==='yes');
      const query=search.value.trim().toLowerCase();
      matches=images.filter(m=>{
        const owner=membership.get(m.id);
        return (showOtherSets.checked || !owner || owner.id===editingId || selected.has(m.id))
          && (mediaType.value==='all'||m.media_type===mediaType.value)
          && (m.original_name||'').toLowerCase().includes(query)
          && (!category.value||(category.value==='__none' ? !(m.categories||[]).length : (m.categories||[]).includes(category.value)))
          && flag(m.favorite,favorite.value)&&flag(m.featured,featured.value)&&flag(m.needs_replacement,replacement.value)
          && (setFilter.value==='any'||(setFilter.value==='none' ? !owner : setFilter.value==='other' ? !!owner&&owner.id!==editingId : !!owner))
          && (!selectedOnly.checked||selected.has(m.id));
      });
      shownCount=matches.length;filterLabel();
      paintWindow();paintSummary();
    }
    function paintWindow(){
      const css=getComputedStyle(gallery),cols=css.gridTemplateColumns.split(' ').length||6,gap=parseFloat(css.rowGap)||6;
      const cell=(gallery.clientWidth-6-gap*(cols-1))/cols,stride=Math.max(1,cell+gap),rows=Math.ceil(matches.length/cols);
      const maxScroll=Math.max(0,rows*stride-gap+6-gallery.clientHeight);
      if(gallery.scrollTop>maxScroll)gallery.scrollTop=maxScroll;
      const start=Math.max(0,Math.floor(gallery.scrollTop/stride)-2),end=Math.min(rows,Math.ceil((gallery.scrollTop+gallery.clientHeight)/stride)+2);
      const shown=matches.slice(start*cols,end*cols),keep=new Set(shown.map(m=>m.id));
      for(const [id,card] of visibleCards)if(!keep.has(id)){io?.unobserve(card.querySelector('img'));card.remove();visibleCards.delete(id);}
      const desired=[];
      const spacer=h=>{const el=document.createElement('div');el.style.cssText=`grid-column:1/-1;height:${Math.max(0,h)}px;pointer-events:none`;desired.push(el);};
      if(start)spacer(start*stride-gap);
      for(const m of shown){
        let card=visibleCards.get(m.id);
        if(!card){card=createCard(m);visibleCards.set(m.id,card);}
        card.classList.toggle('selected',selected.has(m.id));card.classList.toggle('cover',coverId===m.id);
        card.querySelector('.naiSetPickCheck').textContent=selected.has(m.id)?'✓':'';
        card.querySelector('.naiSetCoverBtn').setAttribute('aria-pressed',String(coverId===m.id));
        desired.push(card);
      }
      if(end<rows)spacer((rows-end)*stride-gap);
      if(!matches.length){const note=document.createElement('div');note.className='empty';note.style.gridColumn='1/-1';note.textContent=images.length?'No media matches these filters. Clear or change a filter to see more.':'No saved media yet. Create an empty set and add media later.';desired.push(note);}
      const desiredSet=new Set(desired);for(const child of [...gallery.children])if(!desiredSet.has(child))child.remove();
      let cursor=gallery.firstChild;for(const child of desired){if(child===cursor)cursor=cursor.nextSibling;else gallery.insertBefore(child,cursor);}
    }
    function createCard(m){
        const card = document.createElement('div');
        card.className = `naiSetPick${selected.has(m.id) ? ' selected' : ''}${coverId === m.id ? ' cover' : ''}`;
        card.dataset.mediaId = m.id;

        const img = document.createElement('img');
        img.alt = '';
        img.dataset.mediaId = m.id;
        card.appendChild(img);
        if (io) io.observe(img); else loadThumb(m.id, img);

        const check = document.createElement('div');
        check.className = 'naiSetPickCheck';
        check.textContent = selected.has(m.id) ? '✓' : '';
        card.appendChild(check);

        const cover = document.createElement('button');
        cover.type = 'button';
        cover.className = 'naiSetCoverBtn';
        cover.innerHTML = root.naiIconSvg('pin');
        cover.setAttribute('aria-pressed',String(coverId===m.id));
        cover.title = 'Use as collection cover';
        cover.addEventListener('click', event => {
          event.preventDefault(); event.stopPropagation();
          selected.add(m.id);
          coverId = m.id;
          coverSource = 'manual';
          paintGallery();
        });
        card.appendChild(cover);

        const otherSet = membership.get(m.id);
        if (otherSet && otherSet.id !== editingId) {
          const badge = document.createElement('div');
          badge.className = 'naiOtherSetBadge';
          badge.textContent = otherSet.name || 'Another set';
          badge.title = 'Saving will move this media from that set';
          card.appendChild(badge);
        }

        const name = document.createElement('div');
        name.className = 'naiSetPickName';
        name.textContent = `${m.media_type==='video'?'▶ Video · ':''}${m.original_name || ''}`;
        card.appendChild(name);

        card.addEventListener('click', () => {
          if (selected.has(m.id)) {
            selected.delete(m.id);
            if (coverId === m.id) {coverId = [...selected][0] || null;coverSource='auto';}
          } else {
            selected.add(m.id);
            if (!coverId) {coverId = m.id;coverSource='auto';}
          }
          paintGallery();
        });
        root.naiPaintGroupBadge?.(card,m,library);
        return card;
    }

    wrap.querySelector('#naiNewSetBtn')?.addEventListener('click', () => chooseSet(null));

    deleteBtn.addEventListener('click', async () => {
      if (!editingId) return;
      const set = setsForCurrentCharacter().find(s => s.id === editingId);
      if (!set) return;
      if(root.naiLibraryMenu){planSetAction(set);return;}
      if (!confirm(`Delete ${labelOf(set).toLowerCase()} “${set.name}”?\n\nThe media will stay in your library; only this collection will be removed.`)) return;
      deleteBtn.disabled = true;
      try {
        await gmRequest({method:'DELETE', path:`/api/sets/${encodeURIComponent(editingId)}`});
        await refreshLibrary();
        chooseSet(null);
        root.naiRenderNormalGrid(library);
        root.naiRefreshSelectedMetadata?.();
        scheduleSync(false, 0);
      } catch (err) {
        alert(err?.message || String(err));
      } finally {
        deleteBtn.disabled = false;
      }
    });

    wrap.querySelector('#naiSaveSetBtn')?.addEventListener('click', async event => {
      const save = event.currentTarget;
      const name = String(nameInput.value || '').trim();
      if (!name) { nameInput.focus(); alert('Enter a collection name.'); return; }
      if (!coverId || !selected.has(coverId)) {coverId = [...selected][0] || null;coverSource='auto';}
      save.disabled = true;
      try {
        const payload = {
          name, kind:'set', preserve_placement:true,
          media_ids:[...selected],
          cover_media_id:coverId, cover_source:coverSource,
        };
        const held=destination.value==='under_review';
        if (!editingId) {payload.character_id=character.id;if(held)payload.review_id=reviewId;}
        else if(!reviewGroup || reviewGroup.target_set_id)delete payload.name;
        if(reviewGroup)payload.review_revision=reviewGroup.review_revision;
        const base=held?'/api/review-sets':'/api/sets';
        const path=reviewTarget?base+'/'+reviewTarget.id+'/add':editingId?base+'/'+encodeURIComponent(editingId):base;
        await gmRequest({
          method:'POST', path,
          headers:{'Content-Type':'application/json'},
          data:JSON.stringify(payload),
        });
        await refreshLibrary();
        close();
        root.naiRenderNormalGrid(library);
        root.naiRefreshSelectedMetadata?.();
        scheduleSync(false, 0);
        if(held)await openReviewSets();
      } catch (err) {
        alert(err?.message || String(err));
      } finally {
        save.disabled = false;
      }
    });

    const removal=new MutationObserver(()=>{if(!wrap.isConnected){resizeGallery.disconnect();io?.disconnect();cancelAnimationFrame(galleryFrame);removal.disconnect();}});
    removal.observe(modalRoot,{childList:true});
    chooseSet(editingId);
    (editingId?search:nameInput).focus({preventScroll:true});
    root.naiDecorateSetManager?.();
  }

  async function captureDisplayedVideoFrame(video) {
    if (!video?.videoWidth || !video?.videoHeight) throw new Error('Video frame is not ready yet.');
    const maxSide = 960;
    const scale = Math.min(1, maxSide / Math.max(video.videoWidth, video.videoHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Could not capture this video frame.');
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error('Could not create thumbnail image.')),
      'image/jpeg', 0.9
    ));
  }

  function rememberThumbBlob(mediaId, blob) {
    revokeThumb(mediaId);
    const url = root.naiStoreThumbnail(mediaId,blob);
    root.querySelectorAll(`img[data-mid="${mediaId}"]`).forEach(img => { img.src = url; });
    root.querySelectorAll(`.naiSetTile[data-cover-id="${mediaId}"] img`).forEach(img => { img.src = url; });
  }

  function ensureFullscreenThumbButtons() {
    root.querySelectorAll('.naiFullscreenMarkerRail').forEach(rail => {
      if (rail.querySelector(':scope > .naiFullscreenThumbRow')) return;
      const container = rail.parentElement;
      const video = container?.querySelector(':scope > video');
      const mediaId = rail.dataset.mediaId;
      if (!video || !mediaId) return;

      const row = document.createElement('div');
      row.className = 'naiFullscreenThumbRow';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'naiFsThumb';
      button.textContent = 'Thumb';
      button.title = 'Set thumbnail to current frame';
      button.addEventListener('click', async event => {
        event.preventDefault();
        event.stopPropagation();
        if (button.disabled) return;
        button.disabled = true;
        try {
          const seconds = Number.isFinite(video.currentTime) ? video.currentTime : 0;
          const blob = await captureDisplayedVideoFrame(video);
          await gmRequest({
            method:'POST',
            path:`/api/media/${encodeURIComponent(mediaId)}/thumbnail?seconds=${encodeURIComponent(seconds)}`,
            headers:{'Content-Type':'image/jpeg'},
            data:blob,
          });
          rememberThumbBlob(mediaId, blob);
          button.textContent = '✓';
          setTimeout(() => { if (button.isConnected) button.textContent = 'Thumb'; }, 650);
        } catch (err) {
          alert(err?.message || String(err));
        } finally {
          button.disabled = false;
        }
      });
      row.appendChild(button);
      rail.insertBefore(row, rail.firstChild);
    });
  }

  const fullscreenObserver = new MutationObserver(() => queueMicrotask(ensureFullscreenThumbButtons));
  fullscreenObserver.observe(lightRoot, {childList:true, subtree:true});

  window.addEventListener('click', event => {
    if (!openSetId && !setsView) return;
    const path = event.composedPath?.() || [];
    if (!path.includes(host)) return;
    const prev = path.includes(prevBtn);
    const next = path.includes(nextBtn);
    const random = path.includes(randomBtn);
    if (!openSetId) {
      if (random) { event.preventDefault(); event.stopImmediatePropagation(); selectRandomCollectionMember(); }
      return;
    }
    if (!prev && !next && !random) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (random) selectRandomSetMember();
    else selectSetRelative(prev ? -1 : 1);
  }, true);

  const blankSetTarget=target=>target===grid || (target instanceof Element && grid.contains(target) && !target.closest('.tile,button,input,select,textarea,a,label,.naiSetBreadcrumb'));
  let blankPress=null;
  grid.addEventListener('pointerdown',event=>{blankPress=blankSetTarget(event.target) && event.button===0 ? {x:event.clientX,y:event.clientY,id:openSetId} : null;});
  grid.addEventListener('click',event=>{
    const press=blankPress;blankPress=null;
    if(!press || !openSetId || press.id!==openSetId || !blankSetTarget(event.target) || event.button!==0 || Math.hypot(event.clientX-press.x,event.clientY-press.y)>5)return;
    const rect=grid.getBoundingClientRect();if(event.clientX>=rect.left+grid.clientWidth)return;
    if(arranging||orderSaving||pickingSetId===openSetId||root.naiSelectingImages?.())return;
    // Only the open area past the final thumbnail is a Back target. A virtualized
    // scroll spacer, a row gutter or a few pixels beside a photo must do nothing.
    const ids=root.naiViewerCollectionIds?.()||[];
    if(ids.length){
      const last=[...grid.querySelectorAll('.tile[data-id]')].find(tile=>tile.dataset.id===ids.at(-1));
      if(!last)return;
      const edge=last.getBoundingClientRect();
      const safe=(x,y)=>y>=edge.bottom+12 || (x>=edge.right+12 && y>=edge.top && y<=edge.bottom);
      if(!safe(press.x,press.y)||!safe(event.clientX,event.clientY))return;
    }
    event.preventDefault();event.stopPropagation();returnToPreviousView();
  });

  root.addEventListener('click', event => {
    const cat = event.target.closest?.('.cat, #imagesModeBtn, #videosModeBtn');
    if (!cat || ['naiSetsCat','naiFavoriteSetsCat','naiRecentSetItemsCat','naiLatestImportCat'].includes(cat.id) || internalNavigation) return;
    const leavingSets = setsView || !!openSetId;
    if(setsView)rememberSetSearch();
    setsView = false;
    openSetId = null;
    if(leavingSets || searchScope==='files')clearSetSearchFromMedia();
    defaultMediaSearch();
    scheduleSync(false, 0);
  }, true);

  function clearSetSearchFromMedia(){
    internalSearch = true;
    try{searchInput.value='';searchInput.dispatchEvent(new Event('input',{bubbles:true,composed:true}));}
    finally{internalSearch=false;}
  }

  // Run before the base character-change renderer can reuse the Set query.
  charSelect.addEventListener('change',()=>{
    latestImport=null;
    reviewChoice=mainChoice=imageCategory=shortlistChoice=oldChoice='';
    selectingSets=false;chosenSets.clear();
    if(setsView || openSetId || searchScope==='files'){setsView=false;openSetId=null;clearSetSearchFromMedia();}
  },true);

  searchInput.addEventListener('input', event => {
    if (internalSearch) return;
    if(openSetId===RECENT_SET_ID){event.stopImmediatePropagation();renderOpenSet();return;}
    if(searchScope==='sets'){
      event.stopImmediatePropagation();if(!setsView){favoriteSetsOnly=false;setCategory='';videoPresence='any';}openSetId=null;setsView=true;
      renderSetsView();return;
    }
    if (openSetId) {
      event.stopImmediatePropagation();
      filterOpenSetBySearch();
      return;
    }
    if (setsView) {
      event.stopImmediatePropagation();
      renderSetsView();
      return;
    }
    scheduleSync(false, 0);
  }, true);

  charSelect.addEventListener('change', () => {
    clearReturnMark();
    setsView = false;
    setCategory = '';defaultMediaSearch();
    selectingSets=false;chosenSets.clear();
    openSetId = null;
    library=root.naiGetLibrary() || library;
    scheduleSync(false,0);
  });

  root.addEventListener('click', event => {
    const target = event.target;
    if(openSetId && target?.closest?.('.tile[data-id]')){updateSetCounter();return;}
    // Mutations/Refresh publish their completed snapshot through naiSetsApplyLibrary216.
    // Ordinary clicks do not need delayed refetches or repeated grid reconstruction.
    setTimeout(ensureFullscreenThumbButtons, 0);
  });

  window.addEventListener('beforeunload', () => {
    fullscreenObserver.disconnect();
    setCounterObserver?.disconnect();
    for (const url of thumbUrls.values()) URL.revokeObjectURL(url);
    thumbUrls.clear();
  }, {once:true});

  // The base loader distributes one snapshot to all Library views.
  ensureFullscreenThumbButtons();
})();
