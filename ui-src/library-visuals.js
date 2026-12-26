// Standalone visual pass. Keep the existing actions, draft values and Save handlers.
(()=>{
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root?.naiLibraryMenu)return;
  const el=(tag,cls,text)=>{
    const n=document.createElement(tag);n.className=cls;if(text)n.textContent=text;return n;
  };
  const id=key=>root.getElementById(key);
  const bar=root.querySelector('.right .toolbar');
  const menus=el('div','libViewTools');
  bar.insertBefore(menus,id('naiLibView'));
  menus.append(id('naiLibView'),id('naiLibTools'));
  const search=id('search');
  const fitSearch=()=>{
    const sets=id('naiSearchScope')?.value==='sets';
    const full=sets?'Search Sets or outfits…':'Files, Sets or outfits…';
    const width=search.clientWidth;
    const hint=width<160?'Search…':width<226?'Name or outfit':full;
    if(search.placeholder!==hint)search.placeholder=hint;
  };
  new ResizeObserver(fitSearch).observe(search);
  new MutationObserver(fitSearch).observe(search,{attributes:true,attributeFilter:['placeholder']});
  const style=el('style','');
  style.textContent=`
    .right .toolbar {gap:5px;padding:5px 10px 8px}
    .right .toolbar .libViewTools {display:flex;align-items:center;gap:4px;flex:none}
    .right .toolbar .libViewTools button,.right .toolbar>button {height:33px;white-space:nowrap;padding:6px 9px}
    .right .toolbar>.naiSearchField {flex:1 1 114px!important;min-width:105px!important}
    .right .toolbar .naiSearchField input {min-width:0}
    .right #grid .naiSetBrowserActions {gap:5px}
    .right #grid .naiSetBrowserActions #naiBrowseManage {order:10;margin-left:auto}
    .right #grid .naiSetBrowserActions #naiSelectSets {order:0}
    .right #grid .naiSetBrowserActions:has(#naiBulkSetCategories) #naiBrowseManage {display:none}
    @container (max-width:630px) {
      .right .toolbar {gap:4px;padding-inline:8px}
      .right .toolbar .libViewTools button,.right .toolbar>button {height:31px;padding-inline:7px;font-size:11px}
      .right .toolbar .libViewTools button {gap:6px}
      .right .toolbar>.naiSearchField {flex-basis:108px!important}
      .right .toolbar #naiSearchScope {padding-inline:4px}
    }
    @container (max-width:510px) {
      .right .toolbar .libViewTools button,.right .toolbar>button {padding-inline:5px}
      .right .toolbar:has(#naiCombinedFilters:not(.hidden))>.naiSearchField {flex-basis:calc(100% - 128px)!important}
      .right .toolbar .libViewTools {margin-left:auto}
      .right #grid .naiSetSubnav .naiSetReminders {margin-left:auto}
    }
    @container (min-width:460px) and (max-width:530px) {
      .right #grid .naiSetSubnav select {width:92px}
      .right #grid .naiSetSubnav button {padding-inline:4px!important}
      .right #grid .naiSetSubnav .naiReviewedLabel {font-size:11px;gap:2px}
    }
    @container (max-width:459px) {
      .right .toolbar:not(:has(#naiCombinedFilters:not(.hidden)))>.naiSearchField {flex-basis:calc(100% - 80px)!important}
    }
    #grid .naiSetTile {isolation:isolate;border-radius:9px}
    #grid .naiSetTile .naiSetCaption {bottom:0;left:0;right:0;padding:24px 7px 6px;background:linear-gradient(transparent,rgba(5,7,18,.78) 48%,rgba(5,7,18,.94));text-shadow:0 1px 3px #050819;text-align:left;display:flex;flex-direction:column;gap:2px;pointer-events:none}
    #grid .naiSetTile .libCoverName {font:650 12px/1.22 "Segoe UI",system-ui;color:white;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
    #grid .naiSetTile .naiSetCaption .naiSetCount {position:static;text-align:left;color:#d3d8ed;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:transparent;font:500 10.5px/1.15 "Segoe UI",system-ui;padding:0;text-shadow:inherit;min-width:0}
    #grid .naiSetTile .naiSetCount[data-checked=true] {color:#91eed7}
    #grid .naiSetTile:is(:hover,:focus-visible,:focus-within) .libCoverName {white-space:normal;overflow-wrap:anywhere;max-height:4.9em}
    #grid .naiSetTile:focus-visible,#grid .tile[data-id]:focus-visible {outline:2px solid #b7afff;outline-offset:-2px}
    #grid .naiSetTile .naiSetFavorite {left:5px;top:5px;width:22px;height:22px;display:grid;place-items:center;background:#0a0e21bd;border:0;border-radius:7px;padding:0!important}
    #grid .naiSetTile .naiSetFavorite:after {position:absolute;content:'';inset:-5px}
    #grid .naiSetTile .naiSetFavorite:hover {background:#26234c}
    #grid .naiSetTile .naiSetSelect {top:34px}
    #grid .naiSetTile .naiSetCoverStatus {opacity:0}
    #grid .naiSetTile:is(:hover,:focus-within) .naiSetCoverStatus {opacity:1}
    #grid .tile.libInsideSet .naiGroupBadge,#grid .tile.libInsideSet .naiSetCover216[aria-pressed=false] {opacity:0}
    #grid .tile.libInsideSet:is(:hover,:focus-within) .naiGroupBadge,#grid .tile.libInsideSet:is(:hover,:focus-within) .naiSetCover216 {opacity:1}
    #grid .tile.libInsideSet .naiMainBadge {background:#091821d9;color:#91f1d8;border-radius:6px}
    #grid .tile.libInsideSet:not(:hover):not(:focus-within):has(.naiSetCover216[aria-pressed=false]) .naiMainBadge {left:5px}
    #grid .tile.libInsideSet:not(:hover):not(:focus-within)>.naiReplacementBadge {bottom:5px}
    #grid .tile.libInsideSet .libPhotoTip {position:absolute;left:5px;bottom:5px;max-width:calc(100% - 34px);font:600 10px/1.25 system-ui;border-radius:5px;background:#090c21eb;color:#fff;padding:4px;display:none;pointer-events:none;z-index:5;overflow-wrap:anywhere}
    #grid .tile.libInsideSet:focus-visible .libPhotoTip:not(:empty) {display:block}
    @media (hover:none) {
      #grid .tile.libInsideSet .naiGroupBadge,#grid .tile.libInsideSet .naiSetCover216[aria-pressed=false],#grid .naiSetTile .naiSetCoverStatus {opacity:1}
      #grid .tile.libInsideSet .naiMainBadge {left:27px!important}
      #grid .tile.libInsideSet:has(.naiGroupBadge)>.naiReplacementBadge {bottom:24px!important}
    }
    @container (max-width:600px) {
      #grid .naiSetTile .naiSetCaption {padding:19px 5px 5px}
      #grid .naiSetTile .libCoverName {font-size:11px}
      #grid .naiSetTile .naiSetCaption .naiSetCount {font-size:10px}
    }
    #modalRoot .naiEditLibrary.libPhotoEditor {width:min(1130px,96vw)!important;max-height:94vh!important;background:#151831!important;border-color:#393d63!important;display:flex;flex-direction:column;overflow:hidden}
    .libPhotoEditor .modalHead,.libPhotoEditor .modalFoot,.libPhotoEditor .naiEditTabs {flex:none}
    #modalRoot .libPhotoEditor .modalHead {padding:16px 20px 12px!important;border:0}
    .libPhotoEditor .naiEditEyebrow {display:none}
    #modalRoot .libPhotoEditor .modalTitle {font-weight:650!important;letter-spacing:-.025em}
    .libPhotoEditor .naiEditTabs {gap:3px;padding:0 20px 14px;border-color:#303654}
    .libPhotoEditor .naiEditTabs button[aria-pressed=true] {background:#312d60!important;border-color:#7265ca!important}
    #modalRoot .libPhotoEditor .modalBody {overflow:auto;min-height:0;padding:18px 20px!important}
    .libPhotoEditor [data-edit-pane=media]:not([hidden]) {display:grid;grid-template-columns:minmax(0,1.05fr) minmax(360px,1fr);gap:24px;align-items:start}
    .libPhotoEditor .naiEditMediaHead {display:flex;align-items:stretch;flex-direction:column;gap:12px;min-width:0;margin:0;position:sticky;top:0}
    .libPhotoEditor #naiEditPreview {width:100%;height:clamp(210px,calc(94vh - 327px),540px);background:#090c1b;border-radius:10px;object-fit:contain;display:block}
    .libPhotoEditor .libFile {display:flex;align-items:center;gap:6px;flex-wrap:wrap}
    .libPhotoEditor .libFile strong {flex:1;min-width:80px;font-size:13px}
    .libPhotoEditor .libFile p {font-size:11px;margin:0;color:#b3bad4}
    .libPhotoEditor .libImageActions {display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:9px}
    .libPhotoEditor .libImageActions .naiEditActions,.libPhotoEditor .libImageActions .naiEditOriginal {margin:0}
    .libPhotoEditor .libImageActions .naiEditOriginal {margin-right:auto}
    .libPhotoEditor .libDecisions {min-width:0;display:flex;flex-direction:column;gap:18px;padding:2px 0 6px}
    .libPhotoEditor .libDecisions .naiEditSection {padding:0;border:0}
    .libPhotoEditor .libDecisions h3 {font:650 14px/1.3 "Segoe UI",system-ui;color:#f6f5ff;margin:0 0 9px}
    .libPhotoEditor .libDecisions .naiEditChoices {display:block}
    .libPhotoEditor .libDecisions .check {display:inline-flex;align-items:center;gap:7px;cursor:pointer;padding:7px 10px!important;margin:0!important;border:1px solid #3d4264;border-radius:8px;font:500 12px "Segoe UI",system-ui;background:#202541;min-width:0;max-width:100%;overflow-wrap:anywhere}
    .libPhotoEditor .libDecisions .check:has(input:checked) {color:#aff4e5;background:#163638;border-color:#39897c}
    .libPhotoEditor .libDecisions .check input {margin:0;flex:none;width:14px;height:14px;accent-color:#6bd5ba}
    .libPhotoEditor .libDecisions .check:hover {border-color:#96a3c8}
    .libPhotoEditor .libDecisions .libMeta>.check {font-weight:600;font-size:13px}
    .libPhotoEditor .libDecisions .checkGrid {display:flex;flex-wrap:wrap;gap:6px;margin:0}
    .libPhotoEditor .libDecisions #editMediaCats {margin:0}
    .libPhotoEditor .libMeta {margin-bottom:0}
    .libPhotoEditor .libHint {color:#afb8d6;font:12px/1.45 "Segoe UI",system-ui;margin:0}
    .libPhotoEditor .libMeta {display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:7px;margin-bottom:9px}
    .libPhotoEditor .libMeta h3 {margin:0}
    .libPhotoEditor #naiEditMembershipNames {font:500 12px/1.4 "Segoe UI",system-ui;color:#bdb5ff;overflow-wrap:anywhere}
    .libPhotoEditor .libImmediate {font-size:11px;letter-spacing:.08em;font-weight:650;color:#aab3d2;text-transform:uppercase;padding-top:14px;border-top:1px solid #333958;margin-bottom:-6px}
    .libPhotoEditor .libDecisions summary {color:#bcbfe1}
    .libPhotoEditor .libDecisions button:not(.primary):not(.danger),.libPhotoEditor .libImageActions button {background:#232847;border-color:#41486e;color:#e4e6ff}
    .libPhotoEditor .libDecisions button:hover,.libPhotoEditor .libImageActions button:hover {filter:brightness(1.28)}
    .libPhotoEditor .modalFoot {align-items:center;background:#12152a;flex-wrap:wrap;margin:0;padding:13px 20px}
    .libPhotoEditor #naiEditStatus {flex:1;min-width:0;overflow-wrap:anywhere;font:12px/1.35 "Segoe UI",system-ui}
    #modalRoot .libPhotoEditor #naiEditStatus[data-help] {color:#b9c2df!important}
    .libPhotoEditor:has([data-edit-pane=media][hidden]) #naiEditStatus {display:none}
    .libPhotoEditor .modalFoot button {padding:9px 15px!important}
    @media(max-width:830px) {
      .libPhotoEditor [data-edit-pane=media]:not([hidden]) {display:flex;flex-direction:column;align-items:stretch;gap:20px}
      .libPhotoEditor .naiEditMediaHead {position:static}
      .libPhotoEditor #naiEditPreview {height:clamp(160px,33vh,380px)}
    }
    @media(max-height:600px) {
      .libPhotoEditor .naiEditMediaHead {position:static}
      #modalRoot .libPhotoEditor .modalHead {padding-block:6px!important}
      .libPhotoEditor .naiEditTabs {padding-bottom:6px}
    }
  `;
  root.append(style);
  root.naiEditorPhoto=(img,m)=>{
    img.alt=m.original_name||'Selected photo';
    img.onerror=()=>{img.onerror=null;root.naiLoadThumbnail(m.id,img)};
    img.src=root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(m.id)+'/original',location.href));
  };
  root.naiEditLayout=(wrap,m)=>{
    const pane=wrap.querySelector('[data-edit-pane=media]');
    const head=pane.querySelector('.naiEditMediaHead');
    if(!head||m.media_type==='video')return;
    const dialog=wrap.querySelector('.naiEditLibrary');
    dialog.classList.add('libPhotoEditor');
    dialog.querySelector('.modalTitle').textContent='Edit Library  ·  '+id('characterSelect').selectedOptions[0].textContent;
    const right=el('div','libDecisions');
    const [placement,sets,flags,files]=pane.querySelectorAll(':scope > .naiEditSection');
    const main=placement.querySelector('.check');
    main.querySelector('span').textContent='Show in Main';
    placement.querySelector('h3').textContent='Placement';
    const cats=placement.querySelector('#editMediaCats');
    const catsBlock=el('div','naiEditSection');
    catsBlock.append(el('h3','','Categories'),cats);
    const top=el('div','libMeta');
    top.append(placement.querySelector('h3'),main);
    placement.prepend(top);
    placement.querySelector('.naiEditChoices').remove();
    const meta=head.querySelector('div'),file=el('div','libFile');
    const dim=meta.querySelector('p');
    dim.textContent=m.width&&m.height?m.width+' × '+m.height+' px':dim.textContent;
    file.append(meta.querySelector('strong'),dim);
    const controls=el('div','libImageActions');
    controls.append(meta.querySelector('.naiEditOriginal'),meta.querySelector('.naiEditActions'));
    const membership=meta.querySelector('#naiEditMembershipNames');
    sets.querySelector('h3').after(membership);
    meta.append(file,controls);
    if(!m.in_review&&!m.in_purgatory)flags.querySelector('p')?.remove();
    right.append(placement,catsBlock,el('div','libImmediate','Changes below apply immediately'),sets,flags,files);
    pane.append(right);
    const status=dialog.querySelector('#naiEditStatus');
    const initial=[...right.querySelectorAll('input[type=checkbox]')].map(box=>[box,box.checked]);
    const dirty=()=>initial.some(([box,v])=>v!==box.checked);
    const box=main.querySelector('input'),hint=el('p','libHint','Adding a regular category also adds this photo to Main.');
    hint.hidden=true;catsBlock.append(hint);
    const char=root.naiGetLibrary().characters.find(c=>c.id===m.character_id);
    const normal=new Set((char?.categories||[]).filter(c=>!c.ghost).map(c=>c.id));
    let preferred=box.checked;
    const message=()=>{
      const implied=[...cats.querySelectorAll('input[data-catid]:checked')].some(n=>normal.has(n.dataset.catid)&&!(m.categories||[]).includes(n.dataset.catid));
      box.checked=implied||preferred;
      box.disabled=implied;
      hint.hidden=!implied;
      status.textContent=dirty()?'Unsaved changes':'';
      status.toggleAttribute('data-help',true);
    };
    box.addEventListener('change',()=>{preferred=box.checked});
    right.addEventListener('change',message);
    new MutationObserver(()=>status.toggleAttribute('data-help',status.textContent==='Unsaved changes'||status.textContent==='Rotation saved.')).observe(status,{childList:true});
    message();
  };
  function activate(tile){
    tile.tabIndex=0;
    tile.addEventListener('keydown',e=>{
      if(e.target!==tile||!['Enter',' '].includes(e.key))return;
      e.preventDefault();e.stopPropagation();tile.click();
    });
  }
  root.naiStyleCover=(tile,set,caption,count)=>{
    activate(tile);
    const name=el('span','libCoverName',set.name||'Untitled');
    count.dataset.checked=String(!!set.reviewed);
    caption.replaceChildren(name,count);
    tile.setAttribute('aria-label',tile.title);
    tile.addEventListener('focusin',()=>caption.title=tile.title);
  };
  root.naiQuietBadges=(tile,m)=>{
    if(!tile.classList.contains('libInsideSet')){
      activate(tile);tile.classList.add('libInsideSet');
      tile.append(el('span','libPhotoTip'));
    }
    const labels=[];
    for(const [selector,text] of [['.naiMainBadge','Main'],['.naiReplacementBadge','Needs replacement'],['.naiDuoBadge','Duo'],['.naiTrioBadge','Trio'],['.naiSetCover216[aria-pressed=true]','Cover']]){
      if(tile.querySelector(selector))labels.push(text);
    }
    tile.querySelector('.libPhotoTip').textContent=labels.join(' · ');
    tile.setAttribute('aria-label',[m?.original_name,...labels].filter(Boolean).join(', '));
  };
})();
