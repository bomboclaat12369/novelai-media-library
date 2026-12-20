// Standalone interface tokens. Retain the application's semantic colors and card renderer.
(() => {
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root?.naiLibraryMenu) return;

  // Individual feature stylesheets predate the shared palette. Translate their
  // cool surface and ink colors at stylesheet load, never per gallery item.
  const protectedArt=/rarity|rank(?!HistoryPanel|HistoryHead)|edition|naiBase|naiCard(?!DebugPanel)|naiEncore|naiTrio|naiDuo|trophy|medal|foil|tier|rar(e|ity)|legendary|\.naiBattlePhoto/i;
  const shades=[
    [18,'#100f0e'],[27,'#171513'],[37,'#1e1b18'],[48,'#282420'],
    [61,'#342f2a'],[80,'#463e35'],[104,'#645747'],[134,'#93816a'],
    [158,'#b9a78e'],[185,'#c5b8a7'],[213,'#ddcfbc'],[256,'#f6eee2']
  ];
  function convert(match,rs,gs,bs,alpha) {
    const r=+rs,g=+gs,b=+bs;
    if(b<=r||b<g||g-r>44||b-g>160)return match;
    const accent=b>125 && b-g>46 && b-r>34;
    const color=accent?(g<100?'#94682e':g<155?'#d8a353':'#f5cb82')
      :shades.find(([end])=>g<end)[1];
    return alpha==null?color:color+Math.round(+alpha*255).toString(16).padStart(2,'0');
  }
  function warm(rules){
    for(const rule of rules){
      if(rule.cssRules)warm(rule.cssRules);
      if(!rule.selectorText||!rule.style||protectedArt.test(rule.selectorText))continue;
      const s=rule.style;
      for(const prop of Array.from(s)){
        if(!/color|shadow|background-image|^outline$|^fill$|^stroke$/.test(prop))continue;
        const value=s.getPropertyValue(prop);
        if(!value.includes('rgb')||value.includes('url('))continue;
        const adjusted=value.replace(/rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)/g,convert);
        if(value!==adjusted)s.setProperty(prop,adjusted,s.getPropertyPriority(prop));
      }
    }
  }
  function apply(style){
    if(style.tagName==='STYLE' && style.sheet && !style.hasAttribute('data-amber'))warm(style.sheet.cssRules);
  }
  root.querySelectorAll('style').forEach(apply);
  new MutationObserver(records=>{
    for(const record of records)record.addedNodes.forEach(apply);
  }).observe(root,{childList:true});
  const style=document.createElement('style');
  style.dataset.amber='';
  style.textContent=`
    :host {--canvas:#151311;--sheet:#201d1a;--lift:#2d2823;--line:#51473b;--muted:#c8bcac;
      --ink:#fff6e8;--gold:#f4c46f;--tint:#49361e;--deep:#110f0e;color-scheme:dark;
      --type:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
    .app, .naiLibPopup, .naiProfile, .naiBattleWrap, .naiCollectionOverlay {font-family:var(--type);color:var(--ink)}
    * {scrollbar-color:#766956 transparent;scrollbar-width:thin;accent-color:var(--gold)}
    :is(button,a,input,textarea,select,[tabindex]):focus-visible {outline:2px solid var(--gold)!important;outline-offset:-2px}
    :is(button,input,textarea,select) {font-family:var(--type);transition:background-color 90ms,border-color 90ms}
    :is(input,textarea)::placeholder {color:#b6a997}
    button:not(:disabled),select:not(:disabled) {cursor:pointer}
    :is(button,select):disabled {cursor:default}
    .app .panel {background:var(--canvas);color:var(--ink);border:none}
    .app .modalWrap,.naiProfile,.naiCropWrap,.naiMatchWrap,.naiMissingOverlay,.naiScanWrap,.naiManualSearchWrap,.naiWorkflowOverlay,.naiCollectionOverlay {background-color:rgba(13,11,10,.94)!important}
    .app .modal,.app .modal.naiEditLibrary,.app .naiLibPopup,.naiProfilePanel,.naiMatchDialog,.naiCropModal,.naiPostDialog,
    .naiBattleWrap .naiBattleBoard,.naiMissingPanel,.naiScanPanel,.naiRankHistoryPanel,.naiWorkflowPanel,.naiCardDebugPanel,.naiSetToolsDialog,.naiSetUnfoldPanel {
      background:var(--sheet)!important;color:var(--ink)!important;border:1px solid var(--line)!important;
      border-radius:14px!important;box-shadow:0 20px 58px #08050280!important}
    .app .modalHead,.app .modalFoot,.naiProfileHead,.naiProfileFoot,.naiBattleHead,.naiCropHead,.naiCropFoot,.naiMatchHead,.naiMatchFoot,
    .naiCollectionHeader,.naiPostBar,.naiGalleryHead,.naiRapidQueueFoot,.naiRapidQueueHead,.naiRankHistoryHead {
      background:var(--canvas)!important;border-color:var(--line)!important;color:var(--ink)!important}
    .app .modalTitle,.naiProfileHead h2,.naiMatchHead h2 {font:600 19px/1.3 var(--type)!important;letter-spacing:-.02em}
    .app .modal .muted,.app .modal .libHint,.naiProfileMuted,.naiMatchNote,.naiBattleMuted {color:var(--muted)!important}
    .app .modal :is(h3,legend),.naiProfile .naiEyebrow,.naiProfilePanel h3 {color:var(--gold)!important}
    .app :is(input,textarea,select):not([type=checkbox],[type=radio],[type=range],[type=color],[type=file]),
    :is(.naiBattleWrap,.naiProfile,.naiWorkflowPanel,.naiMissingPanel,.naiMatchDialog,.naiCollectionOverlay) :is(select,textarea,input[type=text],input[type=search]) {
      background-color:var(--deep)!important;color:var(--ink)!important;border-color:var(--line)!important;border-radius:7px}
    :is(.app,.naiBattleWrap,.naiProfile,.naiWorkflowPanel,.naiMissingPanel,.naiMatchDialog) :is(select,textarea,input):focus {border-color:var(--gold)!important}
    .app :is(input[type=checkbox],input[type=radio],input[type=range],progress) {accent-color:var(--gold)!important}
    .app .modal button:not([class*="Card"],[class*="Rank"],.danger,.primary):not(:disabled):hover,
    .app .naiLibPopup button:not(:disabled):hover,.naiProfile button:not(:disabled):hover,.naiBattleHead button:not(:disabled):hover {background-color:#493b2c!important;color:var(--ink)!important}
    .app button.primary:not(.danger),.app .modal button.primary,.app .naiEditTabs button.active,
    .naiBattleWrap button.naiBattlePrimary,.naiProfileTabs button[aria-pressed=true],.app .modal button[data-active=true],
    .app .modal .tab.active,.app .modal .check:has(input:checked),.app .modal .naiEditTabs button[aria-selected=true] {
      background:var(--gold)!important;color:#241909!important;border-color:var(--gold)!important}
    .app .modal button.primary:not(:disabled):hover,.naiBattleWrap button.naiBattlePrimary:hover {background:#ffda92!important;color:#201708!important}
    .app .modal :is(.naiEditSection,.naiEditTabs,.naiEditMediaHead,.naiEditChoices,.naiSetManagerFoot,.row,.libFile) {border-color:var(--line)!important}
    .app .modal :is(.dropZone,.check:not(:has(input:checked)),.naiEditSection,.naiEditMediaHead,.libPhotoPreview) {background-color:var(--canvas);color:var(--ink)}
    .app .naiLibPopup {padding:8px;gap:3px;border-radius:11px!important;box-shadow:0 12px 32px #0008!important}
    .app .naiLibPopup :is(label,button:not(.danger,.primary)) {color:var(--ink)}
    .app .naiLibPopup button:is(:focus-visible,[aria-pressed=true],.active){background-color:var(--tint)!important;color:var(--gold)!important}
    .app .naiLibPopup button:disabled {opacity:.5}
    .app .naiLibPopup select {max-width:100%}
    .app .naiLibPopup .danger,.app .naiLibPopup #naiDeleteOpenSet {color:#ffb6a1}
    .app #grid .tile,.app #grid .naiSetTile {border-radius:7px;background-color:var(--deep);color:var(--ink)}
    .app #grid .tile:hover,.app #grid .naiSetTile:hover {border-color:var(--gold)!important}
    .app #grid .tile:is(.selected,.active,[data-viewer]) {outline:2px solid var(--gold);outline-offset:-2px}
    .app #grid .tile .naiPickMain {background:var(--gold)!important;color:var(--deep)!important;border-color:var(--deep)!important}
    .app #grid .tile .libPhotoTip {background:var(--sheet)!important;color:var(--ink)!important}
    /* Keep persistent states inside the tile and the transient gold ring outside.
       The badge is the source of truth, including after Undo and grid recycling. */
    .app #grid {--gl-reminder:#56ded2;--gl-replace:#ff796f}
    .app #grid .tile:has(> .naiReplacementBadge) {--gl-marker:var(--gl-replace)}
    .app #grid .tile:has(> .naiReplacementBadge) {
      border-color:var(--gl-marker)!important}
    .app #grid .tile:has(> .naiReplacementBadge)::before {
      content:"";position:absolute;inset:0;z-index:7;pointer-events:none;border-radius:6px;
      box-shadow:inset 0 0 0 2px var(--gl-marker),inset 0 0 0 3px #100e0c99}
    .app #grid .naiSetTile[aria-current=location] .naiSetCaption {
      background:linear-gradient(transparent,#675293 45%,#49336e)}
    .app #grid .naiSetTile[aria-current=location] .naiSetCaption .naiSetCount {color:#f1eaff}
    .app #grid .naiSetTile[aria-current=location]:not(:hover) {border-color:#c6acff}
    .app #grid .tile:has(> .naiReplacementBadge):is(:hover,:focus-visible,.active,.selected,[data-viewer],.naiPicked,:has(.naiPickMain)) {
      outline:2px solid var(--gold)!important;outline-offset:0!important}
    .app #grid .naiSetTile .naiSetReminderBadge {
      background:#072c2b;color:#bafff9;border:1px solid var(--gl-reminder);
      padding:2px 4px;font:700 10px/1.2 var(--type);box-shadow:0 1px 3px #0008}
    .app #grid .tile > .naiReplacementBadge {
      display:grid;place-items:center;height:21px;min-width:21px;padding:0 3px;
      border-radius:5px;background:var(--gl-replace);color:#260908;
      font:700 16px/1 "Segoe UI Symbol",var(--type);box-shadow:0 0 0 1px #260908b3;z-index:5}
    /* Shared menu hierarchy. Keep image, card and voting targets at their native size. */
    .naiBattleWrap .naiBattleHead,.naiProfile .naiProfileHead,.naiMatchDialog .naiMatchHead,
    .naiPostDialog .naiPostBar,.naiWorkflowPanel .modalHead,.naiMissingPanel .modalHead {
      padding:10px 14px;border-bottom:1px solid var(--line);border-radius:10px 10px 0 0}
    .naiBattleWrap .naiBattleHead h2,.naiProfileHead h2,.naiMatchHead h2,.naiPostBar h2,
    .app .modal .modalTitle,.naiMissingPanel h2,.naiWorkflowPanel h2 {font:600 18px/1.3 var(--type)!important;letter-spacing:-.02em;color:var(--ink)}
    .naiBattleWrap .naiBattleTools,.naiBattleWrap .naiBattleActions,.naiProfileTools,.naiSetTools,.naiGalleryTools,.naiRapidTools,.naiCropToolbar {
      background:var(--sheet);border-radius:9px;gap:7px;color:var(--muted)}
    /* Battles covers the Library completely, including the gaps between cards. */
    .naiBattleWrap, .naiBattleWrap .naiBattleLight {
      --inlay:transparent calc(15% - 1px),#edbc6a36 15%,transparent calc(15% + 1px),
        transparent calc(16% - 1px),#edbc6a18 16%,#edbc6a05 20%,transparent calc(20% + 1px);
      background:
        linear-gradient(55deg,var(--inlay)),linear-gradient(-55deg,var(--inlay)),
        linear-gradient(125deg,var(--inlay)),linear-gradient(-125deg,var(--inlay)),
        radial-gradient(ellipse 34% 54% at 25% 54%,#efae4833,transparent),
        radial-gradient(ellipse 34% 54% at 75% 54%,#efae4833,transparent),
        #101011!important;
    }
    .naiBattleArena[data-matchup=true]::before {
      content:"";position:absolute;left:50%;top:7%;bottom:19%;width:1px;pointer-events:none;
      background:linear-gradient(transparent,#e9b96c66 50%,transparent);
    }
    .naiBattleWrap .naiBattleTools,.naiBattleWrap .naiBattleActions {padding:7px 10px;border:1px solid var(--line);font:13px var(--type)}
    .naiBattleWrap .naiBattleTools label {font-size:12px;color:var(--muted)}
    .naiBattleWrap .naiBattleTools select {font-size:13px}
    .naiBattleWrap .naiBattleBoard {padding:10px}
    .naiBattleWrap .naiBattleStatus,.naiBattleWrap .naiBattleNote {padding-left:6px;font-family:var(--type)}
    .naiBattleWrap .naiBattleNote,.naiProfile .naiProfileMuted,.app .modal .naiSetDialogStatus {color:var(--muted)!important}
    .naiProfile .naiProfileField {padding:10px 12px;border-radius:9px;background:#191714;border:1px solid #423930}
    .naiProfile .naiProfileField label {color:var(--muted);font:500 12px var(--type)}
    .naiProfile .naiProfileFoot,.app .modalFoot,.naiMatchFoot,.naiCropFoot,.naiSetManagerFoot {border-top:1px solid var(--line)}
    .naiProfile .naiProfileFoot {padding:10px 14px;border-radius:0 0 10px 10px}
    .app .modal .naiEditTabs button[aria-pressed=true],.app .modal .tabs .active,.naiProfile .naiProfileTabs button[aria-pressed=true] {
      background:var(--tint)!important;color:var(--gold)!important;border-color:#876334!important}
    .app .modal .naiSetToolsRow,.app .modal .naiReviewSetRow,.app .modal .naiCategoryManageRow,.app .modal .naiSetEditorTop {
      border-color:var(--line);border-radius:8px;background:var(--canvas);color:var(--ink)}
    .app .modal .naiSetToolsRow:hover,.app .modal .naiReviewSetRow:hover {background:var(--lift)}
    .app .modal .naiRapidSectionTitle,.app .modal .naiQueueHead270,.app .modal .naiSetToolsName,.app .modal .naiSetQueueHead {color:var(--gold)}
    .app .modal :is(.naiRapidGridPanel,.reviewStage),.naiMatchDialog .naiMatchZoom {background-color:var(--deep);border-color:var(--line)}
    :is(.naiBattleTools,.naiBattleActions,.naiProfileTools,.naiProfileFoot,.naiMatchHead,.naiMatchFoot,.naiCropFoot,.naiGalleryTools,
      .naiSetToolsActions,.naiSetBrowserActions,.naiWorkflowPanel,.naiMissingPanel,.naiFilterActions,.naiRapidTools,.naiSetManagerFoot,.naiPostBar,.naiLibraryMenu)
      button:not(.danger,.primary,.naiBattlePrimary,.active,[aria-pressed=true],[class*="Rank"],[class*="Card"]){
      background-color:var(--lift);color:var(--ink);border-color:var(--line);border-radius:7px;font-family:var(--type)}
    :is(.naiBattleTools,.naiBattleActions,.naiProfileTools,.naiProfileFoot,.naiMatchHead,.naiMatchFoot,.naiCropFoot,.naiGalleryTools,
      .naiSetToolsActions,.naiSetBrowserActions,.naiWorkflowPanel,.naiMissingPanel,.naiFilterActions,.naiRapidTools,.naiSetManagerFoot,.naiPostBar,.naiLibraryMenu)
      button:not(:disabled,.danger,.primary,.naiBattlePrimary,[class*="Rank"],[class*="Card"]):is(:hover,[aria-pressed=true]) {
      background-color:var(--tint)!important;color:var(--gold)!important;border-color:#886939!important}
    .app .modal :is(.primary,.danger):not(:disabled),.naiProfileTabs button,.naiBattlePrimary {font-weight:600}
    .app .modal .danger:not(:disabled) {color:#ffd2c8!important;background:#562b25!important;border-color:#975041!important}
    @media(prefers-reduced-motion:reduce){:is(button,input,textarea,select){transition:none}}
  `;
  root.append(style);
})();
