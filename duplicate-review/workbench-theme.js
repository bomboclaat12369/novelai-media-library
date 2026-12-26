// Shared offline Library appearance. Keep the original action nodes and event handlers.
(()=>{
 'use strict';
 const id=name=>document.getElementById(name);
 const el=(tag,cls='',text='')=>{
  const node=document.createElement(tag);node.className=cls;node.textContent=text;return node;
 };
 // Warm the older panels once at load. Only touch cool neutrals in local stylesheets.
 // Keep artwork, image data, color tags, warnings and other semantic hues intact.
 const shades=['#100f0e','#171513','#201d1a','#282420','#342f2a','#463e35','#645747','#93816a','#b9a78e','#c5b8a7','#ddcfbc','#fff6e8'];
 function warm(css){
  return css.replace(/rgba?\((\d+), (\d+), (\d+)(?:, ([.\d]+))?\)/g,(original,r,g,b,a)=>{
   r=+r;g=+g;b=+b;
   if(b<=r||b<g||b-r>42||g-r>31)return original;
   return shades[[18,27,37,48,61,80,104,134,158,185,213,256].findIndex(n=>g<n)]+
    (a==null?'':Math.round(+a*255).toString(16).padStart(2,'0'));
  });
 }
 function tone(rules){
  for(const rule of rules){
   if(rule.cssRules)tone(rule.cssRules);
   if(!rule.selectorText||/swatch|color-chip|color-tag/i.test(rule.selectorText))continue;
   for(const key of [...rule.style]){
    if(!/color|shadow|background-image/.test(key))continue;
    const old=rule.style.getPropertyValue(key),next=warm(old);
    if(old!==next)rule.style.setProperty(key,next,rule.style.getPropertyPriority(key));
   }
  }
 }
 for(const sheet of document.styleSheets)if(!sheet.href)tone(sheet.cssRules);

 const style=el('style');
 style.textContent=`
 :root{--canvas:#151311;--sheet:#201d1a;--lift:#2d2823;--line:#51473b;--muted:#c8bcac;
  --ink:#fff6e8;--gold:#f4c46f;--tint:#49361e;--deep:#110f0e;--soft:#39332c;
  --type:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;--bg:var(--canvas);
  --text:var(--ink);--panel:var(--sheet);--accent:var(--gold);color-scheme:dark;background:var(--canvas);color:var(--ink)}
 body,dialog,dialog.downloads{font-family:var(--type);color:var(--ink)}
 body{background:var(--canvas);font-variant-numeric:tabular-nums}
 *{scrollbar-color:#766956 transparent;scrollbar-width:thin;accent-color:var(--gold)}
 :is(button,input,select,textarea){font-family:inherit}
 :is(button,a,input,textarea,select,summary,[tabindex]):focus-visible{outline:2px solid var(--gold)!important;outline-offset:-2px}
 :is(input,textarea)::placeholder{color:#b6a997}
 :where(button,select,summary,a){transition:background-color 90ms,border-color 90ms}
 body button,body select,body textarea,body input:not([type=range],[type=checkbox],[type=radio],[type=color]){
  color:var(--ink);background-color:var(--lift);border:1px solid var(--line);border-radius:7px}
 body :is(input[type=text],input[type=search],textarea,select){background-color:var(--deep)}
 body :is(button,select):not(:disabled):hover{background-color:#3d352c;border-color:#897052}
 body :is(button.primary,button.primary:not(:disabled):hover){border-color:transparent;background:var(--gold);color:#251907;font-weight:650}
 body button.primary:not(:disabled):hover{background:#ffda93}
 body :is(button.quiet,a){color:var(--muted)}
 body a:hover,body .eyebrow,body .tag,body .section-title{color:var(--gold)}
 body>header{background:var(--sheet);border-color:var(--line)}
 body>header h1{font-size:20px;letter-spacing:-.025em;font-weight:650}
 body>header :is(.eyebrow,.tag){font-size:10px;letter-spacing:.13em}
 body>header button,body>header select{min-height:32px;font-size:13px;padding:6px 10px}
 body>header a{text-decoration:none}
 body dialog:not(:fullscreen):not(.ad-duplicate-review),body dialog.downloads{
  background:var(--sheet);border:1px solid var(--line);border-radius:14px;box-shadow:0 20px 58px #08050280}
 dialog::backdrop{background:#0d0b0ac9}
 body :is(.dl-header,.dl-phase,.dl-hero,.ad-box,.dl-metrics,.dl-metric,.dl-thread,.dl-actions,.dl-summary,.dl-card,.ad-grid article){
  border-color:var(--line);color:var(--ink)}
 .downloads :is(.dl-header,.ad-box,.dl-hero,.ad-grid article){background:var(--sheet)}
 .downloads .dl-body,.downloads .dl-metrics,.downloads .ad-inbox .dl-actions{background:var(--canvas)}
 .downloads .dl-header h2{font-size:20px;letter-spacing:-.02em}
 .downloads .ad-picks label{background:var(--lift);border-color:var(--line)}
 .downloads .ad-picks label:has(:checked){background:var(--tint);border-color:#926d38}
 .downloads .dl-actions :is(button,select){font-size:13px;border-radius:7px}
 body :is(.group-list,.stats,.controls,.setup,.status,.review-layout,.summary,.folder){border-color:var(--line)}
 body .stats strong,body .stats b{color:var(--gold)}
 body .folder{padding-block:10px}
 body :is(.hint,.note,.muted){color:var(--muted)}
 body progress{accent-color:var(--gold)}
 body :is(select,button):disabled{cursor:default}
 /* Collection toolbar */
 body.wb>header{padding:10px 16px;min-height:60px;gap:14px;flex-wrap:nowrap}
 body.wb>header>div:first-child{display:flex;align-items:center;gap:9px}
 body.wb>header .eyebrow,#collectionLabel{display:none}
 body.wb>header h1{white-space:nowrap;font-size:19px;margin:0}
 .wb-mark{width:29px;height:29px;flex:none;color:var(--gold)}
 body.wb>header>.row{display:flex;align-items:center;gap:7px;min-width:0;flex:1;margin:0;flex-wrap:wrap}
 body.wb>header>.row>button:not(.primary):not(#programUpdate){background:transparent;border-color:transparent;color:var(--ink)}
 body.wb>header>.row>button:not(.primary):not(:disabled):hover{background:var(--lift);color:var(--gold)}
 #collectionPicker{font-weight:600;font-size:15px;border-radius:7px 0 0 7px;max-width:min(23vw,230px);background:var(--lift);color:var(--gold)}
 body.wb>header #profileSearch{display:grid;place-items:center;background:var(--lift);border:1px solid var(--line);
  border-radius:0 7px 7px 0;margin-left:-8px;color:var(--gold);padding:0;width:33px;min-height:34px}
 #profileSearch svg{width:17px}
 #profileChooser{width:min(312px,92vw);max-height:min(470px,70vh);padding:10px;margin:0;overflow:auto;color:var(--ink);
  background:var(--sheet);border:1px solid var(--line);border-radius:12px;box-shadow:0 16px 48px #080502ab}
 #profileChooser :is(input,button){width:100%;text-align:left;padding:9px}
 #profileChooser input{position:sticky;top:0;background:var(--deep)}
 #profileChooser button{margin-top:4px;border-color:transparent;background:transparent}
 #profileChooser button:is(:hover,[aria-current=true]){color:var(--gold);background:var(--tint)}
 #totals{flex:1 1 125px;min-width:0;font-size:12px;line-height:1.4;color:var(--muted);text-align:center}
 #shootWorkbenchTools{display:block;order:2;color:var(--ink)}
 #shootWorkbenchTools summary{font-size:13px;padding:7px 10px;background:var(--lift);border-radius:7px;border:1px solid var(--line)}
 #shootWorkbenchTools[open] summary{color:var(--gold)}
 #shootWorkbenchTools>div,#workspace .shoot-organizer-tools>div{
  background:var(--sheet);border:1px solid var(--line);border-radius:10px;padding:6px;box-shadow:0 14px 38px #080502a8;z-index:15}
 #shootWorkbenchTools>div{width:min(255px,90vw);max-height:65vh;overflow:auto;flex-direction:column;flex-wrap:nowrap;align-items:stretch;gap:2px}
 #shootWorkbenchTools>div>:is(a,button){color:var(--ink);display:block;background:transparent;border:0;text-align:left;font-size:14px;padding:8px 10px}
 #shootWorkbenchTools>div>:is(a,button):not(:disabled):hover{background:var(--lift);color:var(--gold)}
 #shootWorkbenchTools>div>.hidden{display:none}
 #shootWorkbenchTools>div a{border-radius:6px}
 body.wb #applyDrafts{order:3}
 body.wb #browseVideos{background:transparent;color:var(--ink);font-weight:500}
 body.wb #openDownloads{max-width:250px;white-space:normal}
 body.wb #programUpdate{margin:0!important}
 body.wb #workspace{height:calc(100dvh - var(--shoot-organizer-header,64px));min-height:0}
 #workspace>nav{background:var(--sheet);padding:0 11px 12px;border-color:var(--line)}
 #workspace .tabs{border-bottom:1px solid var(--line);border-radius:0;gap:4px;margin:0 0 10px;
   background:var(--sheet);position:sticky;top:0;z-index:3;padding:0}
 #workspace .tabs button{border-radius:0;background:transparent;color:var(--muted);font-size:14px;line-height:1.15;
   min-height:46px;font-weight:600;padding:8px 3px;white-space:nowrap;flex:1 1 auto}
 #workspace:not(.matching) .tabs .active,#workspace.matching .tabs #autoSets{color:var(--gold);background:transparent;box-shadow:inset 0 -3px var(--gold)}
 #workspace>nav :is(select,input:not([type=checkbox])){font-size:13px;padding:7px 9px;margin-top:6px}
 #workspace>nav .post{border-radius:7px;padding:9px 10px;margin:3px 0 0;border:1px solid transparent;background:transparent}
 #workspace>nav .post:hover{background:var(--lift)}
 #workspace>nav .post.active{background:var(--tint);border-color:#70502b;color:var(--gold)}
 #workspace>nav .post strong{font-size:14px;font-weight:600}
 #workspace>nav .post small{margin-top:3px;font-size:12px;color:var(--muted)}
 #postList .post .nav-cover{float:left;width:39px;height:46px;object-fit:cover;border-radius:5px;margin:0 9px 0 0}
 #workspace #postList .post:has(.nav-cover){min-height:60px;padding:7px}
 #workspace #postList .post small{white-space:normal;line-height:1.4;overflow:hidden}
 #workspace #postList .post .instagram-tag{font-size:10px;padding:1px 5px}
 #workspace #groupToggle button{border:0;background:transparent;color:var(--muted)}
 #workspace #groupToggle button[aria-pressed=true]{color:var(--gold);background:var(--tint)}
 #workspace .nav-label{padding:12px 5px 4px;font-size:11px;font-weight:600;letter-spacing:.09em}
 #workspace>nav>.row{display:grid;grid-template-columns:1fr 1fr;gap:2px;border-block:1px solid var(--soft);padding:6px 0}
 #workspace>nav>.row button{margin:0;font-size:12px;padding:6px 7px;border-color:transparent;background:transparent;text-align:left;color:var(--muted)}
 #workspace>nav>.row button:hover{background:var(--lift);color:var(--ink)}
 #workspace>nav>.row button.primary{background:var(--tint);color:var(--gold)}
 #workspace>nav>.row #startedSetAdditions{grid-column:1/-1}
 #workspace .progressbox{background:var(--canvas);padding:10px;margin:12px 0}
 #workspace #collectionNext{width:100%;margin:0 0 10px;padding:9px 10px;text-align:left;color:var(--gold);background:var(--tint);border-color:#745532;white-space:normal}
 #workspace #collectionNext:hover:not(:disabled){border-color:var(--gold)}
 #workspace #collectionNext[hidden]{display:none}
 #workspace .toolbar{padding:12px 16px;min-height:0;background:var(--canvas)}
 #workspace .toolbar .row{gap:6px;margin-top:7px}
 #workspace h2{font-size:18px;font-weight:600;letter-spacing:-.015em}
 #workspace button.small,#workspace select.small{font-size:12px;padding:6px 8px}
 #workspace .grid{padding:12px 16px 36px;gap:11px}
 #workspace :is(.card,.match-photo,.filmstrip-run){border-radius:8px;background:var(--sheet);border-color:var(--soft)}
 #workspace .card.selected,#workspace .match-photo:has(input:checked),#workspace .filmstrip-run.staged{border-color:var(--gold);background:var(--tint)}
 #workspace .card img,#workspace .match-photo>button:first-child,#workspace .likely-enlarge{background-color:var(--deep)}
 #workspace .card footer{padding:6px;gap:5px;min-height:38px}
 #workspace .basket{padding:9px 14px;gap:6px;background:var(--sheet)}
 #workspace .basket :is(button,select,input){min-height:31px;font-size:13px;padding:5px 9px}
 #workspace .basket #save{margin-inline-start:auto}
 #workspace .basket:has(#queueIndividuals:disabled) :is(#unsortSelected,#discardSelected,#editSelectedImage,#queueIndividuals):disabled{display:none}
 #workspace .basket #queueIndividuals:not(:disabled){background:var(--lift);color:var(--ink);border-color:var(--line);font-weight:500}
 #workspace .toolbar :is(button,select).small{min-height:31px}
 #workspace .toolbar .row>.quiet:not(.primary){border-color:transparent}
 #workspace .toolbar .row>.quiet:not(.primary):hover{border-color:var(--line)}
 #workspace .basket #selectionCount{color:var(--gold)}
 #workspace .right{background:var(--sheet)}
 #workspace .right-head{padding:14px 12px}
 #workspace .right-head p{margin-top:5px;line-height:1.45}
 #workspace .right-head h2{margin:0}
 #workspace :is(.right-head,.match-related-list) .section-title{font-size:11px;letter-spacing:.08em;color:var(--muted)}
 #viewer[open]{background:var(--deep);padding:8px;border-radius:10px}
 #viewer>.row{gap:5px;padding:2px 4px 8px}
 #viewer>.row button{font-size:13px;padding:5px 8px}
 #viewerName{font-size:13px;color:var(--muted)}
 /* Matching workspace */
 #workspace.matching>nav{display:flex;flex-direction:column;min-height:0}
 #workspace.matching #matchNavigation,#matchQueue{display:flex;flex:1;flex-direction:column;min-height:0}
 #matchingTools{margin:0 0 6px;font-size:13px}
 .match-intake{width:min(92%,580px);margin:10vh auto;padding:24px;background:var(--sheet);border:1px solid var(--line);border-radius:10px}
 .match-intake progress{display:block;margin:18px 0}
 .match-intake label{display:none}
 #matchingTools summary{padding:6px 8px;background:var(--lift);border-radius:6px;color:var(--gold);font-weight:600}
 #matchingTools[open]{max-height:38vh;overflow:auto;flex-shrink:0}
 #matchingTools .row{gap:5px}
 #matchingTools p{line-height:1.4;font-size:12px;color:var(--muted);margin:8px 0}
 #matchingTools section{padding:2px}
 #matchingTools section button{font-size:12px;padding:6px}
 #matchQueue .review-links{display:grid;grid-template-columns:1fr 1fr;gap:3px;margin:4px 0 8px}
 #matchQueue .review-link{display:flex;align-items:center;justify-content:space-between;gap:3px;
  padding:7px;font-size:12px;text-align:left;color:var(--muted);background:transparent;border-color:transparent}
 #matchQueue .review-link:hover{color:var(--ink);background:var(--lift)}
 #matchQueue .review-link[aria-pressed=true]{background:var(--tint);color:var(--gold);border-color:#715128}
 #matchQueue .review-link small{font-size:11px;font-weight:600;color:inherit}
 #matchQueue .review-links .review-link{min-width:0;overflow-wrap:anywhere}
 #matchQueue .match-range label{font-size:12px;margin:4px 0}
 #matchQueue .match-range label:first-of-type select{margin:0}
 #matchQueue[data-list=matched] .match-range label:first-of-type{display:none}
 #matchQueue label.period{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:6px}
 #matchQueue label.period select{margin:0}
 #matchQueue label.period .review-meter{grid-column:1/-1;margin:0}
 #matchQueue .review-meter{margin-top:10px}
 #matchQueue .review-meter small{font-size:12px}
 #matchQueue progress{display:block;width:100%;height:6px;margin-top:5px}
 #matchQueue .review-rows{overflow-y:auto;min-height:130px;overscroll-behavior:contain}
 #matchQueue .match-queue-row[hidden]{display:none}
 #matchQueue .match-queue-row{gap:9px;padding:6px}
 #matchQueue .match-queue-row img{width:43px;height:51px;border-radius:5px}
 #matchQueue .review-complete small{color:#91dec0}
 #matchQueue .review-complete small:before{content:'✓ '}
 #matchWorkspace .match-bar,#matchWorkspace .likely-header{background:var(--canvas);padding:12px 15px;gap:7px}
 #matchWorkspace .match-bar button,#matchWorkspace .likely-header button{font-size:13px;padding:6px 10px}
 #matchWorkspace .likely-tools{gap:5px}
 #matchWorkspace .likely-tools button,#matchWorkspace .likely-review-nav button{font-size:13px;padding:6px 9px}
 #matchWorkspace .likely-review-nav button[aria-pressed=true]{color:var(--gold);background:var(--tint);border-color:#70502b}
 #matchWorkspace .review-empty{max-width:570px;margin:9vh auto;padding:20px;text-align:center}
 .review-empty h3{font-size:20px;margin:0}
 .review-empty p{color:var(--muted);line-height:1.5}
 .review-empty .likely-tools{justify-content:center}
 #matchWorkspace #matchedDialog{display:flex;flex-direction:column;height:100%;flex:1;background:var(--canvas)}
 #matchedDialog .match-body{min-height:0;flex:1;padding:14px 16px}
 #matchedDialog .match-body .match-tools{gap:6px}
 #matchedDialog .match-tools h3{font-size:20px;letter-spacing:-.02em;flex:1 1 175px;min-width:0;overflow-wrap:anywhere}
 #matchedDialog .match-tools button{font-size:13px;padding:6px 10px}
 #matchedDialog .match-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,215px),1fr));gap:12px}
 #matchedDialog .match-grid img{height:clamp(230px,34vh,460px)}
 @media(min-width:1201px) and (min-height:750px){
  #matchedDialog .match-grid:has(>:last-child:nth-child(-n+3)) img{height:clamp(260px,calc(100dvh - 410px),65dvh)}
 }
 #matchedDialog .match-grid .match-photo{padding:0;overflow:hidden}
 #matchedDialog .match-grid figcaption{font-size:12px;margin:6px 9px;color:var(--muted)}
 #matchedDialog .match-actions{gap:6px;padding:0 8px 8px;align-items:center}
 #matchedDialog .match-actions button{font-size:12px;padding:5px 7px}
 #matchedDialog .match-footer{margin:0;padding:8px 16px;border-top:1px solid var(--line);background:var(--sheet)}
 #matchedDialog .match-footer:empty{display:none}
 #matchedDialog .match-status{font-size:13px;padding:10px 16px;margin:0;border-top:1px solid var(--line)}
 #matchRelated .suggested-head{display:flex;align-items:center;flex-wrap:wrap;gap:5px;margin-top:6px}
 #matchRelated .suggested-head :is(select,button){font-size:12px;padding:6px 8px}
 #matchRelated .matched-picks{display:flex;gap:4px;overflow-x:auto;width:100%}
 #matchRelated .matched-picks:empty{display:none}
 #matchRelated .matched-picks button{padding:1px;flex:none}
 #matchRelated .matched-picks img{width:35px;height:44px;display:block;object-fit:cover}
 #matchRelated .match-photo small{display:block;font-size:11px}
 #matchRelated .match-card-tools label{gap:5px}
 #matchRelated .related-photo-grid:has(>:only-child){grid-template-columns:minmax(0,1fr)}
 #matchRelated .related-photo-grid>.match-photo:only-child img{height:clamp(180px,29vh,340px)}
 #matchRelated .match-photo .likely-source{font-size:12px}
 @media(min-width:1201px){
  #workspace:not(.match-show-related){grid-template-columns:264px minmax(360px,1fr) var(--related-width,350px)}
 }
 @media(min-width:1900px){
  #workspace:not(.match-show-related){grid-template-columns:305px minmax(440px,1fr) var(--related-width,420px)}
  #matchedDialog .match-grid{grid-template-columns:repeat(auto-fit,minmax(284px,1fr))}
  #matchQueue .review-link{font-size:13px}
 }
 @media(max-width:1439px){
  body.wb>header{padding:8px 10px;gap:9px}
  body.wb>header>.row{gap:4px}
  body.wb>header>.row>button{font-size:12px;padding-inline:7px}
  #workspace .tabs button{font-size:13px}
  #workspace>nav{padding-inline:7px}
  #matchQueue .review-link{font-size:12px;padding:5px}
 }
 @media(min-width:801px) and (max-width:1200px){
  #workspace .tabs button{font-size:12px}
  #workspace .tabs #autoSets{white-space:normal}
  #workspace .basket :is(button,select,input){font-size:12px}
 }
 @media(max-width:800px){
  body.wb>header{flex-wrap:wrap;gap:5px;min-height:0}
  body.wb>header>div:first-child{display:none}
  #collectionPicker{max-width:40vw}
  body.wb>header>.row{flex-wrap:wrap}
  #workspace .toolbar{padding:7px}
  #workspace .grid{gap:7px;padding:7px}
  #workspace .basket{padding:7px;gap:4px}
  #workspace h2{font-size:16px}
  #workspace.matching:not(.shoot-nav-open)>nav{display:none}
  #workspace.matching.shoot-nav-open>nav{display:flex}
  #matchWorkspace .match-bar{padding:7px}
  #matchedDialog .match-body{padding:8px}
  #matchedDialog .match-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,155px),1fr));gap:7px}
  #matchedDialog .match-grid img{height:clamp(145px,27vh,320px)}
  #matchedDialog .match-tools h3{font-size:16px}
  #matchedDialog .match-tools button{font-size:12px;padding:5px 6px}
  #matchWorkspace .likely-header{padding:6px}
 }
 @media(max-height:700px){
  #matchQueue .review-rows{flex-shrink:0;max-height:55vh}
  #workspace.matching #matchNavigation,#matchQueue{min-height:auto}
 }
 `;
 document.head.append(style);
 const picker=id('collectionPicker');
 if(!picker)return;
 document.body.classList.add('wb');
 const title=document.querySelector('body>header h1');
 title.textContent='Workbench';document.title='Media Workbench';
 const icon=(path,cls='')=>{
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('class',cls);svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');
  const line=document.createElementNS(svg.namespaceURI,'path');
  for(const [key,value] of Object.entries({d:path,fill:'none',stroke:'currentColor','stroke-width':'1.75','stroke-linecap':'round','stroke-linejoin':'round'}))line.setAttribute(key,value);
  svg.append(line);return svg;
 };
 title.before(icon('M2 7 12 2 22 7 12 12Z M2 12l10 5 10-5 M2 17l10 5 10-5','wb-mark'));
 const tools=id('shootWorkbenchTools');
 if(tools)tools.firstChild.textContent='Tools';
 const find=el('button');find.id='profileSearch';find.title='Find collection';
 find.setAttribute('aria-label',find.title);
 find.append(icon('M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6'));
 picker.after(find);
 const popup=el('div');popup.id='profileChooser';popup.popover='auto';document.body.append(popup);
 const query=el('input'),list=el('div');query.type='search';query.placeholder='Find collection';
 query.setAttribute('aria-label',query.placeholder);popup.append(query,list);
 function options(){
  list.replaceChildren();
  for(const option of picker.options){
   if(!option.label.toLowerCase().includes(query.value.toLowerCase().trim()))continue;
   const item=el('button','',option.label);
   item.disabled=option.disabled;item.setAttribute('aria-current',String(option.selected));
   item.onclick=()=>{
    if(picker.disabled||!option.isConnected)return;
    popup.hidePopover();
    if(option.selected)return;
    picker.value=option.value;picker.dispatchEvent(new Event('change',{bubbles:true}));
   };
   list.append(item);
  }
  if(!list.childElementCount)list.append(el('p','muted','No collections found.'));
 }
 const sync=()=>{find.disabled=picker.disabled;if(picker.disabled&&popup.matches(':popover-open'))popup.hidePopover()};
 new MutationObserver(sync).observe(picker,{childList:true,attributes:true,attributeFilter:['disabled']});sync();
 query.oninput=options;
 query.onkeydown=e=>{
  if(e.key==='Enter')list.querySelector('button:enabled')?.click();
  if(e.key==='ArrowDown'){e.preventDefault();list.querySelector('button:enabled')?.focus()}
 };
 find.popoverTargetElement=popup;
 popup.addEventListener('beforetoggle',e=>{
  if(e.newState!=='open')return;
  const box=picker.getBoundingClientRect();
  popup.style.top=box.bottom+5+'px';popup.style.left=Math.max(5,Math.min(innerWidth-322,box.left))+'px';
  query.value='';options();
 });
 popup.addEventListener('toggle',()=>{if(popup.matches(':popover-open'))query.focus()});
})();
