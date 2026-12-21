// Finish a shoot keeps its checks separate from the organizer's working basket.
const openFinishShoot=(()=>{
 const dialog=el('dialog');dialog.id='finishShoot';
 dialog.setAttribute('aria-labelledby','finishShootHeading');
 const style=el('style');
 style.textContent=`
 #finishShoot{--shoot-bg:#12171e;--shoot-raised:#1a212b;--shoot-border:#344151;--shoot-muted:#b2bfce;--shoot-blue:#a5d7ff;--shoot-selected:#97e4be;width:min(2300px,96vw);max-width:96vw;height:min(960px,94dvh);max-height:94dvh;padding:0;overflow:hidden;background:var(--shoot-bg);color:#f0f5fb;border:1px solid var(--shoot-border);border-radius:16px}
 #finishShoot[open],#finishShootPhoto[open]{display:flex;flex-direction:column}
 #finishShoot [hidden],#finishShootLaunch[hidden]{display:none!important}
 #finishShoot :is(h2,h3,h4,p){margin:0}
 #finishShoot .muted{color:var(--shoot-muted)}
 #finishShoot>header,#finishShoot>footer{position:static;display:block;background:var(--shoot-raised);padding:12px 20px}
 #finishShoot>header{border-bottom:1px solid var(--shoot-border);padding-bottom:0}
 #finishShoot>footer{border-top:1px solid var(--shoot-border)}
 #finishShootHeading{font-size:clamp(20px,2.2vw,26px);line-height:1.17}
 #finishShootBody{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;padding:0 20px 14px}
 #finishShoot :is(button,select,input,summary):focus-visible,#finishShootLaunch button:focus-visible{outline:2px solid #a5deff;outline-offset:2px}
 #finishShoot button:not(.shoot-preview){min-height:34px}
 #finishShoot button.primary{min-height:42px;padding-inline:18px}
 #finishShoot summary{cursor:pointer}
 .shoot-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
 .shoot-top{display:flex;align-items:center;gap:8px;margin-bottom:6px}
 .shoot-top h2{flex:1;min-width:0}
 #finishShoot .shoot-size{background:var(--shoot-raised);width:auto;min-width:91px;padding:5px 9px}
 .shoot-size-label{display:flex;gap:6px;align-items:center;color:var(--shoot-muted);font-size:12px;white-space:nowrap}
 #workspace main>.toolbar{padding:10px 14px 9px;min-height:0}
 #workspace main>.toolbar .row{margin-top:6px;gap:6px}
 #workspace #postEvidence{margin-top:5px}
 #workspace main>.grid{padding:11px 14px 65px}
 #workspace .shoot-picking img[data-shoot-start]{cursor:pointer}
 #workspace .shoot-picking img[data-shoot-start]:is(:focus-visible,:hover){outline:3px solid #a5d7ff;outline-offset:-3px}
 #workspace main>.basket{flex:none;padding:8px 12px;gap:7px}
 #workspace .shoot-organizer-tools,#shootWorkbenchTools{position:relative}
 #workspace .shoot-organizer-tools summary,#shootWorkbenchTools summary{cursor:pointer;padding:5px 7px;white-space:nowrap}
 #workspace .shoot-organizer-tools>div,#shootWorkbenchTools>div{position:absolute;z-index:5;right:0;top:100%;display:flex;flex-wrap:wrap;gap:6px;background:#1e2733;border:1px solid #526274;border-radius:8px;padding:8px;width:min(310px,85vw);box-shadow:0 5px 23px #000a}
 #workspace .shoot-organizer-tools #postEvidence{width:100%}
 #shootWorkbenchTools,#shootBrowsePosts,.shoot-mobile-close{display:none}
 @media(max-width:800px){
  body>header{padding:8px 11px;gap:6px}
  body>header h1{font-size:17px;margin-block:4px}
  body>header>.row{gap:6px;margin:0}
  body>header #totals,body>header #collectionLabel{display:none}
    #shootWorkbenchTools,#shootBrowsePosts,.shoot-mobile-close{display:block}
  #shootWorkbenchTools>div a{display:block}
  #shootBrowsePosts{margin-left:auto}
  .shoot-mobile-close{margin-bottom:8px}
  #workspace:not(.show-related){position:relative;grid-template-columns:minmax(0,1fr);height:calc(100dvh - var(--shoot-organizer-header,116px))}
  #workspace:not(.show-related)>nav{position:absolute;z-index:6;top:0;left:0;bottom:0;width:min(280px,83vw);background:#151d27;border-right:1px solid #526274;box-shadow:5px 0 23px #000a}
  #workspace:not(.show-related):not(.shoot-nav-open)>nav{display:none}
  #workspace main>.toolbar{padding:8px}
  #workspace main>.toolbar h2{font-size:16px}
  #workspace main>.grid{padding:8px;min-height:165px}
  #workspace main>.grid .card img{height:clamp(130px,39vw,184px)}
  #workspace main>.grid .card footer{padding:5px;gap:4px}
  #workspace main>.basket{padding:5px 8px}
  #workspace main>.basket input{min-width:100px}
  #workspace main>.basket select{min-width:110px}
  #finishShootLaunch{flex-wrap:nowrap}
  #finishShootLaunch button{flex:none}
  #finishShootLaunch span{text-overflow:ellipsis;overflow:hidden;white-space:nowrap}
 }
 .shoot-tabs{display:flex;gap:22px}
 #finishShoot .shoot-tabs button{background:none;border:0;border-bottom:3px solid transparent;border-radius:0;color:var(--shoot-muted);padding:8px 1px;min-height:42px;font-size:14px;font-weight:650}
 #finishShoot .shoot-tabs button[aria-selected="true"]{color:var(--shoot-blue);border-color:var(--shoot-blue)}
 .shoot-section{min-width:0;padding-top:12px}
 .shoot-section>.muted{padding-block:6px}
 .shoot-source{display:flex;align-items:baseline;gap:6px 12px;flex-wrap:wrap;padding-bottom:7px}
 .shoot-source strong,.shoot-source select{max-width:100%;overflow-wrap:anywhere}
 .shoot-recognized{color:var(--shoot-blue)}
 .shoot-anchor-tools{position:sticky;top:0;background:var(--shoot-bg);z-index:2;padding:8px 0;border-bottom:1px solid var(--shoot-border)}
 .shoot-range-tools{margin:1px 0 7px}
 #finishShoot [data-endpoint="range"]{background:#264963;border-color:#5382a3;color:#eff7ff;font-weight:650}
 #finishShoot [data-endpoint="suggested"]{background:#1f303c;border-color:#4c6274;color:#d6e9fa}
 .shoot-page{font-size:12px}
 @media(min-width:925px){.shoot-page{justify-content:flex-end}}
 .shoot-count{color:var(--shoot-muted);font-variant-numeric:tabular-nums;white-space:nowrap}
 .shoot-page-jump{display:flex;gap:5px}
 #finishShoot .shoot-page-jump input{width:80px;padding:4px 6px;min-width:0}
 .shoot-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,var(--shoot-tile,210px)),1fr));gap:10px;margin:10px 0 14px}
 .shoot-grid figure{margin:0;background:#171e27;border:1px solid var(--shoot-border);border-radius:10px;min-width:0}
 .shoot-grid figure.shoot-focus{border-color:var(--shoot-blue)}
 .shoot-grid figure[data-selected="true"]{box-shadow:0 0 0 1px var(--shoot-selected);border-color:var(--shoot-selected);background:#19312a}
 .shoot-grid figure.shoot-context{border-style:dashed}
 .shoot-picture{position:relative;border-radius:9px 9px 0 0;background:#0a0f16}
 #finishShoot .shoot-preview{display:block;width:100%;padding:0;color:inherit;border:0;border-radius:inherit;background:none;position:relative;overflow:hidden}
 #finishShoot .shoot-preview:disabled{opacity:1;filter:none;cursor:default}
 .shoot-preview img{display:block;width:100%;height:clamp(134px,var(--shoot-height,24dvh),450px);object-fit:contain}
 .shoot-tick{position:absolute;top:7px;left:7px;width:26px;height:26px;display:grid;place-items:center;border:1px solid #b4c1ce;border-radius:6px;background:#111820eb;color:#fff;font-weight:800}
 [data-selected="true"] .shoot-tick{background:var(--shoot-selected);color:#102920;border-color:var(--shoot-selected)}
 #finishShoot .shoot-inspect{position:absolute;right:6px;bottom:6px;background:#121a24ec;border-color:#66778a;color:#f1f7ff;min-height:32px;padding:4px 8px}
 .shoot-grid figcaption{padding:7px 9px;display:grid;gap:3px}
 .shoot-tile-title{display:flex;gap:6px;align-items:center;flex-wrap:wrap;font-size:12px}
 .shoot-grid .shoot-file{font-size:12px;text-overflow:ellipsis;white-space:nowrap;overflow:hidden}
 .shoot-chip{color:var(--shoot-blue);font-size:11px;font-weight:650}
 .shoot-evidence{margin:0 9px 7px;font-size:12px;overflow-wrap:anywhere}
 .shoot-ref{display:inline-flex;align-items:center;gap:6px;margin:2px 6px 2px 0;max-width:100%;white-space:normal;text-align:left}
 .shoot-ref img{width:55px;height:58px;object-fit:contain}
 .shoot-inbox{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,230px),1fr));gap:8px}
 .shoot-inbox button{text-align:left;white-space:normal;display:grid;gap:5px}
 .shoot-entry{width:100%;margin:8px 0;text-align:left}
 #finishShootLaunch{display:flex;gap:7px 12px;align-items:center;flex-wrap:wrap;padding:3px 0;color:#c5d8eb}
 #finishShootLaunch span{font-size:12px;min-width:0;overflow-wrap:anywhere}
 #finishShootLaunch button,.shoot-gallery-entry,#finishShootViewerEntry{border-color:#547794;color:#b6dfff;background:#1e2e3e}
 #finishShoot .shoot-destination{display:flex;gap:8px;align-items:center;min-width:0;flex:1}
 #finishShoot .shoot-destination label{font-size:12px;font-weight:650;white-space:nowrap}
 #finishShoot .shoot-destination select{max-width:min(100%,280px);min-width:110px}
 #finishShoot .shoot-destination input{width:min(225px,100%);min-width:92px}
 .shoot-command{display:flex;align-items:center;gap:10px}
 .shoot-command .shoot-line{margin-left:auto}
 .shoot-actions{position:relative}
 .shoot-actions summary{padding:7px 8px;font-size:12px;white-space:nowrap}
 .shoot-actions>div{position:absolute;z-index:3;right:0;bottom:100%;display:grid;gap:6px;background:#212c38;border:1px solid #546579;border-radius:9px;padding:8px;width:max-content;max-width:80vw;box-shadow:0 4px 20px #0008}
 .shoot-actions button{text-align:left}
 .shoot-feedback{margin-top:7px;color:var(--shoot-muted);font-size:12px}
 .shoot-feedback:has(.shoot-status:empty):not(:has(button:not([hidden]))){display:none}
 #finishShootPhoto{width:min(1160px,97vw);height:92dvh;padding:12px}
 #finishShootPhoto img{flex:1;min-height:0;max-width:100%;width:100%;object-fit:contain;margin-top:8px}
 @media(max-width:980px){
  #finishShoot .shoot-destination{flex-wrap:wrap}
 }
 @media(max-width:680px){
  #finishShoot{width:100vw;height:100dvh;max-width:100vw;max-height:100dvh;border:0;border-radius:0;margin:0}
  #finishShoot>header,#finishShoot>footer{padding:10px 12px}
  #finishShoot>header{padding-bottom:0}
  #finishShootBody{padding:0 12px 10px}
  .shoot-tabs{justify-content:space-between;gap:5px}
  .shoot-grid{grid-template-columns:repeat(var(--shoot-phone-cols,2),minmax(0,1fr));gap:8px}
  .shoot-preview img{height:var(--shoot-phone-height,clamp(128px,40vw,182px))}
  .shoot-top{gap:6px}
  .shoot-size-label span{font-size:11px}
  #finishShoot .shoot-size{min-width:76px;padding-inline:4px;font-size:12px}
  .shoot-top button{padding:4px 7px}
  .shoot-command{align-items:stretch;flex-direction:column;gap:7px}
  #finishShoot .shoot-destination{display:grid;grid-template-columns:auto minmax(0,1fr)}
  #finishShoot .shoot-destination :is(select,input){min-width:0;width:100%;max-width:100%}
  #finishShoot .shoot-destination input{grid-column:2}
  .shoot-command .shoot-line{margin-left:0;gap:7px}
  .shoot-command .primary{margin-left:auto}
  .shoot-page button{padding-inline:7px}
 }
 @media(max-width:800px) and (max-height:620px){
  #workspace:not(.show-related){height:auto;min-height:calc(100dvh - var(--shoot-organizer-header,116px))}
  #workspace:not(.show-related)>main{overflow:visible}
  #workspace main>.grid{flex:none;height:clamp(190px,52dvh,320px)}
  #finishShoot>header,#finishShoot>footer{min-height:0;padding-block-start:6px}
  #finishShoot>footer{padding-block-end:6px}
  #finishShoot .shoot-anchor-tools{padding-block:4px}
  #shoot-panel-original>.shoot-anchor-tools{position:static}
  #finishShoot .shoot-source{padding-bottom:4px}
  #finishShoot .shoot-range-tools{margin-bottom:4px}
  #finishShoot button:not(.shoot-preview){min-height:31px}
  #finishShoot .shoot-tabs button{min-height:36px}
 }
 `;
 document.head.append(style);
 const heading=el('h2','Finish this shoot');heading.id='finishShootHeading';
 const header=el('header'),top=el('div',undefined,'shoot-top'),destination=el('div',undefined,'shoot-destination');
 const tabs=el('div',undefined,'shoot-tabs');tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Shoot review views');
 const body=el('div'),nearby=el('section',undefined,'shoot-section'),across=el('section',undefined,'shoot-section');
 const selectedPanel=el('section',undefined,'shoot-section');
 const views={original:[nearby,'Original post'],matches:[across,'Other posts'],selected:[selectedPanel,'Selected (0)']};
 for(const [key,view] of Object.entries(views)){
  const [panel,title]=view,tab=button(title,()=>showView(key));
  tab.id='shoot-tab-'+key;tab.setAttribute('role','tab');panel.id='shoot-panel-'+key;
  tab.setAttribute('aria-controls',panel.id);panel.setAttribute('role','tabpanel');
  panel.setAttribute('aria-labelledby',tab.id);tabs.append(tab);body.append(panel);view.push(tab);
 }
 tabs.onkeydown=event=>{
  const keys=Object.keys(views),current=keys.indexOf(work.activeView);
  const next={ArrowLeft:(current+2)%3,ArrowRight:(current+1)%3,Home:0,End:2}[event.key];
  if(next===undefined)return;
  event.preventDefault();showView(keys[next]);views[keys[next]][2].focus();
 };
 body.id='finishShootBody';
 const footer=el('footer'),command=el('div',undefined,'shoot-command'),choices=el('div',undefined,'shoot-line');
 const feedback=el('div',undefined,'shoot-line shoot-feedback'),status=el('p','','shoot-status'),count=el('strong','','shoot-count');
 status.setAttribute('role','status');
 const close=button('Close',()=>{if(!work?.pending&&!work?.writing)dialog.close()},'small quiet');
 const inbox=button('Shoot inbox',()=>chooseDestination('',true),'small quiet');
 const target=el('select');target.id='shootDestination';target.setAttribute('aria-label','Destination Set');
 const destinationLabel=el('label','Destination Set');destinationLabel.htmlFor=target.id;
 const name=el('input');name.type='text';name.maxLength=250;name.placeholder='Name the new Set';
 name.setAttribute('aria-label','New shoot Set name');
 const searchMode=el('select');searchMode.setAttribute('aria-label','Suggestion decisions');
 searchMode.add(new Option('Suggested photos','review'));searchMode.add(new Option('Held suggestions','held'));
 searchMode.add(new Option('Different shoot','different'));
 const add=button('Create Set',()=>decide('add'),'primary'),addHeld=button('Add and hold Set',()=>decide('add',true));
 const hold=button('Hold suggestions',()=>decide('hold')),different=button('Different shoot',()=>decide('different'));
 const reconsider=button('Reconsider',()=>decide('reconsider'),'primary');
 const retry=button('Retry',()=>work?.resume?.()),undo=button('Undo last shoot action',undoLast);
 const actions=el('details',undefined,'shoot-actions'),actionList=el('div');
 actions.append(el('summary','More actions'),actionList);actionList.append(addHeld,hold,different,inbox);
 actionList.addEventListener('click',event=>{if(event.target.matches('button'))actions.open=false});
 const size=el('select',undefined,'shoot-size');size.setAttribute('aria-label','Photo size');
 const sizeLabel=el('label',undefined,'shoot-size-label');sizeLabel.append(el('span','Photos'),size);
 for(const [title,value] of [['Compact','compact'],['Medium','medium'],['Large','large']])size.add(new Option(title,value));
 size.value='medium';
 size.onchange=()=>{
  const sizes={compact:['162px','18dvh','3','112px'],medium:['210px','24dvh','2','39vw'],large:['305px','39dvh','1','min(56dvh,420px)']};
  const properties=['--shoot-tile','--shoot-height','--shoot-phone-cols','--shoot-phone-height'];
  properties.forEach((property,index)=>dialog.style.setProperty(property,sizes[size.value][index]));
  if(work.activeView==='original'&&work.page?.anchor)drawAnchor(work.page,true);
  updateChoices();
 };
 top.append(heading,sizeLabel,close);destination.append(destinationLabel,target,name);
 header.append(top,tabs);choices.append(count,actions,add,reconsider);command.append(destination,choices);
 feedback.append(status,retry,undo);footer.append(command,feedback);
 dialog.append(header,body,footer);document.body.append(dialog);
 target.onchange=()=>chooseDestination(target.value,false);
 name.oninput=()=>{work.name=name.value;updateChoices()};
 searchMode.onchange=()=>{
  work.views.set(work.mode,work.manual);work.mode=searchMode.value;
  work.manual=work.views.get(work.mode)||new Map();
  work.scrolls.delete('selected');work.selectedOffset=0;body.scrollTop=0;
  work.rangeMode='';work.stripOffset=0;read({anchorChanged:true});
 };
 dialog.addEventListener('keydown',event=>event.stopPropagation());
 dialog.addEventListener('cancel',event=>{
  if(work?.pending||work?.writing)event.preventDefault();
  if(work?.rangeMode){event.preventDefault();work.rangeMode='';updateChoices()}
 });
 dialog.addEventListener('close',()=>{
  const finished=work;clearTimeout(finished?.timer);work=null;
  if(finished?.dirty)refreshUnderlay(finished).catch(error=>toast(error.message));
 });
 window.addEventListener('beforeunload',event=>{
  if(dialog.open&&(work?.pending||work?.writing)){event.preventDefault();event.returnValue=''}
 });

 const zoom=el('dialog');zoom.id='finishShootPhoto';zoom.setAttribute('aria-label','Inspect shoot photo');
 const zoomBar=el('div',undefined,'shoot-line'), zoomLabel=el('strong'),large=el('img');
 let zoomRows=[],zoomAt=0;
 function stepZoom(delta){
  zoomAt+=delta;
  const row=zoomRows[zoomAt];
  zoomLabel.textContent=label(row);
  large.alt=row.display_name||row.name;large.src=photoURL(row,2400);
  zoomPrev.disabled=zoomAt===0;zoomNext.disabled=zoomAt===zoomRows.length-1;
  updateZoomActions();
 }
 const zoomPrev=button('← Previous photo',()=>stepZoom(-1)),zoomNext=button('Next photo →',()=>stepZoom(1));
 zoomBar.append(zoomPrev,zoomNext,zoomLabel,button('Close photo',()=>zoom.close()));
 zoom.append(zoomBar,large);document.body.append(zoom);
 const updateZoomActions=photoActions(zoom,()=>zoomRows[zoomAt],async(row,action)=>{
  const owner=work;
  if(!owner)return;
  owner.dirty=true;owner.context=context();owner.session='';
  if(action!=='pin'){
   owner.manual.delete(row.id);
   for(const view of owner.views.values())view.delete(row.id);
   for(const range of owner.ranges.values())range.excluded.add(row.id);
   if(action==='discard'&&owner.focusId===row.id)owner.focusId='';
   owner.undoRevision=data.state.revision;
  }
  await read({anchorChanged:true});
 });
 zoom.addEventListener('keydown',event=>{
  event.stopPropagation();
  if(event.key==='ArrowLeft'&&!zoomPrev.disabled){event.preventDefault();stepZoom(-1)}
  if(event.key==='ArrowRight'&&!zoomNext.disabled){event.preventDefault();stepZoom(1)}
 });
 function inspect(row,rows){
  zoomRows=rows;zoomAt=rows.indexOf(row);stepZoom(0);zoom.showModal();
 }
 function photoURL(row,size){return imageURL(row.id,size,{job:work.context.job,scope:work.context.scope})}
 function label(row){return (row.position?'#'+row.position+' · ':'')+(row.display_name||row.name)}
 function knownSource(photo,post){
  return post&&(photo?.sources?.includes(post)||photo?.origins?.some(origin=>origin.key===post))?post:'';
 }
 function pickFocus(){
  const picked=[...selection];
  if(currentKind==='post'){
   const visible=new Set(view?.images.map(photo=>photo.id));
   return picked.findLast(id=>visible.has(id))||picked.at(-1);
  }
  return picked.at(-1);
 }
 const launch=el('div');launch.id='finishShootLaunch';launch.hidden=true;
 const launchHint=el('span');launchHint.setAttribute('role','status');
 const gallery=$('grid');
 let pickingPost='';
 function launchFocus(){
  if(currentKind==='set')return '';
  const picks=[suggestionReference,pickFocus()].filter(Boolean);
  if(currentKind!=='post')return picks[0]||'';
  return picks.find(id=>view?.images.some(photo=>photo.id===id)||
   knownSource(images.get(id)||(referenceImage?.id===id?referenceImage:null),currentId))||'';
 }
 function openFromGallery(id){
  openReview({focusId:id,target:currentKind==='set'?currentId:$('target').value,
   sourcePost:knownSource(images.get(id)||(referenceImage?.id===id?referenceImage:null),currentKind==='post'?currentId:'')});
 }
 const shootEntry=button('Finish this shoot',()=>{
  if(pickingPost){pickingPost='';updateLaunch();return}
  const id=launchFocus();
  if(currentKind==='post'&&!id){
   pickingPost=currentId;updateLaunch();gallery.querySelector('[data-shoot-start]')?.focus();return;
  }
  openFromGallery(id);
 });
 function chooseStartingPhoto(event){
  if(!pickingPost||!event.target.matches('[data-shoot-start]'))return;
  if(event.type==='keydown'&&!['Enter',' '].includes(event.key))return;
  event.preventDefault();event.stopPropagation();
  const id=event.target.closest('.card').dataset.id;
  pickingPost='';updateLaunch();shootEntry.focus({preventScroll:true});openFromGallery(id);
 }
 gallery.addEventListener('click',chooseStartingPhoto,true);
 gallery.addEventListener('keydown',event=>{
  if(pickingPost&&event.key==='Escape'){
   event.preventDefault();pickingPost='';updateLaunch();shootEntry.focus();return;
  }
  chooseStartingPhoto(event);
 },true);
 shootEntry.id='finishShootEntry';launch.append(shootEntry,launchHint);
 const titleRow=$('title').parentElement;
 titleRow.after(launch);
 const workspace=$('workspace'),organizerHeader=document.querySelector('body>header');
 const nav=workspace.querySelector('nav');
 nav.id='shootOrganizerNav';
 const browse=button('Browse posts & Sets',()=>toggleBrowse(!workspace.classList.contains('shoot-nav-open')),'small quiet');
 browse.id='shootBrowsePosts';browse.setAttribute('aria-controls',nav.id);
 function toggleBrowse(open){
  workspace.classList.toggle('shoot-nav-open',open);browse.setAttribute('aria-expanded',String(open));
  if(open)$('search').focus();
 }
 const dismissBrowse=button('Close navigation',()=>{toggleBrowse(false);browse.focus()},'small quiet');
 dismissBrowse.classList.add('shoot-mobile-close');nav.prepend(dismissBrowse);
 browse.setAttribute('aria-expanded','false');titleRow.append(browse);
 nav.addEventListener('click',event=>{if(event.target.closest('#postList button'))toggleBrowse(false)});
 nav.addEventListener('keydown',event=>{if(event.key==='Escape'&&workspace.classList.contains('shoot-nav-open')){toggleBrowse(false);browse.focus()}});
 new ResizeObserver(()=>workspace.style.setProperty('--shoot-organizer-header',organizerHeader.getBoundingClientRect().height+'px')).observe(organizerHeader);

 const postTools=el('details',undefined,'shoot-organizer-tools'),postToolsList=el('div');
 postTools.append(el('summary','Post tools'),postToolsList);
 const selectAll=$('selectAll'),columns=$('columns').parentElement;
 const postControls=[selectAll,columns,$('highlightUnassigned'),$('remove'),$('unsortRemaining'),
  $('restoreUnsorted'),$('defer'),$('reviewed'),$('postEvidence')];
 const postMarkers=new Map(),compact=matchMedia('(max-width:1439px)'),touch=matchMedia('(max-width:800px)');
 $('nextPage').after(postTools);
 function arrangePostTools(){
  for(const node of postControls){
   const tuck=node===selectAll?touch.matches:compact.matches;
   const marker=postMarkers.get(node);
   if(tuck&&!marker){
    const place=document.createComment('Post tool');
    node.before(place);postMarkers.set(node,place);postToolsList.append(node);
   }else if(!tuck&&marker){
    marker.replaceWith(node);postMarkers.delete(node);
   }
  }
  postTools.hidden=!postMarkers.size;
  if(postTools.hidden)postTools.open=false;
 }
 compact.addEventListener('change',arrangePostTools);touch.addEventListener('change',arrangePostTools);
 for(const control of postControls){
  if(control.matches('button'))control.addEventListener('click',()=>{postTools.open=false});
 }
 arrangePostTools();
 const workbenchTools=el('details'),workbenchToolsList=el('div');
 workbenchTools.id='shootWorkbenchTools';workbenchTools.append(el('summary','Workbench tools'),workbenchToolsList);
 organizerHeader.querySelector('.row').append(workbenchTools);
 const phone=matchMedia('(max-width:800px)'),originalParents=new Map();
 const narrowHeader=matchMedia('(max-width:1320px)');
 function arrangeWorkbenchTools(){
  const row=workbenchTools.parentElement;
  for(const [node,marker] of originalParents)marker.replaceWith(node);
  originalParents.clear();workbenchTools.open=false;
  if(!phone.matches)toggleBrowse(false);
  const keep=new Set(['collectionPicker','collectionLabel','profileSearch','totals','browseVideos','applyDrafts']);
  if(!phone.matches)for(const id of ['openDownloads','undo','manualFind','referenceDates','programUpdate'])keep.add(id);
  if(!narrowHeader.matches)for(const id of ['collectionFolders','assignCollection'])keep.add(id);
  for(const node of [...row.children]){
   if(node===workbenchTools||keep.has(node.id))continue;
   const marker=document.createComment('Workbench tool');
   node.before(marker);originalParents.set(node,marker);workbenchToolsList.append(node);
  }
 }
 phone.addEventListener('change',arrangeWorkbenchTools);
 narrowHeader.addEventListener('change',arrangeWorkbenchTools);
 window.addEventListener('DOMContentLoaded',arrangeWorkbenchTools,{once:true});
 workbenchToolsList.addEventListener('click',event=>{if(event.target.closest('button,a'))workbenchTools.open=false});
 document.addEventListener('pointerdown',event=>{
  if(workbenchTools.open&&!workbenchTools.contains(event.target))workbenchTools.open=false;
 });
 workbenchTools.addEventListener('keydown',event=>{
  if(event.key==='Escape'){workbenchTools.open=false;workbenchTools.firstChild.focus()}
 });

 const viewerEntry=button('Finish this shoot',()=>{
  const id=viewerIds[viewerAt],targetId=currentKind==='set'?currentId:$('target').value;
  const linked=$('viewer').finishShootLink;
  openReview({focusId:id,target:linked?.target??targetId,name:linked?.name,
   sourcePost:linked?(linked.sources.get(id)||''):knownSource(images.get(id),currentKind==='post'?currentId:'')});
 },'small');
 viewerEntry.id='finishShootViewerEntry';$('viewerSelect').after(viewerEntry);
 $('viewer').addEventListener('close',()=>{delete $('viewer').finishShootLink});
 const navEntry=button('Shoot inbox',()=>openReview({inbox:true}),'small shoot-entry');
 navEntry.id='shootInbox';$('search').after(navEntry);

 function updateLaunch(){
  const id=launchFocus(),photo=id?(images.get(id)||(referenceImage?.id===id?referenceImage:null)):null;
  if(currentKind!=='post'||pickingPost!==currentId)pickingPost='';
  const available=!!view?.images?.some(photo=>!photo.discarded&&!photo.quarantined&&photo.media_type!=='video');
  launch.hidden=(!id&&currentKind!=='set'&&!(currentKind==='post'&&available))||!view;
  const hint=pickingPost?'Choose a starting photo in this post.':photo?'From '+(photo.display_name||photo.name):
   id?'From your selected photo':currentKind==='set'?'Find more photos for '+(view?.label||'this Set'):'Start from a photo in this post';
  if(launchHint.textContent!==hint)launchHint.textContent=hint;
  shootEntry.textContent=pickingPost?'Cancel choosing':'Finish this shoot';
  shootEntry.disabled=navEntry.disabled=!data?.job||draftEditsLocked();
  gallery.classList.toggle('shoot-picking',!!pickingPost);
  if(pickingPost){
   for(const card of gallery.querySelectorAll('.card')){
    const item=images.get(card.dataset.id);
    if(!item||item.discarded||item.quarantined||item.media_type==='video')continue;
    const preview=card.querySelector('img');preview.dataset.shootStart='1';preview.tabIndex=0;
    preview.setAttribute('role','button');preview.setAttribute('aria-label','Start from '+(item.display_name||item.name));
   }
  }else for(const preview of gallery.querySelectorAll('[data-shoot-start]')){
   delete preview.dataset.shootStart;
   for(const attribute of ['role','aria-label','tabindex'])preview.removeAttribute(attribute);
  }
 }
 const previousControls=controls;
 controls=function(){
  previousControls();scheduleInbox();
  if(zoom.open)updateZoomActions();
 };
 const previousReference=renderReference;
 renderReference=function(){previousReference();updateLaunch()};
 const previousDraw=updateViewerSelection;
 updateViewerSelection=function(){
  previousDraw();
  const photo=images.get(viewerIds[viewerAt]);
  viewerEntry.disabled=!photo||photo.discarded||photo.quarantined||photo.media_type==='video'||draftEditsLocked();
 };
 const previousCard=card;
 card=function(photo,suggestion=false){
  const tile=previousCard(photo,suggestion);
  if(suggestion===true&&!photo.discarded&&!photo.quarantined&&photo.media_type!=='video'){
   const open=button('Finish this shoot',()=>openReview({focusId:photo.id,target:$('target').value}),'small quiet shoot-gallery-entry');
   open.setAttribute('aria-label','Finish this shoot from '+(photo.display_name||photo.name));
   tile.querySelector('footer').append(open);
  }
  return tile;
 };

 let work=null, backgroundKey='',backgroundPage=null,backgroundTimer;
 function context(){return {job:data.job,scope:data.scope,revision:data.state.revision}}
 function sameCollection(ctx){return data?.job===ctx.job&&data.scope===ctx.scope}
 function scheduleInbox(){
  if(!data?.job||!sessionReady||!data.sets.length||data.inventory_running)return;
  const ctx=context(),key=JSON.stringify(ctx);
  if(key===backgroundKey)return;
  backgroundKey=key;backgroundPage=null;clearTimeout(backgroundTimer);
  navEntry.textContent='Shoot inbox';
  const prepare=async(session='')=>{
   try{
    const result=await api('finish-shoot',{...ctx,target:'',ids:[],queue_only:true,session});
    if(key!==backgroundKey)return;
    backgroundPage=result;
    const ready=result.queue?.filter(group=>group.candidate_count>0).length||0;
    navEntry.textContent=ready?'Shoot inbox · '+ready:'Shoot inbox';
    if(result.status==='preparing')backgroundTimer=setTimeout(()=>prepare(result.session),1800);
   }catch{/* The inbox has its own retry when opened. */}
  };
  backgroundTimer=setTimeout(prepare,500);
 }
 function openReview(options={}){
  if(!data?.job||draftEditsLocked()||dialog.open)return;
  const {focusId='',sourcePost='',inbox:showInbox=false}=options;
  const proposedName=options.name??$('setName').value;
  const memberships=focusId?data.sets.filter(group=>!group.in_purgatory&&group.members?.includes(focusId))
   .map(group=>group.id):[];
  let targetId=options.target||'';
  const inferMembership=!showInbox&&!targetId&&!proposedName.trim();
  if(inferMembership&&memberships.length===1)targetId=memberships[0];
  work={
   context:context(),home:captureSession(),focusId,sourcePost,returnFocus:document.activeElement,
   targetId,showInbox,name:proposedName,memberships,targetRequired:inferMembership&&memberships.length>1,
   session:'',mode:'review',stripOffset:0,views:new Map(),manual:new Map(),ranges:new Map(),endpoint:new Map(),
   rangeMode:'',anchorOffset:null,dirty:false,serial:0,includeFocus:!!focusId
  };
  body.scrollTop=0;nearby.replaceChildren(el('p','Loading original post…','muted'));across.replaceChildren(el('p','Finding matches…','muted'));
  selectedPanel.replaceChildren();actions.open=false;
  work.activeView=showInbox||focusId?'original':'matches';work.scrolls=new Map();work.selectedOffset=0;work.selectionSerial=0;
  drawDestination();showView(work.activeView);setStatus('Opening shoot review…');dialog.showModal();close.focus();
  read({anchorChanged:true,locate:true});
 }
 async function chooseDestination(value,showInbox){
  const owner=work;
  if(!owner||owner.pending||owner.writing||owner.resolving||owner.switching)return;
  if(value===owner.targetId&&showInbox===owner.showInbox&&!owner.targetRequired)return;
  const previousChecks=owner.mode==='review'?owner.manual:owner.views.get('review')||new Map();
  const recheck=new Set(previousChecks.keys()),checked=new Set(recheck);
  for(const id of owner.page?.starting_ids||[]){recheck.add(id);checked.add(id)}
  for(const range of owner.ranges.values())for(const id of range.ids){
   recheck.add(id);
   if(!range.excluded.has(id))checked.add(id);
  }
  const decisions=new Set();
  if(owner.mode!=='review')for(const id of owner.manual.keys())decisions.add(id);
  for(const mode of ['held','different'])for(const id of owner.views.get(mode)?.keys()||[])decisions.add(id);
  if(showInbox&&(checked.size||decisions.size||owner.endpoint.size)&&
   !confirm('Open the inbox and clear the checks in this shoot review?'))return;

  clearTimeout(owner.timer);owner.serial++;
  owner.switching=true;updateChoices();
  setStatus(recheck.size?'Checking your selection for the new destination…':'Opening shoot destination…');
  const requested={...query(owner),session:'',target:value,offset:0,view:'review'};
  const focus=showInbox?'':owner.focusId||
   ((recheck.size||owner.endpoint.size)?owner.page?.anchor?.focus_id:'')||'';
  if(focus){
   requested.focus_id=focus;requested.ids=[focus];
  }else{
   delete requested.focus_id;delete requested.source_post;delete requested.anchor_offset;
   requested.ids=[];
  }
  if(showInbox)requested.queue_only=true;else delete requested.queue_only;
  if(!showInbox&&recheck.size)Object.assign(requested,{previous_session:owner.session,recheck_ids:[...recheck]});
  try{
   const next=await api('finish-shoot',requested);
   if(work!==owner)return;
   if(!showInbox&&recheck.size&&!Array.isArray(next.rechecked_ids))throw Error('Workbench did not confirm the checked photos. Retry the destination change.');
   const eligible=new Set(next.rechecked_ids);
   const removed=[...checked].filter(id=>!eligible.has(id)).length;
   owner.advisory=showInbox?'':[
    removed?removed+' checked '+(removed===1?'photo is':'photos are')+' unavailable for this Set.':'',
    decisions.size?'Review held and different-shoot photos under their original destination.':''
   ].filter(Boolean).join(' ');
   owner.targetId=value;owner.showInbox=showInbox;owner.session='';owner.page=null;owner.rangeMode='';
   owner.focusId=focus;
   if(!focus){owner.sourcePost='';owner.anchorOffset=null}
   owner.targetRequired=false;
   owner.mode='review';owner.stripOffset=0;owner.views.clear();owner.rangeFailure=false;
   owner.manual=new Map([...previousChecks].filter(([id])=>eligible.has(id)));
   owner.includeFocus=!showInbox&&(owner.includeFocus||checked.has(focus))&&!owner.manual.has(focus);
   for(const range of owner.ranges.values())range.ids=range.ids.filter(id=>eligible.has(id));
   if(showInbox){
    owner.ranges.clear();owner.endpoint.clear();owner.anchorOffset=null;
    owner.scrolls.clear();owner.selectedOffset=0;
   }
   const scroll=body.scrollTop,view=showInbox?'original':focus?owner.activeView:'matches';
   owner.switching=false;
   drawDestination();showView(view,{remember:!showInbox});updateChoices();
   await read({anchorChanged:true,locate:!recheck.size,prefetched:next});
   if(work===owner&&recheck.size)body.scrollTop=scroll;
  }catch(error){
   if(work!==owner)return;
   owner.switching=false;target.value=owner.targetRequired?'__choose__':owner.targetId;
   setStatus(error.message,()=>chooseDestination(value,showInbox));
   updateChoices();
  }
 }
 function drawDestination(){
  inbox.hidden=sizeLabel.hidden=work.showInbox;destination.hidden=work.showInbox;
  const memberships=new Set(work.memberships);
  const prompt=new Option('Choose a destination Set…','__choose__');prompt.disabled=true;
  const groups=data.sets.filter(group=>!group.in_purgatory).sort((left,right)=>
   Number(memberships.has(right.id))-Number(memberships.has(left.id))||left.name.localeCompare(right.name));
  target.replaceChildren(...(work.targetRequired?[prompt]:[]),new Option('New draft Set',''),...groups.map(group=>
   new Option(group.name+(group.under_review?' · under review':'')+(group.library_id?' · Library':'')+
    (work.targetRequired&&memberships.has(group.id)?' · contains this photo':''),group.id)));
  target.value=work.targetRequired?'__choose__':work.targetId;name.value=work.name;
  name.hidden=!!work.targetId||work.targetRequired;
  heading.textContent=work.showInbox?'Shoot inbox':'Finish this shoot';
 }
 function query(state=work){
  return {...state.context,session:state.session,target:state.targetId,ids:state.focusId?[state.focusId]:[],
   ...(state.focusId?{focus_id:state.focusId}:{}),
   ...(state.sourcePost?{source_post:state.sourcePost}:{}),
   ...(state.anchorOffset==null?{}:{anchor_offset:state.anchorOffset}),
   offset:state.stripOffset,view:state.mode,...(state.showInbox?{queue_only:true}:{})};
 }
 function setStatus(message,resume=null){
  status.textContent=message;work.resume=resume;retry.hidden=!resume;
 }
 async function read({anchorChanged=false,locate=false,poll=false,prefetched=null,control=''}={}){
  const owner=work;
  if(!owner||owner.pending||owner.writing||owner.resolving||owner.switching)return;
  clearTimeout(owner.timer);
  const serial=++owner.serial,wanted=query(owner);
  const current=()=>work===owner&&dialog.open&&owner.serial===serial;
  if(!poll){
   owner.loading=true;updateChoices();
   setStatus(owner.showInbox?'Checking shoot inbox…':'Loading shoot review…');
  }
  try{
   if(!sameCollection(owner.context))throw Error('The collection changed. Reopen the shoot from its collection.');
   let page=prefetched||(owner.showInbox&&backgroundPage&&backgroundKey===JSON.stringify(owner.context)&&!poll
    ?backgroundPage:await api('finish-shoot',wanted));
   if(!current())return;
   if(owner.focusId&&!owner.sourcePost&&page.anchor_posts?.length>1)page={...page,anchor:null};
   const previous=owner.page;
   owner.loading=false;owner.session=page.session||owner.session;owner.page=page;
   if(owner.showInbox)drawInbox(page);
   else{
    if(page.anchor?.post?.id)owner.sourcePost=page.anchor.post.id;
    if(owner.includeFocus&&owner.targetId&&owner.mode==='review'&&page.anchor){
     const focus=page.anchor.rows.find(row=>row.id===owner.focusId);
     if(focus?.eligible)owner.manual.set(focus.id,{post:page.anchor.post,position:focus.position,display_name:focus.display_name});
     owner.includeFocus=false;
    }
    if(anchorChanged||!previous||(!previous.anchor&&page.anchor))drawAnchor(page,locate,control);
    if(!poll||previous?.status!==page.status)drawSuggestions(page,control);
    if(!poll)refreshSelection();
   }
   if(page.status==='preparing'){
    setStatus(owner.showInbox?'Preparing shoots from saved analysis…':'Finding matches in other posts…');
    owner.timer=setTimeout(()=>{if(current())read({poll:true})},900);
   }else setStatus(owner.advisory||owner.receipt||'');
   updateChoices();
  }catch(error){
   if(!current())return;
   owner.loading=false;
   const refreshNeeded=error.code==='review_changed'||error.code==='shoot_session_expired';
   setStatus(error.message,refreshNeeded?reloadReview:()=>read({anchorChanged,locate,control}));
   updateChoices();
  }
 }
 function drawInbox(page){
  nearby.replaceChildren();across.replaceChildren();
  const rows=(page.queue||[]).slice().sort((a,b)=>(b.candidate_count||0)-(a.candidate_count||0));
  if(!rows.length){
   nearby.append(el('p',page.status==='preparing'?'Finding candidate photos for saved Sets…':'No prepared shoots for this collection. Open a saved Set or select a photo to start.'));
   return;
  }
  const grid=el('div',undefined,'shoot-inbox');
  for(const group of rows){
   const entry=button('',()=>chooseDestination(group.id,false));
   const amount=group.candidate_count==null?group.count+' photos already in Set':
    group.candidate_count+' '+(group.candidate_count===1?'candidate':'candidates')+' · '+group.count+' in Set';
   entry.append(el('strong',group.name),el('small',amount+
    (group.under_review?' · Set under review':'')+(group.library?' · Library Set':''),'muted'));
   grid.append(entry);
  }
  nearby.append(grid);
 }
 function sourcePicker(page){
  const options=page.anchor_posts||[];
  if(!options.length)return null;
  if(options.length===1&&page.anchor)return null;
  const picker=el('select');picker.id='shootSourcePost';picker.setAttribute('aria-label','Original source post');
  if(!page.anchor)picker.add(new Option('Choose the original post…',''));
  for(const post of options)picker.add(new Option(post.label+(post.count?' · '+post.count+' photos':''),post.id));
  picker.value=work.sourcePost;picker.onchange=()=>{
   if(!picker.value)return;
   work.sourcePost=picker.value;work.anchorOffset=null;work.rangeMode='';
   read({anchorChanged:true,locate:true});
  };
  return picker;
 }
 function anchorAt(at,control){
  if(work.resolving||work.switching||work.pending||work.writing||work.loading)return;
  work.anchorOffset=at;
  read({anchorChanged:true,locate:at==null,control});
 }
 function drawAnchor(page,locate,control){
  const anchor=page.anchor;
  nearby.replaceChildren();
  const source=el('div',undefined,'shoot-source'),picker=sourcePicker(page);
  if(picker)source.append(picker);
  if(!anchor?.rows?.length){
   nearby.append(source);
   nearby.append(el('p',picker?'Choose which recorded post to review.':'No original post is available for this photo. Check Other posts for suggestions.','muted'));
   return;
  }
  if(!picker)source.append(el('strong',anchor.post.label));
  if(anchor.focus_position)source.append(el('strong','Recognized photo · #'+anchor.focus_position,'shoot-recognized'));
  if(anchor.mixed)source.append(el('small','Marked as a mixed post','muted'));
  const tools=el('div',undefined,'shoot-anchor-tools'),navigation=el('div',undefined,'shoot-line shoot-page');
  const limits=el('div',undefined,'shoot-line shoot-range-tools'),indicator=el('small',undefined,'muted');
  indicator.dataset.rangeStatus='1';indicator.setAttribute('role','status');
  const rangeButton=button('Select a range',()=>{
   work.rangeMode=work.rangeMode?'':'first';
   updateChoices();
  });rangeButton.dataset.endpoint='range';
  const clearRange=button('Clear range',()=>{
   const key=anchor.post.id;work.ranges.delete(key);work.endpoint.delete(key);
   work.rangeMode='';
   if(work.rangeFailure){work.rangeFailure=false;setStatus('')}
   updateChoices();refreshSelection();
  });clearRange.dataset.clearRange='1';
  const firstPosition=anchor.rows[0].position,lastPosition=anchor.rows.at(-1).position;
  const prev=button('← Previous photos',()=>anchorAt(Math.max(0,anchor.offset-anchor.page_size),'previous'));
  const next=button('Next photos →',()=>anchorAt(anchor.offset+anchor.rows.length,'next'));
  prev.dataset.shootControl='previous';next.dataset.shootControl='next';
  prev.disabled=!anchor.has_before;next.disabled=!anchor.has_after;
  const jump=el('input');jump.type='number';jump.min='1';jump.max=String(anchor.total);jump.required=true;
  jump.placeholder='Position';jump.setAttribute('aria-label','Original post photo position');
  const jumpTo=()=>{
   if(!jump.reportValidity())return;
   anchorAt(Math.max(0,jump.valueAsNumber-1),'jump');
  };
  jump.dataset.shootControl='jump';
  jump.onkeydown=event=>{if(event.key==='Enter')jumpTo()};
  const jumpControls=el('div',undefined,'shoot-page-jump');jumpControls.append(jump,button('Go',jumpTo));
  navigation.append(prev,el('strong',firstPosition+'–'+lastPosition+' of '+anchor.total.toLocaleString(),'shoot-count'),next,jumpControls,
   button('Back to recognized photo',()=>anchorAt(null)));
  const suggested=anchor.suggested_range;
  limits.append(rangeButton);
  if(suggested?.start&&suggested.end>suggested.start&&suggested.count!==0){
   const use=button('Suggested run · '+suggested.count+' photos',()=>{
    work.rangeMode='';setRange(anchor.post.id,{first:suggested.start,last:suggested.end});
   });
   use.setAttribute('aria-description','Positions '+suggested.start+' through '+suggested.end+'. '+(suggested.total-suggested.count)+' excluded.');
   use.title=suggested.reason||'Range from the recorded upload';use.dataset.endpoint='suggested';
   use.append(el('span',' · #'+suggested.start+'–#'+suggested.end,'shoot-count'));
   limits.append(use);
  }
  limits.append(clearRange,indicator);
  tools.append(source);
  if(work.mode==='review')tools.append(limits);
  tools.append(navigation);
  nearby.append(tools);
  const grid=el('div',undefined,'shoot-grid');
  for(const row of anchor.rows)grid.append(drawPhoto(row,anchor.rows,{post:anchor.post,anchor:true,focused:row.id===anchor.focus_id}));
  nearby.append(grid);
  if(work.activeView!=='original')return;
  body.scrollTop=0;
  if(locate&&anchor.focus_id){
   requestAnimationFrame(()=>{
    const focus=grid.querySelector('.shoot-focus');
    if(!focus?.isConnected||work?.activeView!=='original')return;
    const top=getComputedStyle(tools).position==='sticky'?tools.getBoundingClientRect().bottom:body.getBoundingClientRect().top;
    body.scrollTop+=focus.getBoundingClientRect().top-top-10;
    const open=focus.querySelector('.shoot-preview');
    (open.disabled?focus.querySelector('.shoot-inspect'):open).focus({preventScroll:true});
   });
  }else if(control){
   const desired=tools.querySelector('[data-shoot-control="'+control+'"]');
   (desired.disabled?grid.querySelector('.shoot-inspect'):desired).focus({preventScroll:true});
  }
 }
 async function rangeClick(row,key){
  if(work.rangeMode==='first'){
   work.endpoint.set(key,{first:row.position});
   work.rangeMode='last';updateChoices();return;
  }
  if(work.rangeMode==='last'){
   work.rangeMode='';
   await setRange(key,{first:work.endpoint.get(key).first,last:row.position});
  }
 }
 async function setRange(key,endpoints){
  const owner=work;
  owner.rangeFailure=false;
  owner.endpoint.set(key,endpoints);updateChoices();
  if(endpoints.first==null||endpoints.last==null)return true;
  const [first,last]=[endpoints.first,endpoints.last].sort((a,b)=>a-b);
  const previous=owner.ranges.get(key);
  const wasExcluded=previous?.excluded||new Set();
  async function resolveRange(){
   if(work!==owner)return;
   clearTimeout(owner.timer);
   owner.resolving=true;updateChoices();setStatus('Checking original positions '+first+'–'+last+'…');
   try{
    const result=await api('finish-shoot',{...query(owner),source_post:key,range_start:first,range_end:last});
    if(work!==owner)return;
    if(!Array.isArray(result.range?.ids)||result.range.ids.length!==result.range.positions?.length)
     throw Error('Workbench did not return the whole range. Retry to check every position.');
    const post=result.anchor.post;
    const positions=result.range.positions;
    owner.ranges.set(key,{first,last,ids:result.range.ids,excluded:wasExcluded,
     meta:new Map(result.range.ids.map((id,index)=>[id,{post,position:positions[index]}]))});
    refreshSelection();
    owner.rangeFailure=false;
    setStatus('');
   }catch(error){
    if(work===owner){owner.rangeFailure=true;setStatus(error.message,resolveRange)}
   }finally{
    if(work===owner){
     owner.resolving=false;updateChoices();
     if(owner.page?.status==='preparing'&&!owner.rangeFailure)owner.timer=setTimeout(()=>read({poll:true}),900);
    }
   }
  }
  await resolveRange();return true;
 }
 function startingPhoto(id){return !work.targetId&&work.mode==='review'&&work.page?.starting_ids?.includes(id)}
 function toggleShootPhoto(row,post){
  const included=checkedIds().has(row.id);
  const ranges=[...work.ranges.values()].filter(range=>range.ids.includes(row.id));
  for(const range of ranges){
   if(included)range.excluded.add(row.id);else range.excluded.delete(row.id);
  }
  if(included)work.manual.delete(row.id);
  else if(!ranges.length)work.manual.set(row.id,{post,position:row.position,display_name:row.display_name});
  updateChoices();refreshSelection(row.id);
 }
 function drawPhoto(row,list,{post=null,anchor=false,focused=false,context=false,selected=false}={}){
  const tile=el('figure',undefined,(focused?'shoot-focus ':'')+(context?'shoot-context':''));
  tile.dataset.photoId=row.id;
  if(row.position)tile.dataset.position=String(row.position);
  const seed=startingPhoto(row.id),canSelect=row.eligible&&!context&&!seed&&(!anchor||work.mode==='review');
  const picture=el('div',undefined,'shoot-picture');
  const preview=button('',async ()=>{
   if(anchor&&work.rangeMode)await rangeClick(row,post.id);
   else if(canSelect)toggleShootPhoto(row,post);
  },'shoot-preview');
  if(anchor)preview.dataset.anchorPhoto='1';
  if(canSelect)preview.dataset.checkShoot=row.id;
  if(seed)preview.dataset.startingPhoto=row.id;
  preview.dataset.photoLabel=label(row);
  preview.setAttribute('aria-label',(seed?'Included starting photo ':'Photo ')+label(row));
  const image=el('img');image.src=photoURL(row,640);image.loading=focused?'eager':'lazy';image.decoding='async';
  image.alt=row.unavailable?'Photo unavailable':'';image.onerror=()=>{image.alt='Preview unavailable'};
  if(row.unavailable)image.removeAttribute('src');
  preview.append(image);
  if(canSelect||seed){
   const tick=el('span',undefined,'shoot-tick');tick.setAttribute('aria-hidden','true');preview.append(tick);
  }
  const inspectPhoto=button('Inspect',()=>inspect(row,list.filter(photo=>!photo.unavailable)),'small shoot-inspect');
  inspectPhoto.hidden=!!row.unavailable;
  inspectPhoto.setAttribute('aria-label','Inspect photo '+label(row));
  picture.append(preview,inspectPhoto);tile.append(picture);
  const caption=el('figcaption'),title=el('div',undefined,'shoot-tile-title');
  if(row.position)title.append(el('strong','#'+row.position));
  if(focused)title.append(el('span','Recognized photo','shoot-chip'));
  if(seed)title.append(el('span','Starting photo · included','shoot-chip'));
  if(title.childNodes.length)caption.append(title);
  const filename=el('span',row.display_name||row.name,'shoot-file muted');filename.title=filename.textContent;
  caption.append(filename);
  const reason=selected?post?.label:context?'Nearby context':row.reason;
  if(reason&&reason!=='Original post order'&&reason!=='Original post order · marked mixed')caption.append(el('small',reason,'muted'));
  tile.append(caption);
  if(row.competitors?.length){
   const evidence=el('details',undefined,'shoot-evidence');
   evidence.append(el('summary','Compare '+row.competitors.length+' '+(row.competitors.length===1?'Set':'Sets')));
   for(const candidate of row.competitors)evidence.append(reference(candidate.reference,candidate.name));
   tile.append(evidence);
  }
  return tile;
 }
 function reference(photo,title){
  if(!photo)return el('p',title,'muted');
  const item=button('',()=>inspect(photo,[photo]),'small quiet shoot-ref');
  const image=el('img');image.src=photoURL(photo,240);image.loading='lazy';image.alt='';
  item.append(image,el('span',title));return item;
 }
 function drawSuggestions(page,control){
  across.replaceChildren();
  const bar=el('div',undefined,'shoot-source');
  bar.append(el('strong','Matches in recorded post order'));
  if(work.targetId){searchMode.value=work.mode;bar.append(searchMode)}
  searchMode.options[1].text=page.held_count?'Held suggestions ('+page.held_count+')':'Held suggestions';
  searchMode.options[2].text=page.different_count?'Different shoot ('+page.different_count+')':'Different shoot';
  across.append(bar);
  if(page.references?.length&&work.targetId){
   const examples=el('details');examples.append(el('summary','Photos already in this Set'));
   for(const photo of page.references)examples.append(reference(photo,photo.name));
   across.append(examples);
  }
  if(page.status==='preparing'){
   across.append(el('p','Finding stretches in other posts…','muted'));return;
  }
  if(!page.strips?.length){
   across.append(el('p',work.mode==='review'?'No more matches from saved analysis. You can still review the original post.':'No photos with this decision for the destination.','muted'));
   return;
  }
  for(const strip of page.strips){
   const region=el('section',undefined,'shoot-section');
   const samePost=strip.post.id===work.sourcePost;
   const first=strip.rows[0].position,last=strip.rows.at(-1).position;
   const positions='#'+first+(first===last?'':'–#'+last);
   region.append(el('h4',(samePost?'Elsewhere in this post · ':'')+strip.post.label+' · '+positions));
   const rows=[strip.before,...strip.rows,strip.after].filter(Boolean);
   const grid=el('div',undefined,'shoot-grid');
   for(const row of rows)grid.append(drawPhoto(row,rows,{post:strip.post,context:row===strip.before||row===strip.after}));
   region.append(grid);across.append(region);
  }
  const nav=el('div',undefined,'shoot-line'),step=page.page_size||page.strips.length;
  const pageAt=(offset,direction)=>{
   if(work.loading)return;
   work.stripOffset=offset;body.scrollTop=0;read({control:direction});
  };
  const previous=button('← Earlier stretches',()=>pageAt(Math.max(0,page.offset-step),'earlier-matches'));
  const next=button('More stretches →',()=>pageAt(page.offset+step,'later-matches'));
  previous.disabled=!page.offset;next.disabled=page.offset+step>=page.total;
  if(!previous.disabled||!next.disabled)nav.append(previous,next);
  across.append(nav);
  if(work.activeView==='matches'&&control?.endsWith('-matches')){
   across.querySelector('.shoot-inspect')?.focus({preventScroll:true});
  }
 }
 function checkedIds(){
  const ids=new Set(work.manual.keys());
  if(work.mode==='review')for(const range of work.ranges.values())for(const id of range.ids)if(!range.excluded.has(id))ids.add(id);
  return ids;
 }
 function selectedIds(){
  const ids=checkedIds();
  if(!work.targetId&&work.mode==='review')for(const id of work.page?.starting_ids||[])ids.add(id);
  return ids;
 }
 function selectionEntries(){
  const meta=new Map(work.manual);
  if(work.mode==='review'){
   for(const range of work.ranges.values())for(const [id,source] of range.meta){
    if(!range.excluded.has(id)&&!meta.has(id))meta.set(id,source);
   }
   const anchor=work.page?.anchor;
   if(anchor&&startingPhoto(anchor.focus_id))meta.set(anchor.focus_id,{post:anchor.post,position:anchor.focus_position});
  }
  const groups=new Map();
  for(const id of selectedIds()){
   const source=meta.get(id),post=source?.post||null,key=post?.id||'';
   if(!groups.has(key))groups.set(key,[]);
   groups.get(key).push({id,...source,post});
  }
  const original=groups.get(work.sourcePost)||[];
  groups.delete(work.sourcePost);
  return [original,...groups.values()].flatMap(rows=>rows.sort((left,right)=>(left.position||0)-(right.position||0)));
 }
 function showView(key,{remember=true}={}){
  if(!work)return;
  const previous=work.activeView;
  if(remember&&previous!==key)work.scrolls.set(previous,body.scrollTop);
  if(key!=='original')work.rangeMode='';
  work.activeView=key;
  for(const [name,[panel,,tab]] of Object.entries(views)){
   panel.hidden=work.showInbox?name!=='original':name!==key;
   tab.setAttribute('aria-selected',String(name===key));tab.tabIndex=name===key?0:-1;
  }
  tabs.hidden=work.showInbox;
  if(key==='selected'&&!work.showInbox)drawSelection('',0,work.scrolls.get(key)||0);
  else body.scrollTop=work.scrolls.get(key)||0;
  updateChoices();
 }
 function refreshSelection(focusId=''){
  if(work.activeView==='selected'&&!work.showInbox)drawSelection(focusId);
 }
 async function drawSelection(focusId='',direction=0,scroll=body.scrollTop){
  const owner=work,serial=++owner.selectionSerial,entries=selectionEntries(),pageSize=60;
  const visible=()=>work===owner&&owner.activeView==='selected'&&owner.selectionSerial===serial;
  const focusTile=()=>[...selectedPanel.querySelectorAll('figure')].find(tile=>tile.dataset.photoId===focusId);
  const fallbackId=focusId&&(focusTile()?.nextElementSibling?.dataset.photoId||focusTile()?.previousElementSibling?.dataset.photoId);
  selectedPanel.replaceChildren();
  if(!entries.length){
   selectedPanel.append(el('p','No photos selected. Choose photos in Original post or Other posts.','muted'));
   if(focusId)views.selected[2].focus();
   return;
  }
  owner.selectedOffset=Math.min(owner.selectedOffset,Math.floor((entries.length-1)/pageSize)*pageSize);
  const page=entries.slice(owner.selectedOffset,owner.selectedOffset+pageSize);
  const nav=el('div',undefined,'shoot-line shoot-anchor-tools');
  const change=delta=>{owner.selectedOffset+=delta;body.scrollTop=0;drawSelection('',delta)};
  const previous=button('← Previous selected',()=>change(-pageSize)),next=button('Next selected →',()=>change(pageSize));
  previous.disabled=!owner.selectedOffset;next.disabled=owner.selectedOffset+pageSize>=entries.length;
  nav.append(el('strong',(owner.selectedOffset+1)+'–'+(owner.selectedOffset+page.length)+' of '+entries.length+' selected','shoot-count'));
  if(!previous.disabled||!next.disabled){nav.prepend(previous);nav.append(next)}
  const grid=el('div',undefined,'shoot-grid');grid.setAttribute('aria-busy','true');
  grid.append(el('p','Loading selected photos…','muted'));
  selectedPanel.append(nav,grid);
  if(direction)(direction<0&&!previous.disabled?previous:direction>0&&!next.disabled?next:views.selected[2]).focus({preventScroll:true});
  try{
   const sourcePosts=Object.fromEntries(page.filter(entry=>entry.post).map(entry=>[entry.id,entry.post.id]));
   const result=await api('selection-images',{job:owner.context.job,scope:owner.context.scope,
    ids:page.map(entry=>entry.id),source_posts:sourcePosts});
   if(!visible())return;
   const imagesById=new Map(result.images.map(row=>[row.id,row]));
   const rows=page.map(entry=>{
    const row=imagesById.get(entry.id);
    return {...row,...entry,display_name:entry.display_name||row?.display_name,
     name:row?.name||'Photo unavailable',eligible:true,unavailable:!row};
   });
   grid.replaceChildren(...rows.map(row=>drawPhoto(row,rows,{post:row.post,selected:true,focused:row.id===owner.focusId})));
   body.scrollTop=scroll;
   if(focusId){
    const tile=[...grid.children].find(item=>item.dataset.photoId===fallbackId);
    (tile?.querySelector('button:not(:disabled)')||views.selected[2]).focus({preventScroll:true});
   }
   updateChoices();
  }catch(error){
   if(!visible())return;
   const failure=el('p',error.message,'muted');failure.setAttribute('role','alert');
   grid.replaceChildren(failure,button('Retry selected photos',()=>drawSelection()));
  }finally{if(visible())grid.setAttribute('aria-busy','false')}
 }
 function updateChoices(){
  if(!work)return;
  const ids=checkedIds(),inboxView=work.showInbox,review=work.mode==='review',selected=selectedIds();
  const visibleLimit=work.page?.anchor?.post?.id,key=visibleLimit||work.sourcePost;
  const range=work.ranges.get(key),endpoint=work.endpoint.get(key);
  const locked=!!(work.resolving||work.pending||work.writing||work.switching||work.loading);
  for(const node of dialog.querySelectorAll('.shoot-preview')){
   const id=node.closest('figure').dataset.photoId,isSelected=selected.has(id);
   const canCheck=!!node.dataset.checkShoot,rangeChoice=!!node.dataset.anchorPhoto&&!!work.rangeMode;
   node.closest('figure').dataset.selected=String(isSelected);
   node.disabled=locked||(!canCheck&&!rangeChoice);
   if(canCheck)node.setAttribute('aria-pressed',String(isSelected));
   node.setAttribute('aria-label',(rangeChoice?'Choose '+work.rangeMode+' position ':canCheck?(isSelected?'Remove photo ':'Select photo '):
    node.dataset.startingPhoto?'Included starting photo ':'Photo ')+node.dataset.photoLabel);
   const tick=node.querySelector('.shoot-tick');
   if(tick)tick.textContent=isSelected?'✓':'';
  }
  for(const node of nearby.querySelectorAll('[data-endpoint]')){
   if(node.dataset.endpoint==='range'){
    node.setAttribute('aria-pressed',String(!!work.rangeMode));
    node.textContent=work.rangeMode?'Cancel range':'Select a range';
   }
   node.disabled=locked;
  }
  const clear=nearby.querySelector('[data-clear-range]');
  if(clear){clear.hidden=!range;clear.disabled=locked}
  const rangeStatus=nearby.querySelector('[data-range-status]');
  if(rangeStatus){
   if(work.rangeMode==='first')rangeStatus.textContent='Tap the first photo.';
   else if(work.rangeMode==='last')rangeStatus.textContent='First #'+endpoint?.first+' · tap the last photo. You can change pages.';
   else if(range){
    const excluded=range.last-range.first+1-range.ids.length;
    const removed=range.ids.filter(id=>range.excluded.has(id)).length;
    rangeStatus.textContent='#'+range.first+'–#'+range.last+' · '+(range.ids.length-removed)+' included'+
     (excluded?' · '+excluded+' unavailable, covered, held or copies':'')+(removed?' · '+removed+' removed':'');
   }else rangeStatus.textContent='Choose photos individually or select a range.';
  }
  command.hidden=inboxView;
  views.selected[2].textContent='Selected ('+selected.size.toLocaleString()+')';
  count.textContent=selected.size.toLocaleString()+' selected';
  const newSetReady=!!work.name.trim()&&selected.size>=2&&ids.size;
  add.hidden=!review;
  addHeld.hidden=!review||!!work.page?.target?.under_review;
  add.disabled=addHeld.disabled=locked||work.targetRequired||work.rangeFailure||!!work.rangeMode||!(work.targetId?ids.size:newSetReady)||!work.session;
  add.textContent=work.targetId?'Add to Set':'Create Set';
  addHeld.textContent=work.targetId?'Add and hold Set':'Create and hold Set';
  for(const choice of [hold,different]){
   choice.hidden=!review||!work.targetId;choice.disabled=locked||work.rangeFailure||!!work.rangeMode||!ids.size||!work.session;
  }
  actions.hidden=inboxView;
  if(actions.hidden)actions.open=false;
  reconsider.hidden=review||!work.targetId;reconsider.disabled=locked||!ids.size||!work.session;
  close.disabled=!!(work.pending||work.writing);
  inbox.disabled=target.disabled=name.disabled=searchMode.disabled=locked;
  if($('shootSourcePost'))$('shootSourcePost').disabled=locked;
  undo.hidden=work.undoRevision==null;undo.disabled=locked||data.state.revision!==work.undoRevision;
 }
 async function reloadReview(){
  const owner=work;
  try{
   await refresh();
   if(work!==owner)return;
   if(!sameCollection(owner.context))throw Error('The collection changed. Close and reopen this review.');
   owner.context=context();owner.session='';owner.page=null;
   owner.views.clear();owner.manual.clear();owner.ranges.clear();owner.endpoint.clear();owner.includeFocus=false;
   owner.rangeMode='';owner.rangeFailure=false;
   owner.scrolls.delete('selected');owner.selectedOffset=0;
   drawDestination();await read({anchorChanged:true});
  }catch(error){if(work===owner)setStatus(error.message,reloadReview)}
 }
 function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')}
 function decide(action,holdForReview=false){
  const owner=work;
  if(owner.pending||owner.writing||!owner.session||!owner.targetId&&action!=='add')return;
  owner.pending={...owner.context,session:owner.session,action,ids:selectionEntries().map(entry=>entry.id),request_id:requestId(),
   ...(!owner.targetId?{name:owner.name,use_selection_order:true}:{}),...(holdForReview?{hold_for_review:true}:{})};
  owner.pendingReady=false;owner.advisory='';
  write();
 }
 async function write(){
  const owner=work,payload=owner.pending;
  clearTimeout(owner.timer);owner.writing=true;updateChoices();
  setStatus('Saving shoot decision…');
  let result;
  try{
   if(!owner.pendingReady){await saveDraft();owner.pendingReady=true}
   result=await api('finish-shoot-action',payload);
   const receipt=result.save_receipt;
   if(!receipt?.id||!Number.isInteger(receipt.saved)||!Number.isInteger(receipt.revision))
    throw Object.assign(Error('Workbench did not confirm this decision.'),{uncertain:true});
  }catch(error){
   if(work!==owner)return;
   owner.writing=false;
   if(!error.uncertain||!owner.pendingReady)owner.pending=null;
   const staleReview=error.code==='review_changed'||error.code==='shoot_session_expired';
   setStatus(error.message,owner.pending?write:staleReview?reloadReview:null);
   updateChoices();return;
  }
  if(work!==owner)return;
  owner.pending=null;owner.writing=false;
  const receipt=result.save_receipt,quantity=receipt.saved;
  data.state.revision=Math.max(data.state.revision,receipt.revision);
  data.state.undo=true;controls();
  owner.dirty=true;owner.undoRevision=receipt.revision;
  owner.receipt=payload.action==='add'
   ?quantity+' '+(quantity===1?'photo':'photos')+' saved in “'+receipt.name+'”.'+(payload.hold_for_review?' Set held in Workbench.':'')
   :quantity+' '+(quantity===1?'photo':'photos')+(payload.action==='hold'?' held for this Set.':payload.action==='different'?' marked as a different shoot.':' available to review again.');
  if(payload.action==='add')owner.targetId=receipt.id;
  setStatus(owner.receipt);await reloadReview();
 }
 async function undoLast(){
  const owner=work;
  owner.writing=true;updateChoices();
  try{
   await mutate('undo');
   if(work!==owner)return;
   owner.dirty=true;owner.undoRevision=null;owner.writing=false;owner.receipt='Undid the last shoot action.';
   if(!data.sets.some(group=>group.id===owner.targetId))owner.targetId='';
   await reloadReview();
  }catch(error){if(work===owner){owner.writing=false;setStatus(error.message);updateChoices()}}
 }
 async function refreshUnderlay(owner){
  if(!sameCollection(owner.context))return;
  if(view)await open(currentKind,currentId,offset,false);
  await refreshDraftSuggestions();await restoreScroll(owner.home);
  if(!dialog.open){
   const returnTo=owner.returnFocus?.isConnected?owner.returnFocus:shootEntry;
   returnTo.focus({preventScroll:true});
  }
 }
 return openReview;
})();
