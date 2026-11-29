// Finish a shoot keeps its checks separate from the organizer's working basket.
const openFinishShoot=(()=>{
 const dialog=el('dialog');dialog.id='finishShoot';
 dialog.setAttribute('aria-labelledby','finishShootHeading');
 const style=el('style');
 style.textContent=`
 #finishShoot{width:min(1320px,96vw);height:min(960px,94dvh);max-height:94dvh;padding:0;overflow:hidden}
 #finishShoot[open],#finishShootPhoto[open]{display:flex;flex-direction:column}
 #finishShoot [hidden]{display:none}
 #finishShoot h2,#finishShoot h3,#finishShoot h4{margin:0}
 #finishShoot header,#finishShoot footer{padding:12px 18px;background:#161b22;border-color:var(--line)}
 #finishShoot header{border-bottom:1px solid var(--line);position:static}
 #finishShoot footer{border-top:1px solid var(--line)}
 #finishShootBody{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;padding:0 18px 18px}
 .shoot-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
 .shoot-line h2,.shoot-line h3{margin-right:auto!important}
 .shoot-line select{max-width:min(100%,340px)}
 .shoot-line input[type="text"]{width:min(220px,100%)}
 .shoot-line input[type="number"]{width:90px}
 .shoot-section{margin:16px 0}
 .shoot-section>p,.shoot-status{margin:6px 0}
 .shoot-anchor-tools{position:sticky;top:0;background:#11151b;z-index:2;padding:9px 0}
 .shoot-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,190px),1fr));gap:8px;margin:6px 0 12px}
 .shoot-grid figure{margin:0;padding:6px;border:1px solid var(--line);border-radius:8px;min-width:0}
 .shoot-grid figure.shoot-focus{outline:2px solid #7ac7ff;outline-offset:-1px;scroll-margin-block:85px}
 .shoot-grid figure:has(input:checked){border-color:#84bf9b;background:#1d2e25}
 .shoot-grid figure.shoot-context{border-style:dashed}
 .shoot-grid figcaption{display:grid;gap:5px;overflow-wrap:anywhere;margin:5px 0}
 .shoot-grid label{display:flex;align-items:baseline;gap:6px}
 .shoot-preview{display:block;width:100%;padding:0;background:#0b0f14;border:0;border-radius:5px}
 .shoot-preview img{display:block;width:100%;height:clamp(140px,22vh,245px);object-fit:contain}
 .shoot-evidence{margin-top:6px}
 .shoot-ref{display:inline-flex;align-items:center;gap:6px;margin:2px 6px 2px 0;max-width:100%;white-space:normal;text-align:left}
 .shoot-ref img{width:55px;height:58px;object-fit:contain}
 .shoot-inbox{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,230px),1fr));gap:8px}
 .shoot-inbox button{text-align:left;white-space:normal;display:grid;gap:5px}
 .shoot-entry{width:100%;margin:8px 0;text-align:left}
 #finishShootPhoto{width:min(1160px,97vw);height:92dvh;padding:12px}
 #finishShootPhoto img{flex:1;min-height:0;max-width:100%;width:100%;object-fit:contain;margin-top:8px}
 .shoot-link{white-space:nowrap}
 @media(max-width:600px){
  #finishShoot{width:100vw;height:100dvh;max-width:100vw;max-height:100dvh}
  #finishShoot header,#finishShoot footer{padding:8px}
  #finishShootBody{padding:0 8px 8px}
  .shoot-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .shoot-preview img{height:clamp(105px,24vw,155px)}
  .shoot-anchor-tools{position:static}
 }
 `;
 document.head.append(style);
 const heading=el('h2','Finish this shoot');heading.id='finishShootHeading';
 const header=el('header'),top=el('div',undefined,'shoot-line'), destination=el('div',undefined,'shoot-line');
 const body=el('div'),nearby=el('section',undefined,'shoot-section'), across=el('section',undefined,'shoot-section');
 body.id='finishShootBody';body.append(nearby,across);
 const footer=el('footer'),choices=el('div',undefined,'shoot-line'),feedback=el('div',undefined,'shoot-line');
 const status=el('p','','shoot-status'),count=el('strong');status.setAttribute('role','status');
 const close=button('Close',()=>{if(!work?.pending&&!work?.writing)dialog.close()});
 const inbox=button('Shoot inbox',()=>chooseDestination('',true));
 const target=el('select');target.setAttribute('aria-label','Shoot destination Set');
 const name=el('input');name.type='text';name.maxLength=250;name.placeholder='Name this shoot';
 name.setAttribute('aria-label','New shoot Set name');
 const searchMode=el('select');searchMode.setAttribute('aria-label','Suggestion decisions');
 searchMode.add(new Option('Suggested photos','review'));searchMode.add(new Option('Held suggestions','held'));
 searchMode.add(new Option('Different shoot','different'));
 const add=button('Add',()=>decide('add'),'primary'), addHeld=button('Add and hold Set',()=>decide('add',true));
 const hold=button('Hold suggestions',()=>decide('hold')),different=button('Different shoot',()=>decide('different'));
 const reconsider=button('Reconsider',()=>decide('reconsider'));
 const retry=button('Retry',()=>work?.resume?.()),undo=button('Undo last shoot action',undoLast);
 top.append(heading,inbox,close);destination.append(target,name);
 header.append(top,destination);choices.append(count,add,addHeld,hold,different,reconsider);
 feedback.append(status,retry,undo);footer.append(choices,feedback);
 dialog.append(header,body,footer);document.body.append(dialog);
 target.onchange=()=>chooseDestination(target.value,false);
 name.oninput=()=>{work.name=name.value;updateChoices()};
 searchMode.onchange=()=>{
  work.views.set(work.mode,work.manual);work.mode=searchMode.value;
  work.manual=work.views.get(work.mode)||new Map();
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
 }
 const zoomPrev=button('← Previous photo',()=>stepZoom(-1)),zoomNext=button('Next photo →',()=>stepZoom(1));
 zoomBar.append(zoomPrev,zoomNext,zoomLabel,button('Close photo',()=>zoom.close()));
 zoom.append(zoomBar,large);document.body.append(zoom);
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
 const shootEntry=button('Finish this shoot',()=>openReview({
  focusId:currentKind==='set'?'':pickFocus(),
  target:currentKind==='set'?currentId:$('target').value,
  sourcePost:knownSource(images.get(pickFocus()),currentKind==='post'?currentId:'')
 }),'small primary');
 shootEntry.id='finishShootEntry';$('selectionCount').after(shootEntry);
 const findEntry=button('Finish this shoot',()=>openReview({
  focusId:suggestionReference||pickFocus(),
  sourcePost:knownSource(images.get(suggestionReference||pickFocus()),currentKind==='post'?currentId:''),
  target:$('target').value
 }),'small primary shoot-link');
 $('suggestions').before(findEntry);
 const viewerEntry=button('Finish this shoot',()=>{
  const id=viewerIds[viewerAt],targetId=currentKind==='set'?currentId:$('target').value;
  const linked=$('viewer').finishShootLink;
  openReview({focusId:id,target:linked?.target??targetId,name:linked?.name,
   sourcePost:linked?(linked.sources.get(id)||''):knownSource(images.get(id),currentKind==='post'?currentId:'')});
 },'small primary');
 $('viewerReference').after(viewerEntry);
 $('viewer').addEventListener('close',()=>{delete $('viewer').finishShootLink});
 const navEntry=button('Shoot inbox',()=>openReview({inbox:true}),'small shoot-entry');
 navEntry.id='shootInbox';$('search').after(navEntry);

 const previousControls=controls;
 controls=function(){
  previousControls();
  shootEntry.classList.toggle('hidden',!selection.size&&currentKind!=='set');
  findEntry.classList.toggle('hidden',!suggestionReference&&!selection.size&&!$('target').value);
  shootEntry.disabled=findEntry.disabled=navEntry.disabled=!data?.job||draftEditsLocked();
  scheduleInbox();
 };
 const previousTargetChanged=targetChanged;
 targetChanged=function(save=true){
  previousTargetChanged(save);
  findEntry.classList.toggle('hidden',!suggestionReference&&!selection.size&&!$('target').value);
 };
 const previousDraw=updateViewerSelection;
 updateViewerSelection=function(){
  previousDraw();
  const photo=images.get(viewerIds[viewerAt]);
  viewerEntry.disabled=!photo||photo.discarded||photo.quarantined||draftEditsLocked();
 };
 const previousCard=card;
 card=function(photo,suggestion=false){
  const tile=previousCard(photo,suggestion);
   if(suggestion===true&&!photo.discarded&&!photo.quarantined){
   const jump=button('↗',()=>openReview({focusId:photo.id,target:$('target').value}),'small quiet');
   jump.title='Finish this shoot from this suggested photo';jump.setAttribute('aria-label',jump.title);
   tile.querySelector('footer').append(jump);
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
   rangeMode:'',anchorOffset:null,dirty:false,serial:0
  };
  body.scrollTop=0;nearby.replaceChildren();across.replaceChildren();
  drawDestination();updateChoices();setStatus('Opening shoot review…');dialog.showModal();close.focus();
  read({anchorChanged:true,locate:true});
 }
 async function chooseDestination(value,showInbox){
  const owner=work;
  if(!owner||owner.pending||owner.writing||owner.resolving||owner.switching)return;
  if(value===owner.targetId&&showInbox===owner.showInbox&&!owner.targetRequired)return;
  const previousChecks=owner.mode==='review'?owner.manual:owner.views.get('review')||new Map();
  const recheck=new Set(previousChecks.keys()),checked=new Set(recheck);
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
   for(const range of owner.ranges.values())range.ids=range.ids.filter(id=>eligible.has(id));
   if(showInbox){owner.ranges.clear();owner.endpoint.clear();owner.anchorOffset=null}
   const scroll=body.scrollTop;
   owner.switching=false;
   drawDestination();updateChoices();
   await read({anchorChanged:true,locate:!recheck.size,prefetched:next});
   if(work===owner)body.scrollTop=recheck.size?scroll:0;
  }catch(error){
   if(work!==owner)return;
   owner.switching=false;target.value=owner.targetRequired?'__choose__':owner.targetId;
   setStatus(error.message,()=>chooseDestination(value,showInbox));
   updateChoices();
  }
 }
 function drawDestination(){
  inbox.hidden=work.showInbox;destination.hidden=work.showInbox;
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
 async function read({anchorChanged=false,locate=false,poll=false,prefetched=null}={}){
  const owner=work;
  if(!owner||owner.pending||owner.writing||owner.resolving||owner.switching)return;
  clearTimeout(owner.timer);
  const serial=++owner.serial,wanted=query(owner);
  const current=()=>work===owner&&dialog.open&&owner.serial===serial;
  if(!poll)setStatus(owner.showInbox?'Checking shoot inbox…':'Loading original post and related suggestions…');
  try{
   if(!sameCollection(owner.context))throw Error('The collection changed. Reopen the shoot from its collection.');
   let page=prefetched||(owner.showInbox&&backgroundPage&&backgroundKey===JSON.stringify(owner.context)&&!poll
    ?backgroundPage:await api('finish-shoot',wanted));
   if(!current())return;
   if(owner.focusId&&!owner.sourcePost&&page.anchor_posts?.length>1)page={...page,anchor:null};
   const previous=owner.page;
   owner.session=page.session||owner.session;owner.page=page;
   if(owner.showInbox)drawInbox(page);
   else{
    if(page.anchor?.post?.id)owner.sourcePost=page.anchor.post.id;
    if(anchorChanged||!previous||(!previous.anchor&&page.anchor))drawAnchor(page,locate);
    if(!poll||previous?.status!==page.status)drawSuggestions(page);
   }
   if(page.status==='preparing'){
    setStatus(owner.showInbox?'Preparing shoots from saved analysis…':'Preparing other posts. You can review the original post now.');
    owner.timer=setTimeout(()=>{if(current())read({poll:true})},900);
   }else{
    const progress=page.total_photos>page.analyzed
     ?'Saved visual analysis covers '+page.analyzed.toLocaleString()+' of '+page.total_photos.toLocaleString()+' photos.':'';
    setStatus(owner.advisory||owner.receipt||progress);
   }
   updateChoices();
  }catch(error){
   if(!current())return;
   const refreshNeeded=error.code==='review_changed'||error.code==='shoot_session_expired';
   setStatus(error.message,refreshNeeded?reloadReview:()=>read({anchorChanged,locate}));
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
  const picker=el('select');picker.setAttribute('aria-label','Original source post');
  if(!page.anchor)picker.add(new Option('Choose the original post…',''));
  for(const post of options)picker.add(new Option(post.label+(post.count?' · '+post.count+' photos':''),post.id));
  picker.value=work.sourcePost;picker.onchange=()=>{
   if(!picker.value)return;
   work.sourcePost=picker.value;work.anchorOffset=null;work.rangeMode='';
   read({anchorChanged:true,locate:true});
  };
  return picker;
 }
 function anchorAt(at){
  if(work.resolving||work.switching||work.pending||work.writing)return;
  work.anchorOffset=at;
  read({anchorChanged:true,locate:at==null});
 }
 function drawAnchor(page,locate){
  const anchor=page.anchor;
  nearby.replaceChildren();
  if(!anchor&&!work.focusId)return;
  const bar=el('div',undefined,'shoot-line');
  bar.append(el('h3','Original post order'));
  const picker=sourcePicker(page);
  if(picker)bar.append(picker);
  if(!anchor?.rows?.length){
   nearby.append(bar);
   nearby.append(el('p',picker?'Choose the recorded post you recognized.':'The selected photo has no available original post in this collection.','muted'));
   return;
  }
  bar.append(el('small',anchor.post.label+' · '+anchor.total.toLocaleString()+' photos','muted'));
  const tools=el('div',undefined,'shoot-anchor-tools'), navigation=el('div',undefined,'shoot-line');
  const limits=el('div',undefined,'shoot-line'), indicator=el('small');indicator.dataset.rangeStatus='1';
  const begin=button('Set first',()=>rangeMode('first')),end=button('Set last',()=>rangeMode('last'));
  begin.dataset.endpoint='first';end.dataset.endpoint='last';
  const clearRange=button('Clear range',()=>{
   const key=anchor.post.id;work.ranges.delete(key);work.endpoint.delete(key);
   work.rangeMode='';
   if(work.rangeFailure){work.rangeFailure=false;setStatus('')}
   updateChoices();
  });clearRange.dataset.clearRange='1';
  const firstPosition=anchor.rows[0].position,lastPosition=anchor.rows.at(-1).position;
  const prev=button('← Previous photos',()=>anchorAt(Math.max(0,anchor.offset-anchor.rows.length)));
  const next=button('Next photos →',()=>anchorAt(anchor.offset+anchor.rows.length));
  prev.disabled=!anchor.has_before;next.disabled=!anchor.has_after;
  const jump=el('input');jump.type='number';jump.min='1';jump.max=String(anchor.total);jump.required=true;
  jump.placeholder='Position';jump.setAttribute('aria-label','Original post photo position');
  const jumpTo=()=>{
   if(!jump.reportValidity())return;
   anchorAt(Math.max(0,jump.valueAsNumber-Math.ceil(anchor.rows.length/2)));
  };
  jump.onkeydown=event=>{if(event.key==='Enter')jumpTo()};
  navigation.append(prev,el('small',firstPosition+'–'+lastPosition+' of '+anchor.total.toLocaleString()),next,
   jump,button('Go',jumpTo));
  if(work.focusId)navigation.append(button('Return to recognized photo',()=>anchorAt(null)));
  const suggested=anchor.suggested_range;
  if(suggested?.start&&suggested.end>suggested.start&&suggested.count!==0){
   const use=button('Select #'+suggested.start+'–#'+suggested.end+' ('+(suggested.count??suggested.end-suggested.start+1)+')',()=>{
    setRange(anchor.post.id,{first:suggested.start,last:suggested.end});
   });use.title=suggested.reason||'Range from the recorded upload';use.dataset.endpoint='suggested';
   limits.append(use);
  }
  limits.append(begin,end,clearRange,indicator);
  tools.append(bar,navigation);
  if(work.mode==='review')tools.append(limits);
  nearby.append(tools);
  const grid=el('div',undefined,'shoot-grid');
  for(const row of anchor.rows)grid.append(drawPhoto(row,anchor.rows,{anchorKey:anchor.post.id,focused:row.id===anchor.focus_id}));
  nearby.append(grid);
  if(locate&&anchor.focus_id){
   requestAnimationFrame(()=>{
    const focus=grid.querySelector('.shoot-focus');
    if(!focus?.isConnected)return;
    focus.scrollIntoView({block:'center',inline:'nearest'});focus.querySelector('.shoot-preview').focus({preventScroll:true});
   });
  }
 }
 function rangeMode(mode){
  work.rangeMode=mode;updateChoices();
 }
 async function rangeClick(event,row,key){
  const prior=work.endpoint.get(key)||{},mode=work.rangeMode;
  const endpoints={...prior};
  if(mode==='first'||mode==='last')endpoints[mode]=row.position;
  else if(event.shiftKey){
   endpoints.first=prior.first??prior.last??row.position;endpoints.last=row.position;
  }else return false;
  work.rangeMode=mode==='first'&&endpoints.last==null?'last':'';
  await setRange(key,endpoints);
  return true;
 }
 async function setRange(key,endpoints){
  const owner=work;
  owner.rangeFailure=false;
  owner.endpoint.set(key,endpoints);updateChoices();
  if(endpoints.first==null||endpoints.last==null)return true;
  const [first,last]=[endpoints.first,endpoints.last].sort((a,b)=>a-b);
  const original=owner.page?.anchor;
  const visible=original?.rows.filter(photo=>photo.position>=first&&photo.position<=last)||[];
  const previous=owner.ranges.get(key);
  const wasExcluded=previous?.excluded||new Set();
  if(visible.length===last-first+1){
   owner.ranges.set(key,{first,last,ids:visible.filter(photo=>photo.eligible).map(photo=>photo.id),excluded:wasExcluded});
   updateChoices();return true;
  }
  async function resolveRange(){
   if(work!==owner)return;
   clearTimeout(owner.timer);
   owner.resolving=true;updateChoices();setStatus('Checking original positions '+first+'–'+last+'…');
   try{
    const result=await api('finish-shoot',{...query(owner),source_post:key,range_start:first,range_end:last});
    if(work!==owner)return;
    if(!Array.isArray(result.range?.ids))throw Error('Workbench did not return the whole range. Retry to check every position.');
    owner.ranges.set(key,{first,last,ids:result.range.ids,excluded:wasExcluded});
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
 function drawPhoto(row,list,{anchorKey='',focused=false,context=false}={}){
  const tile=el('figure',undefined,(focused?'shoot-focus ':'')+(context?'shoot-context':''));
  tile.dataset.photoId=row.id;
  if(row.position)tile.dataset.position=String(row.position);
  const preview=button('',async event=>{
   if(anchorKey&&work.mode==='review'&&(work.rangeMode||event.shiftKey)){
    if(!work.resolving&&!work.pending)await rangeClick(event,row,anchorKey);
   }else inspect(row,list);
  },'shoot-preview');
  preview.setAttribute('aria-label','Inspect '+label(row));
  const image=el('img');image.src=photoURL(row,640);image.loading=focused?'eager':'lazy';image.decoding='async';
  image.alt=row.display_name||row.name;preview.append(image);tile.append(preview);
  const caption=el('figcaption');
  const text=(focused?'Recognized photo · ':'')+label(row);
  const starting=!work.targetId&&work.page?.starting_ids?.includes(row.id);
  if(starting&&anchorKey){
   caption.append(el('span',text),el('small','Starting photo · included','muted'));
  }else if(row.eligible&&!context&&(!anchorKey||work.mode==='review')){
   const checked=el('input');checked.type='checkbox';checked.value=row.id;checked.dataset.checkShoot='1';
   checked.setAttribute('aria-label','Include '+label(row));checked.onchange=()=>{
    const excludedByRange=[...work.ranges.values()].filter(range=>range.ids.includes(row.id));
    for(const range of excludedByRange){
     if(checked.checked)range.excluded.delete(row.id);else range.excluded.add(row.id);
    }
    if(checked.checked&&!excludedByRange.length)work.manual.set(row.id,{post:anchorKey,position:row.position});
    if(!checked.checked)work.manual.delete(row.id);
    if(anchorKey&&!work.endpoint.has(anchorKey)&&checked.checked)work.endpoint.set(anchorKey,{first:row.position});
    updateChoices();
   };
   const indicator=el('label');indicator.append(checked,el('span',text));caption.append(indicator);
   if(!anchorKey)caption.append(el('small',row.reason||
    (work.mode==='review'?'Candidate':work.mode==='held'?'Held for this Set':'Different shoot for this Set'),'muted'));
  }else{
   caption.append(el('span',text));
   const reason=context?'Outside suggested stretch':row.reason;
   if(reason)caption.append(el('small',reason,'muted'));
  }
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
 function drawSuggestions(page){
  across.replaceChildren();
  const bar=el('div',undefined,'shoot-line');
  bar.append(el('h3','Related stretches in original post order'));
  if(work.targetId){searchMode.value=work.mode;bar.append(searchMode)}
  searchMode.options[1].text=page.held_count?'Held suggestions ('+page.held_count+')':'Held suggestions';
  searchMode.options[2].text=page.different_count?'Different shoot ('+page.different_count+')':'Different shoot';
  across.append(bar);
  if(page.target?.name){
   const badge=page.target.under_review?' · Set under review':page.target.library?' · Library Set':'';
   across.append(el('p','Destination · '+page.target.name+badge,'muted'));
  }
  if(page.references?.length&&(work.targetId||!page.anchor)){
   const examples=el('details');examples.append(el('summary',work.targetId?'Photos already in this Set':'Starting photo'));
   for(const photo of page.references)examples.append(reference(photo,photo.name));
   across.append(examples);
  }
  if(page.status==='preparing'){
   across.append(el('p','Finding stretches in other posts…','muted'));return;
  }
  if(!page.strips?.length){
   across.append(el('p',work.mode==='review'?'No further candidate stretches from saved evidence.':'No photos with this decision for the destination.','muted'));
   return;
  }
  for(const strip of page.strips){
   const region=el('section',undefined,'shoot-section');
   const samePost=strip.post.id===work.sourcePost;
   region.append(el('h4',(samePost?'Elsewhere in this post · ':'')+strip.post.label));
   const rows=[strip.before,...strip.rows,strip.after].filter(Boolean);
   const grid=el('div',undefined,'shoot-grid');
   for(const row of rows)grid.append(drawPhoto(row,rows,{context:row===strip.before||row===strip.after}));
   region.append(grid);across.append(region);
  }
  const nav=el('div',undefined,'shoot-line'),step=page.page_size||page.strips.length;
  const previous=button('← Earlier stretches',()=>{work.stripOffset=Math.max(0,page.offset-step);read()});
  const next=button('More stretches →',()=>{work.stripOffset=page.offset+step;read()});
  previous.disabled=!page.offset;next.disabled=page.offset+step>=page.total;
  if(!previous.disabled||!next.disabled)nav.append(previous,next);
  across.append(nav);
 }
 function checkedIds(){
  const ids=new Set(work.manual.keys());
  if(work.mode==='review')for(const range of work.ranges.values())for(const id of range.ids)if(!range.excluded.has(id))ids.add(id);
  return ids;
 }
 function updateChoices(){
  if(!work)return;
  const ids=checkedIds(),inboxView=work.showInbox,review=work.mode==='review';
  const visibleLimit=work.page?.anchor?.post?.id,key=visibleLimit||work.sourcePost;
  const range=work.ranges.get(key),endpoint=work.endpoint.get(key),first=endpoint?.first,last=endpoint?.last;
  const selected=new Set(ids);
  if(!work.targetId&&review)for(const id of work.page?.starting_ids||[])selected.add(id);
  const locked=!!(work.resolving||work.pending||work.writing||work.switching);
  for(const node of dialog.querySelectorAll('[data-check-shoot]')){
   node.checked=ids.has(node.value);node.disabled=locked;
  }
  for(const node of nearby.querySelectorAll('[data-endpoint]')){
   node.setAttribute('aria-pressed',String(node.dataset.endpoint===work.rangeMode));
   node.disabled=locked;
  }
  const clear=nearby.querySelector('[data-clear-range]');
  if(clear)clear.disabled=locked||!endpoint;
  const rangeStatus=nearby.querySelector('[data-range-status]');
  if(rangeStatus){
   if(work.rangeMode)rangeStatus.textContent='Choose the '+work.rangeMode+' photo. You can page or jump first.';
   else if(range)rangeStatus.textContent='Positions '+range.first+'–'+range.last+' · '+range.ids.filter(id=>!range.excluded.has(id)).length+' included'+
    (range.last-range.first+1-range.ids.length?' · '+(range.last-range.first+1-range.ids.length)+' unavailable or already saved':'');
   else if(first||last)rangeStatus.textContent=(first?'First: #'+first:'Last: #'+last)+' · choose the other end';
   else rangeStatus.textContent='Choose both ends, or Shift-click a photo after checking the first.';
  }
  choices.hidden=inboxView||work.targetRequired;
  count.textContent=selected.size+' '+(selected.size===1?'photo':'photos')+
   (work.targetId?(review?' selected':' to reconsider'):' for the new Set');
  const newSetReady=!!work.name.trim()&&selected.size>=2&&ids.size;
  add.hidden=addHeld.hidden=!review;
  if(work.page?.target?.under_review)addHeld.hidden=true;
  add.disabled=addHeld.disabled=locked||work.targetRequired||work.rangeFailure||!(work.targetId?ids.size:newSetReady)||!work.session;
  add.textContent=work.targetId?'Approve '+ids.size+' · Add to Set':'Approve '+selected.size+' · Create Set';
  addHeld.textContent='Approve '+selected.size+' · Hold Set';
  for(const choice of [hold,different]){
   choice.hidden=!review||!work.targetId;choice.disabled=locked||work.rangeFailure||!ids.size||!work.session;
  }
  reconsider.hidden=review||!work.targetId;reconsider.disabled=locked||!ids.size||!work.session;
  close.disabled=!!(work.pending||work.writing);
  inbox.disabled=target.disabled=name.disabled=searchMode.disabled=locked;
  undo.hidden=work.undoRevision==null;undo.disabled=locked||data.state.revision!==work.undoRevision;
 }
 async function reloadReview(){
  const owner=work;
  try{
   await refresh();
   if(work!==owner)return;
   if(!sameCollection(owner.context))throw Error('The collection changed. Close and reopen this review.');
   owner.context=context();owner.session='';owner.page=null;
   owner.views.clear();owner.manual.clear();owner.ranges.clear();owner.endpoint.clear();
   owner.rangeMode='';owner.rangeFailure=false;
   drawDestination();await read({anchorChanged:true});
  }catch(error){if(work===owner)setStatus(error.message,reloadReview)}
 }
 function requestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')}
 function decide(action,holdForReview=false){
  const owner=work,ids=[...checkedIds()];
  if(owner.pending||owner.writing||!owner.session||!owner.targetId&&action!=='add')return;
  owner.pending={...owner.context,session:owner.session,action,ids,request_id:requestId(),
   ...(!owner.targetId?{name:owner.name}:{}),...(holdForReview?{hold_for_review:true}:{})};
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
