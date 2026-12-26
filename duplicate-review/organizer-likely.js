// Checks belong to one proposal. Approval commits them through the existing review transaction.
const likelyPanel = el('section');
likelyPanel.id = 'likelyGroups';
likelyPanel.setAttribute('aria-label','Likely groups across posts');
const recentLikelyViews=new Map();
let likelyViewerActions=null;
function groupViewer(){
 return $('viewer').dataset.matchReview==='1'&&likelyViewerActions;
}
const ordinaryToggle=toggle;
toggle=function(photo){
 const group=groupViewer();
 if(!group)return ordinaryToggle(photo);
 if($('viewer').dataset.memberPreview==='1')return;
 if(!busy&&photo){group.choose(photo.id);updateViewerSelection()}
};
const ordinaryViewerSelection=updateViewerSelection;
updateViewerSelection=function(){
 ordinaryViewerSelection();
 const group=groupViewer();
 if(!group)return;
 const id=viewerIds[viewerAt], photo=group.state.known.get(id);
 const selected=group.discarding?group.state.discards:group.state.selected;
 $('viewerSelect').disabled=$('viewer').dataset.memberPreview==='1'||busy||!photo||(!group.discarding&&!!photo.unavailable_reason);
 $('viewerSelect').textContent=$('viewer').dataset.memberPreview==='1'?'Already in Set':selected.has(id)?'✓ Checked':'Check photo';
 $('viewerReference').textContent=group.state.reference===id?'Clear reference':'Use for suggestions';
};
$('viewerReference').addEventListener('click',event=>{
 const group=groupViewer();if(!group)return;
 event.stopImmediatePropagation();group.pin(viewerIds[viewerAt]);updateViewerSelection();
},true);
$('viewer').addEventListener('close',()=>{delete $('viewer').dataset.matchReview});
const likelyStyle = el('style');
likelyStyle.textContent = `
 #likelyGroups{--photo-size:230px}
 #viewer[data-match-review] :is(#viewerMainPreset,#viewerEdit){display:none}
 .set-members-strip{flex:none;min-width:0;margin:3px 0}
 .set-members-strip summary{cursor:pointer;font-weight:600;padding:4px 0}
 .set-member-photos{display:flex;gap:5px;overflow-x:auto;max-width:100%;padding:2px 0}
 .set-member-photos button{flex:none;padding:0;background:var(--panel);overflow:hidden}
 .set-member-photos img{display:block;width:68px;height:clamp(42px,9vh,84px);object-fit:contain}
 .set-members-strip .row{gap:6px;margin-top:3px}
 .set-member-photos button.pending-member{border:2px dashed var(--accent)}
 .set-members-strip .pending-count{color:var(--accent)}
 #likelyGroups h2,#likelyGroups h3{margin:0}
 #likelyGroups .match-body{flex:1;max-height:none;min-height:0;padding:8px 12px}
 #likelyGroups .match-body>p{margin:4px 0 8px}
 .likely-header,.likely-footer{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:7px 12px;flex:none}
 .likely-header{border-bottom:1px solid var(--line)}.likely-header h2{margin-right:auto!important}
 .likely-footer{border-top:1px solid var(--line)}.likely-footer .primary{margin-left:auto}
 #likelyGroups .likely-footer{padding-inline-end:max(5.5rem,calc(env(safe-area-inset-right) + 5rem))}
 .likely-tools{display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin:4px 0}
 .likely-footer .likely-error{color:#ffb7aa;font-weight:600}
 .likely-membership button,.likely-membership span{display:block;flex:1 1 auto;min-width:0;max-width:100%;padding:3px 6px;color:inherit;font:inherit;line-height:inherit;text-align:start;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .likely-membership button{background:transparent;border:0;border-radius:0;cursor:pointer}
 .likely-membership button:hover,.likely-membership button:focus-visible{background:#365f73;text-decoration:underline}
 .likely-membership button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
 .likely-discarding .match-photo:has(input:checked){border-color:#ee987f}
 .likely-tools .likely-discard{color:#ffbaa8;border-color:#a86351}
 .likely-discard-note{color:#ffbaa8;margin:4px 0}
 #workspace:has(.likely-discard-note) :is(#matchWorkspace,#matchRelated) .match-photo:has(input:checked){border-color:#ee987f;background:#462822}
 #workspace:has(.likely-discard-note) :is(#matchWorkspace,#matchRelated) .match-photo input{accent-color:#ee987f}
 .likely-status{margin:0;color:var(--muted);font-size:.92em}
 .likely-destination{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:5px}
 .likely-destination select,.likely-destination input{max-width:100%;min-width:150px}
 .likely-size{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;margin-inline-start:auto}
 .likely-destination .likely-size input{min-width:0;width:90px;padding:0;accent-color:var(--accent)}
 .likely-comparison,.likely-suggestions{min-width:0}
 .likely-comparison h3{font-size:1em;padding:2px 0 5px}
 .likely-photos{display:flex;flex-wrap:wrap;gap:6px;align-items:flex-start}
 .likely-photos .match-photo{--ratio:clamp(.4,var(--frame-ratio,.75),2.5);padding:3px;border-radius:6px;max-width:100%;
  flex:var(--ratio) 1 min(100%,calc(var(--photo-size) * 1.4 * var(--ratio)),calc(var(--photo-size) * 1.65))}
 .likely-photos .match-photo:has(input:checked){border-color:var(--accent)}
 .likely-photos .likely-enlarge{display:block;width:100%;padding:0;border:0;background:#0c1015}
 .likely-post-browser .match-photo.assigned,#matchRelated .match-photo.assigned{border:2px solid #78bbd7}
 #matchRelated .match-photo.assigned:has(input:checked){border-color:var(--accent)}
 .likely-post-browser .located:not(.shoot-suggestion) .likely-enlarge{position:relative}
 .likely-post-browser .located:not(.shoot-suggestion) .likely-enlarge::after{
  content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;border:2px dashed #c5cbd2}
 .likely-membership{display:flex;flex-wrap:wrap;margin:-2px -2px 3px;border-radius:3px 3px 0 0;background:#294759;color:#eef9ff;font-size:.92em;font-weight:700;line-height:1.2;overflow-wrap:anywhere}
 .likely-photos .match-photo img{width:100%;height:auto;aspect-ratio:var(--ratio);max-height:min(70dvh,calc(var(--photo-size) * 1.8));object-fit:contain}
 .likely-photos label{display:flex;gap:6px;align-items:center;padding:4px 3px;cursor:pointer}
 .likely-photos input[type=checkbox]{width:18px;height:18px;flex:0 0 18px;margin:0;accent-color:var(--accent)}
 .likely-photos label span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .likely-photos .likely-source{display:block;max-width:100%;padding:2px 4px;color:var(--accent);background:none;border:0;text-decoration:underline;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .likely-suggestions .match-examples{margin:0 0 8px}
 .likely-suggestions .match-examples img{max-width:none}
 .likely-post-browser{margin:8px 0;border:1px solid var(--line);border-radius:6px;padding:6px;min-width:0}
 .likely-post-browser summary{cursor:pointer;font-weight:600}
 .likely-post-controls{display:flex;gap:5px;align-items:center;flex-wrap:wrap;padding:6px 0}
 .likely-post-controls select{min-width:0;max-width:100%}
 .likely-post-columns{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
 .likely-post-columns input{width:88px;min-width:0;padding:0;accent-color:var(--accent)}
 .likely-post-columns output{min-width:2.2em;text-align:center}
 .likely-post-browser .likely-photos.fixed-columns{display:grid;grid-template-columns:repeat(var(--post-columns),minmax(0,1fr))}
 .likely-post-browser .fixed-columns .match-photo img{max-height:70dvh}
 .likely-post-controls [aria-pressed=true]{border-color:var(--accent);color:var(--accent)}
 .likely-post-merge-button{border-color:var(--accent);color:var(--accent)}
 .likely-merge-dialog{width:min(470px,94vw);max-height:85dvh;overflow:auto}
 .likely-merge-dialog h2{margin:0}
 .likely-merge-dialog ul{margin:8px 0;padding-inline-start:22px}
 .likely-merge-actions{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:8px;margin-top:14px}
 .likely-photos .unavailable{color:var(--muted);font-size:.8em}
 .likely-review-nav{display:flex;align-items:center;gap:4px;flex-wrap:wrap;margin:4px 0 8px}
 .likely-review-nav button{padding:6px 10px;background:transparent;color:var(--muted)}
 .likely-review-nav button[aria-pressed=true]{color:var(--text);background:var(--panel);border-color:var(--accent)}
 .likely-additions{min-width:0;padding:8px 12px;background:var(--bg);border:1px solid var(--line);border-radius:8px}
 .likely-additions h4{margin:6px 0 4px}.likely-additions .likely-tools{justify-content:space-between}
 .likely-additions .likely-strip+.likely-strip{margin-top:10px}
 .likely-additions .likely-photos{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,146px),1fr))}
 .likely-additions .likely-photos img{height:clamp(110px,calc(var(--photo-size)*.72),225px);max-height:none}
 .likely-additions .likely-enlarge{border-radius:4px}.likely-additions .likely-tools span{color:var(--muted)}
 .likely-comparison:not([data-pane=additions])>.likely-additions,.likely-comparison[data-pane=additions]>.likely-post-browser{display:none}
 .likely-comparison[data-pane=additions] .likely-suggestions .likely-photos{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,calc(var(--photo-size)*.72)),1fr))}
 .likely-comparison[data-pane=additions] .likely-suggestions .likely-photos img{height:var(--photo-size);max-height:50dvh}
 .likely-more-actions{display:none}.likely-secondary-actions{display:contents}
 .likely-more-actions:has(+.likely-secondary-actions:empty){display:none}
 @media(min-width:960px) and (min-height:520px){
  #likelyGroups .match-body:has(.likely-comparison[data-pane=additions]){display:flex;flex-direction:column;overflow:hidden}
  .likely-comparison[data-pane=additions]{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(0,1fr);gap:12px;min-height:0;flex:1}
  .likely-comparison[data-pane=additions]>section{min-height:0;overflow:auto;overscroll-behavior:contain}
 }
 @media(max-width:959px),(max-height:519px){
  .likely-comparison[data-pane=additions]>.likely-suggestions,.likely-comparison[data-pane=posts]>.likely-suggestions{display:none}
  .likely-review-nav{position:sticky;top:0;z-index:2;background:var(--bg);padding:4px 0}
 }
 @media(max-width:640px){
  #likelyGroups .likely-header{display:grid;grid-template-columns:minmax(0,1fr) auto auto}
  .likely-header h2{grid-column:1/3;grid-row:1}.likely-header>button:last-child{grid-column:3;grid-row:1;justify-self:end}
  .likely-header>select{grid-column:1;grid-row:2;width:100%;min-width:0}
  .likely-header>button:not(:last-child){grid-row:2}
  .likely-destination select{min-width:0;flex:1 1 40%}.likely-destination>input{order:1;flex:1 1 40%;min-width:80px}
  .likely-destination .likely-size{order:2}
  .likely-review-nav{flex-wrap:nowrap;gap:3px}.likely-review-nav button{flex:1;padding:7px 4px}
  .likely-review-nav button,.likely-photos label{min-height:36px}
  .likely-suggestions .likely-photos{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,calc(var(--photo-size)*.72)),1fr))}
  .likely-suggestions .likely-photos img{height:var(--photo-size);max-height:42dvh}
  #likelyGroups .likely-footer{position:relative}
  .likely-footer .primary[data-destination]::after{content:attr(data-destination);display:block;max-width:39vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:.82em;font-weight:500}
  .likely-more-actions{display:inline-block}.likely-footer .likely-status{width:100%;font-size:.8em}
  .likely-secondary-actions{display:none}
  .likely-footer:has(.likely-more-actions[aria-expanded=true]) .likely-secondary-actions{display:flex;position:absolute;bottom:100%;left:4px;z-index:3;flex-direction:column;gap:4px;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px}
 }
 @media(min-width:960px) and (min-height:520px){
  #likelyGroups .match-body:has(.likely-post-browser[open]){display:flex;flex-direction:column;overflow:hidden}
  .likely-comparison:has(.likely-post-browser[open]){flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:10px}
  .likely-comparison:has(.likely-post-browser[open])>.likely-suggestions,.likely-comparison>.likely-post-browser[open]{overflow-y:auto;min-height:0;overscroll-behavior:contain}
  .likely-comparison>.likely-post-browser[open]{margin:0}
  .likely-post-browser[open] .likely-post-controls{position:sticky;top:0;z-index:1;background:var(--bg)}
 }
 @media(max-width:640px){
  #likelyGroups{width:100%;height:100dvh;border-radius:0}
  #likelyGroups .match-body,.likely-header,.likely-footer{padding:6px}
  .likely-header,.likely-footer{gap:4px}.likely-size{margin-inline-start:0}
 }
`;
document.head.append(likelyStyle);


function confirmMatchingPostMerge(plan){
 const dialog=el('dialog',undefined,'likely-merge-dialog');
 const title=el('h2','Merge into one Set');
 dialog.setAttribute('aria-label',title.textContent);
 const total=el('p');total.append(el('strong',plan.name+' · '+plan.count+' photos after merging in this collection'));
 const counts=el('ul');counts.append(el('li',plan.from_post+' from '+plan.post));
 if(plan.checked_elsewhere)counts.append(el('li',plan.checked_elsewhere+' checked from other matching posts'));
 if(plan.other_members)counts.append(el('li',plan.other_members+' additional photos already in the Sets being kept together'));
 dialog.append(title,total,counts);
 if(plan.sets.length){
  const sets=el('ul');
  for(const group of plan.sets){
   sets.append(el('li',(group.id===plan.target?'Keep ':'Merge in ')+group.name+' ('+group.count+')'));
  }
  dialog.append(sets);
 }else dialog.append(el('p','This creates a new Workbench Set.'));
 if(plan.skipped)dialog.append(el('p',plan.skipped+' unavailable photos from the post will stay out.'));
 const hold=el('input'),label=el('label');
 hold.type='checkbox';hold.checked=hold.disabled=plan.under_review;
 label.append(hold,document.createTextNode(' Keep merged Set under review'));
 const actions=el('div',undefined,'likely-merge-actions');
 const cancel=button('Cancel',()=>dialog.close());
 actions.append(cancel,button('Merge into '+plan.name,()=>dialog.close('merge'),'primary'));
 dialog.append(label,actions);document.body.append(dialog);
 return new Promise(resolve=>{
  dialog.onclose=()=>{const result=dialog.returnValue==='merge'?hold.checked:null;dialog.remove();resolve(result)};
  dialog.showModal();cancel.focus();
 });
}

async function openLikelyGroups(breadth='started',at,focusPost,resumeKey){
 const job=data.job, scope=data.scope;
 let closed=false, saving=false, dirty=false, serial=0, queueChanged=true, invalidateSide=()=>{}, sideControls=null;
 let mode=suggestionMode(),updateDraftRow;
 const viewKey=()=>breadth==='started'||breadth==='shoots'?breadth+'-'+mode:breadth;
 function leaveDiscard(){
  const state=breadth==='shoots'&&page&&choices.get(page.key);
  if(state?.discards){
   const {discards,discardRangeStart,...keepers}=state;
   choices.set(page.key,keepers);
  }
 }
 function remember(){
  leaveDiscard();
  if(page&&!page.unavailablePost)recentLikelyViews.set(viewKey(),{job,scope,revision:pageRevision,session,index,choices});
 }
 function recalled(){
  const saved=recentLikelyViews.get(viewKey());
  return saved?.job===job&&saved.scope===scope&&saved.revision===data.state.revision?saved:null;
 }
 matchWorkspace.mount(likelyPanel,()=>{
  closed=true;++serial;invalidateSide();likelyViewerActions=null;likelyPanel.dispatchEvent(new Event('match-leave'));
  remember();
  if(dirty&&view&&job===data.job&&!matchWorkspace.active)refreshPost();
 });
 const resume=recalled();
 let choices=resume?.choices||new Map();
 let discardUndo=null;
 let session=resume?.session||'', index=at??resume?.index??0, page=null,pageRevision=data.state.revision;
 const {range,tier}=matchWorkspace.navigation(breadth,value=>switchList(value));

 const header=el('div',undefined,'likely-header'), body=el('div',undefined,'match-body');
 const footer=el('div',undefined,'likely-footer'), status=el('p','Finding cross-post groups…','likely-status');
 status.setAttribute('role','status');
 const prev=button('Previous group',()=>task(()=>load(index-1)));
 const next=button('Next group',()=>task(()=>load(index+1)));
 const browse=button('Groups',()=>matchWorkspace.browse(),'small match-mobile-nav');
 const find=button('Find the rest',()=>matchWorkspace.side(true),'small match-mobile-related');

 const modeLabel=el('label','Suggestion mode'), modePicker=el('select');
 modePicker.add(new Option('Photoshoot','photoshoot'));modePicker.add(new Option('Outfit','outfit'));
 modePicker.value=mode;
 modePicker.title='Photoshoot uses outfit, scene and post clues. Outfit compares clothing across sources. Automatic matching stays strict.';
 modeLabel.append(modePicker);range.append(modeLabel);
 modePicker.onchange=()=>task(()=>switchList(breadth,modePicker.value));
 async function switchList(value,nextMode=mode,post,focusGroup){
  remember();tier.value=breadth=value;
  if(mode!==nextMode){mode=nextMode;setSuggestionMode(mode)}
  const saved=recalled();
  choices=saved?.choices||new Map();session=saved?.session||'';queueChanged=true;page=null;
  matchWorkspace.closeDrawer();await load(saved?.index||0,undefined,post,focusGroup);
 }
 const batchMode=()=>breadth==='batch'||breadth==='pairs';
 const heading=el('h2','Likely groups across posts');
 const batch=button('Review several',()=>task(()=>switchList('batch')));
 header.append(browse,heading,batch,prev,next,find);
 prev.disabled=next.disabled=true;
 likelyPanel.replaceChildren(header,body,footer);
 matchWorkspace.setQueue([],0,()=>{},range);
 footer.append(status);
 const protectSave=event=>{if(saving){event.preventDefault();event.returnValue=''}};
 window.addEventListener('beforeunload',protectSave);

 async function refreshPost(){
  if(data.job!==job||!view)return;
  try{const saved=captureSession();await open(currentKind,currentId,view.offset||0,false);await related();await restoreScroll(saved)}
  catch(error){toast(error.message)}
 }
 likelyPanel.addEventListener('match-leave',()=>window.removeEventListener('beforeunload',protectSave),{once:true});
 await saveDraft();

 function preview(photo,list,source,shootTarget,shootName,memberPreview=false){
  $('viewer').dataset.memberPreview=memberPreview?'1':'0';
  for(const p of list)images.set(p.id,p);
  $('viewer').finishShootLink={
   target:shootTarget,name:shootName,sources:new Map(list.map(item=>[item.id,source]))
  };
  $('viewer').dataset.matchReview='1';
  viewerIds=list.map(p=>p.id);viewerAt=viewerIds.indexOf(photo.id);
  drawViewer();$('viewer').showModal();
 }
 function photoFigure(photo,list,source,shootTarget,shootName){
  const figure=el('figure',undefined,'match-photo'),
   b=button('',()=>preview(photo,list,source,shootTarget,shootName),'likely-enlarge'),im=el('img');
  function setFrame(width,height){
   if(width>0&&height>0)figure.style.setProperty('--frame-ratio',String(width/height));
  }
  if(photo.dimensions)setFrame(...photo.dimensions);
  else im.onload=()=>setFrame(im.naturalWidth,im.naturalHeight);
  b.setAttribute('aria-label','Enlarge '+photo.name);
  im.loading='lazy';im.decoding='async';im.src=imageURL(photo.id,1000);im.alt=photo.name;
  b.append(im);figure.append(b);return figure;
 }
 async function load(at=0, destination,post,focusGroup,afterSave=false,restoring=null){
  leaveDiscard();
  const request=++serial;
  invalidateSide();sideControls=null;likelyViewerActions=null;
  matchWorkspace.right.replaceChildren();body.inert=true;tier.disabled=modePicker.disabled=true;
  modeLabel.style.display=breadth==='started'||breadth==='shoots'?'block':'none';
  const strip=breadth==='filmstrip'||batchMode();
  const unit=batchMode()?'batch':strip?'post':'group';
  heading.textContent=breadth==='pairs'?'Photo pairs':breadth==='batch'?'Batch review':strip?'Post filmstrip':breadth==='shoots'?'Suggested shoots':breadth==='started'?'Additions for my Sets':breadth==='partial'?'Finish partial Sets':'Likely groups across posts';

  prev.textContent='Previous '+unit;
  next.textContent='Next '+unit;
  browse.textContent=batchMode()?'Batches':strip?'Posts':'Groups';
  batch.hidden=breadth!=='shoots';
  find.textContent=strip?'Selected':'Find the rest';
  likelyPanel.classList.toggle('filmstrip-mode',strip);
  matchWorkspace.side(false);
  likelyPanel.setAttribute('aria-label',heading.textContent);
  status.textContent=breadth==='started'?'Checking Library Sets and Workbench drafts…':breadth==='partial'?'Looking for photos from the same post…':'Finding cross-post groups…';
  let timer;
  if(((breadth==='shoots'||strip)&&!session)||breadth==='closest'){
   const start=performance.now(),meter=el('progress'),label=el('span');
   meter.setAttribute('aria-label','Comparing unassigned photos');
   const tick=()=>{label.textContent=(breadth==='closest'?' Checking matches and outfits':' Comparing unassigned photos')+' · '+Math.floor((performance.now()-start)/1000)+'s'};
   tick();status.replaceChildren(meter,label);
   timer=setInterval(tick,1000);
  }
  try{
   const checked=restoring?.picked??choices.get(page?.key)?.selected;
   const result=await api('likely-groups',{job,session,breadth,filmstrip_post:post,focus_group:focusGroup,suggestion_mode:mode,offset:at,include_queue:queueChanged,
    ...(restoring?{restore_draft:true,draft_anchor:restoring.anchor}:{}),
    ...(destination===undefined?{}:{destination,checked_ids:[...(checked||[])]})});
   if(closed||request!==serial||job!==data?.job||scope!==data.scope)return;
   session=result.session;index=result.offset;page=result;pageRevision=data.state.revision;queueChanged=false;
   if(page.no_pairs)index=-1;
   if(breadth==='filmstrip'&&post&&page.post!==post&&page.total){
    if(afterSave)toast('No eligible runs left in that post. Showing the next available post.');
    else{index=-1;page.unavailablePost=true}
   }
   if(!page.unavailablePost&&index>=0)rememberReview(breadth,strip?page.post:page.key,false,!page.total);
   updateDraftRow=matchWorkspace.setQueue(result.queue,index,load,range,result.shoot_counts);
   if(focusGroup&&page.key!==focusGroup)toast('That group is no longer available. Review the refreshed suggestions.');
   if(page.destination_set?.id&&!data.sets.some(g=>g.id===page.destination_set.id))data.sets.push(page.destination_set);
   const saved=choices.get(page.key);
   if(destination===undefined&&saved&&saved.target!==page.destination){await load(index,saved.target);return}
   if(restoring&&page.key!==restoring.key){await load(index);return}
   const draft=breadth==='shoots'&&page.key&&!saved&&shootDraft(page.key);
   if(draft){
    const group=new Set(page.photos.map(p=>p.id));
    const same=(ids,current)=>Array.isArray(ids)&&ids.length===current.size&&new Set(ids).size===ids.length&&ids.every(id=>current.has(id));
    const valid=same(draft.group,group)&&typeof draft.target==='string'&&(!draft.anchor||typeof draft.anchor==='string')&&
     Array.isArray(draft.picked)&&draft.picked.length<=15000&&draft.picked.every(id=>typeof id==='string')&&
     (!draft.target||data.sets.some(s=>s.id===draft.target&&!s.in_purgatory));
    if(valid&&!restoring&&(draft.target!==page.destination||draft.anchor||draft.picked.some(id=>!group.has(id)))){
     await load(index,draft.target,undefined,page.key,false,draft);return;
    }
    if(valid&&draft.target===page.destination&&same(draft.members,new Set(page.destination_members||[]))&&page.draft_anchor_valid!==false){
     const blocked=new Set([...(page.draft_excluded||[]),...(page.blocked_checked||[]),...page.photos.filter(p=>p.unavailable_reason).map(p=>p.id)]);
     const selected=new Set(draft.picked.filter(id=>!blocked.has(id)));
     choices.set(page.key,{selected,target:draft.target,details:new Map(),destinationAnchor:draft.anchor,
      name:draft.name,named:typeof draft.name==='string'});
     const skipped=draft.picked.length-selected.size;
     if(skipped)toast('Restored draft. Recheck '+skipped+' photos that could no longer be verified.');
    }else{
     rememberShootDraft(page.key,null);
     toast('The group or destination changed. Review the current photos again.');
     if(restoring){await load(index);return}
    }
   }
   render();
  }catch(e){
   if(closed||request!==serial)return;
   status.textContent=e.message;
   body.replaceChildren();footer.replaceChildren(status,button('Refresh groups',()=>task(restart)));
   if(restoring)footer.append(button('Clear draft',()=>task(async()=>{
    rememberShootDraft(restoring.key,null);await load(index);
   })));
   prev.disabled=next.disabled=true;
  }finally{clearInterval(timer);if(!closed&&request===serial){body.inert=false;tier.disabled=modePicker.disabled=false}}
 }
 async function restart(){
  await refresh();
  if(data.job!==job){matchWorkspace.leave();return}
  session='';queueChanged=true;choices.clear();await load();
 }
 async function returnToStrip(post,resume){
  dirty=true;
  session='';queueChanged=true;
  if(resume)choices.set(post,{resume});else choices.delete(post);
  await refresh();
  if(!closed)await load(index,undefined,post,undefined,true);
 }
 async function analyze(){
  try{
   const started=await api('index',{job,revision:data.state.revision,for_set_matching:true});
   const progress=await followAnalysis(started,()=>!closed,p=>{
    status.textContent=p.phase+' · '+p.done+' / '+p.total;
   });
   if(closed)return;
   if(progress.phase!=='Visual analysis saved'&&!progress.phase.startsWith('All saved images already indexed')){
    throw Error(progress.phase);
   }
   await restart();
  }catch(e){status.textContent=e.message}
 }
 function render(){
  invalidateSide();sideControls=null;likelyViewerActions=null;
  body.replaceChildren();body.scrollTop=0;footer.replaceChildren(status);
  status.classList.remove('likely-error');
  prev.disabled=index<=0;next.disabled=index+1>=page.total;
  const missing=data.match_stills-data.match_analyzed;
  if(breadth==='filmstrip'||batchMode()){
   renderPostFilmstrip({body,footer,status,page,index,choices,job,scope,missing,analyze,
    leave:key=>switchList('shoots',mode,undefined,key),reload:returnToStrip,
    pairs:post=>switchList('batch',mode,post),
    lock(value){saving=value;body.inert=header.inert=tier.disabled=modePicker.disabled=value},
    current:()=>!closed&&(breadth==='filmstrip'||batchMode())&&page?.session===session});
   return;
  }
  if(missing>0){
   footer.append(button('Analyze remaining photos ('+missing+')',()=>task(analyze)));
  }
  if(data.state.undo?.likely_review||data.state.undo?.viewer_photo){
   footer.append(button('Undo last review',()=>task(async()=>{
    const pair=data.state.undo?.context==='separate-pending-shoots';
    const restore=breadth==='shoots'&&discardUndo?.revision===data.state.revision&&
     discardUndo.mode===mode&&discardUndo.key===data.state.undo?.likely_review?discardUndo:null;
    await mutate('undo');dirty=true;
    if(restore){
     discardUndo=null;session='';queueChanged=true;
     if(restore.left)choices.delete(restore.left);
     choices.set(restore.key,restore.state);
     await load(restore.index,undefined,undefined,restore.key);
     if(page.key===restore.key)suggestionsScroll(restore.scroll);
    }else if(pair){
     session='';queueChanged=true;await load(index,undefined,undefined,page.key);
    }else await restart();
   })));
  }
  if(!page.total){
   matchWorkspace.right.replaceChildren();
   status.textContent=breadth==='started'?'No pending suggestions for Library Sets or Workbench drafts in '+(mode==='outfit'?'Outfit':'Photoshoot')+' mode. Try the other suggestion mode.':breadth==='partial'?'No partial Sets with suggested photos.':breadth==='broader'?'No pending cross-post groups.':'No pending groups in this list.';
   const actions=el('div',undefined,'likely-tools');
   const empty=el('div',undefined,'review-empty');
   if(breadth==='shoots'&&data.sets.length)
    actions.append(button('Find additions for my Sets',()=>task(()=>switchList('started','photoshoot')),'primary'));
   empty.append(el('h3',breadth==='started'?'No additions for existing Sets':'No groups in this review'),
    el('p',breadth==='started'?'Try Suggested shoots to find new Sets among unassigned photos.':'Choose another review list or check the remaining photos.'));
   if(breadth!=='shoots')actions.append(button('Browse suggested shoots',()=>task(()=>switchList('shoots')),'primary'));
   if(breadth!=='partial'&&data.sets.length)actions.append(button('Check approved Sets for missing photos',()=>task(()=>switchList('partial'))));
   if(breadth==='closest')actions.append(button('Review more from post order',()=>task(()=>switchList('broader'))));
   if(breadth==='shoots')actions.append(button('Review post filmstrips',()=>task(()=>switchList('filmstrip'))),button('Review cross-post matches',()=>task(()=>switchList('closest'))));
   actions.append(button('Review unmatched photos',()=>task(async()=>{
    if(dirty){await refresh();dirty=false}
    await reviewUnmatched();
   })));
   empty.append(actions);body.append(empty);
   return;
  }
  status.textContent=(breadth==='started'?'Set ':'Group ')+(index+1)+' of '+page.total+' · '+page.photos_left+' suggested photos left';
  const suggestionsInGroup=new Set(page.photos.map(photo=>photo.id));
  for(const post of page.additions||[])for(const photo of post.photos)suggestionsInGroup.add(photo.id);
  const eligible=page.photos.filter(p=>!p.unavailable_reason).map(p=>p.id);
  const state=choices.get(page.key)||{target:page.destination,details:new Map()};
  const startEmpty=breadth==='started'||page.check_individually||state.splitting&&page.photos.length>2;
  if(!state.selected)state.selected=new Set(startEmpty?[]:eligible);
  for(const id of page.blocked_checked||[])state.selected.delete(id);
  state.known??=new Map();
  const discarding=!!state.discards;
  // A first Shift-click in Discard must never extend a previous keeper range.
  const rangeKey=discarding?'discardRangeStart':'rangeStart';
  body.classList.toggle('likely-discarding',discarding);
  if(!state.named)state.name=page.new_name;
  choices.set(page.key,state);
  const destination=el('div',undefined,'likely-destination'), label=el('label','Destination Set');
  const picker=el('select');picker.setAttribute('aria-label','Destination Set');
  picker.add(new Option('New draft Set',''));
  const candidates=new Set([page.proposed_target,...page.alternatives]);
  for(const set of data.sets.filter(s=>!s.in_purgatory).sort((a,b)=>Number(candidates.has(b.id))-Number(candidates.has(a.id))||a.name.localeCompare(b.name))){
   const note=set.id===page.proposed_target?' · suggested':candidates.has(set.id)?' · possible match':'';
   picker.add(new Option(set.name+note+(set.under_review?' · under review':''),set.id));
  }
  picker.value=state.target;
  async function chooseTarget(target,anchor){
   state.target=target;
   state.destinationAnchor=anchor;
   const scroll=browser.scrollTop;
   if(currentPage)state.postOffset=currentPage.offset;
   state.postScroll=scroll;
   await load(index,target);
  }
  picker.onchange=()=>task(()=>chooseTarget(picker.value));
  destination.append(label,picker);
  let name;
  if(!state.target){
   name=el('input');name.value=state.name;name.setAttribute('aria-label','New Set name');
   name.maxLength=250;name.oninput=()=>{state.name=name.value;state.named=true;if(state.details.has(''))state.details.get('').name=name.value};destination.append(name);
  }
  destination.append(button('Set details',()=>{
   const target=state.target, previous=state.details.get(target);
   openColors(target);
   if(!target)$('setEditName').value=state.name;
   if(previous){
    $('setEditName').value=previous.name;
    $('setColors').value=previous.colors.join(', ');
    renderCategoryChoices(previous.categories);
    $('setFavorite').checked=previous.favorite;
    if(target)$('setPurgatory').checked=previous.in_purgatory;
   }
   $('saveSetColors').textContent='Apply to group';
   applyPendingSetDetails=values=>{
    state.details.set(target,values);
    if(!target){state.named=true;state.name=values.name;name.value=values.name}
    showDestination();updateDraft();
   };
  }));
  const draftLabel=el('span',undefined,'muted');
  const defaultChecks=page.check_individually?[]:eligible.filter(id=>!page.blocked_checked?.includes(id));
  const clearDraft=button('Clear draft',()=>task(async()=>{
   rememberShootDraft(page.key,null);choices.delete(page.key);
   await load(index);
  }),'small');
  if(breadth==='shoots'&&!discarding){
   draftLabel.setAttribute('role','status');
   clearDraft.title='Reset this group’s name, destination and checks. Saved Sets stay unchanged.';
   destination.append(draftLabel,clearDraft);
   name?.addEventListener('input',updateDraft);
  }
  function updateDraft(){
   if(breadth!=='shoots'||discarding||!destination.isConnected||page.key!==groupKey||closed)return;
   const edited=state.named||state.target!==(page.proposed_target||'')||
    defaultChecks.length!==state.selected.size||defaultChecks.some(id=>!state.selected.has(id));
   draftLabel.hidden=clearDraft.hidden=!edited;
   if(edited){
    const inGroup=page.photos.filter(p=>state.selected.has(p.id)).length,extra=state.selected.size-inGroup;
    draftLabel.textContent='Draft · '+inGroup+' of '+page.photos.length+' checked'+(extra?' + '+extra+' more':'');
    draftLabel.title='Not approved. Resume restores the name, destination and checks.';
   }
   rememberShootDraft(groupKey,edited?{key:groupKey,target:state.target,name:state.named?state.name:undefined,
    anchor:state.destinationAnchor,group:page.photos.map(p=>p.id),members:page.destination_members||[],picked:[...state.selected]}:null);
   updateDraftRow?.(groupKey);
  }
  const sizeLabel=el('label','Photo size','likely-size'),size=el('input');
  size.type='range';size.min='150';size.max='420';size.step='10';
  size.value=localStorage.getItem('organizer-likely-photo-size')||'230';
  const applySize=()=>likelyPanel.style.setProperty('--photo-size',size.value+'px');
  size.oninput=applySize;
  size.onchange=()=>localStorage.setItem('organizer-likely-photo-size',size.value);
  applySize();sizeLabel.append(size);destination.append(sizeLabel);
  body.append(destination);
  const savedMembers=page.destination_members||[], savedIds=new Set(savedMembers), target=state.target;
  const updateMemberStrip=makeMemberStrip();
  function makeMemberStrip(){
   let members=[],previousChecks;
   const strip=el('details',undefined,'set-members-strip'), grid=el('div',undefined,'set-member-photos');
   const setName=data.sets.find(g=>g.id===target)?.name||'this shoot';
   const summary=el('summary');
   if(state.memberTarget!==target){state.memberTarget=target;state.memberOffset=0;state.membersCollapsed=false}
   strip.open=!state.membersCollapsed;strip.ontoggle=()=>{if(strip.isConnected)state.membersCollapsed=!strip.open};
   const paging=el('div',undefined,'row'), size=12;
   function showMembers(offset){
    state.memberOffset=offset;grid.replaceChildren();paging.replaceChildren();grid.scrollLeft=0;
    const slice=members.slice(offset,offset+size);
    for(const [index,id] of slice.entries()){
     const btn=button('',()=>task(async()=>{
      const loaded=await api('selection-images',{job,scope,ids:slice});
      if(!strip.isConnected)return;
      const photo=loaded.images.find(p=>p.id===id);
      if(!photo){toast('This Set photo is no longer available.');return}
      for(const item of loaded.images)item.savedMember=savedIds.has(item.id);
      preview(photo,loaded.images,'',target,setName,true);
     }));
     const pending=!savedIds.has(id);
     btn.classList.toggle('pending-member',pending);
     btn.setAttribute('aria-label','Enlarge '+(pending?'pending ':'')+'photo '+(offset+index+1)+' in '+setName);
     if(pending)btn.title='Pending approval';
     const img=el('img');img.alt='';img.src=imageURL(id,240);img.loading='lazy';
     btn.dataset.memberId=id;btn.append(img);grid.append(btn);
    }
    if(members.length>size){
     const prev=button('Previous photos',()=>showMembers(offset-size),'small'),next=button('Next photos',()=>showMembers(offset+size),'small');
     prev.disabled=offset===0;next.disabled=offset+size>=members.length;
     paging.append(prev,el('small',(offset+1)+'–'+(offset+slice.length)+' of '+members.length),next);
    }
   }
   strip.append(summary,grid,paging);body.append(strip);
   return ()=>{
    const pending=[...state.selected].filter(id=>!savedIds.has(id)).reverse();
    const signature=JSON.stringify(pending);
    if(signature===previousChecks)return;
    if(previousChecks!==undefined)state.memberOffset=0;
    previousChecks=signature;members=[...pending,...savedMembers];
    strip.hidden=!members.length;
    summary.textContent=(target?'Already in '+setName:'This shoot')+' ('+savedMembers.length+' saved)';
    if(pending.length)summary.append(el('span',' · '+pending.length+' pending','pending-count'));
    showMembers(Math.max(0,Math.min(state.memberOffset||0,Math.floor((members.length-1)/size)*size)));
   };
  }
  const shootReview=breadth==='shoots';
  const hint=discarding&&shootReview?'Check only photos to discard. Your other selections stay in place.':
   discarding?'Check photos in either pane to send to Discard. You can restore them from Discarded.':
   state.splitting||page.remaining_group?'Check one shoot at a time. After saving, the remaining photos stay here.':
   'Check the photos that belong to this shoot. Your selection is saved when you approve.';
  if(discarding&&shootReview){
   const note=el('p',hint,'likely-discard-note');note.tabIndex=-1;body.append(note);
  }else if(discarding||state.splitting||page.remaining_group)body.append(el('p',hint,'muted'));
  const suggestions=el('section',undefined,'likely-suggestions');
  const conflicts=page.outfit_check?.conflicts||[];
  if(conflicts.length&&!discarding){
   const zones=new Set(conflicts.flatMap(c=>c.regions));
   const area=zones.size===2?'upper and lower garments':zones.has('upper')?'upper garments':'lower garments';
   const warning=el('p','Possible outfit change. The colors of the '+area+' differ across posts. Check each shoot before saving.');
   warning.setAttribute('role','note');suggestions.append(warning);
  }else if(page.outfit_warning&&!discarding){
   const warning=el('p','Possible outfit change. Check one outfit at a time. Photos with layers removed can stay together.');
   warning.setAttribute('role','note');suggestions.append(warning);
  }else if(page.check_individually&&!discarding){
   body.append(el('p','Possible mixed shoots. The setting varies or the post has gaps. Check the photos that belong together.'));
  }else if(page.outfit_check?.available===false&&!discarding){
   suggestions.append(el('p','Outfit comparison unavailable. Check clothing across posts.','muted'));
  }else if(page.outfit_check?.comparable===false&&!discarding){
   suggestions.append(el('p','Too few clear clothing views to compare across posts. Check the photos together.','muted'));
  }

  const nav=el('div',undefined,'likely-review-nav');nav.setAttribute('role','navigation');nav.setAttribute('aria-label','Group review views');body.append(nav);
  const comparison=el('div',undefined,'likely-comparison');
  comparison.append(suggestions);body.append(comparison);
  const suggestionTools=el('div',undefined,'likely-tools');
  suggestionTools.append(el('h3',page.remaining_group?'Remaining photos':'Suggested photos'));
  if(shootReview&&!discarding&&page.source_posts?.length){
   suggestionTools.append(button('Post filmstrip',()=>task(()=>switchList('filmstrip',mode,page.source_posts[0].id))));
  }
  if(!discarding){
   const sources=new Set(page.photos.map(p=>p.source_key).filter(Boolean));
   const byPost=breadth==='closest'&&!page.proposed_target&&(sources.size>2||page.check_individually);
   for(const post of byPost?sources:[]){
    const ids=page.photos.filter(p=>p.source_key===post&&!p.unavailable_reason).map(p=>p.id);
    if(ids.length<2)continue;
    const label=page.photos.find(p=>p.source_key===post).source_label||'this post';
    const choose=button('Only '+label+' ('+ids.length+')',()=>{
     state.selected.clear();for(const id of ids)state.selected.add(id);updateSelection();
    });
    choose.title='Select just the suggested photos from '+label;
    suggestionTools.append(choose);
   }
   const split=button('Split group',()=>task(async()=>{
    state.selected.clear();state.splitting=true;await chooseTarget('');
   }));
   split.title='Start with an empty selection and save each shoot separately.';
   if(page.photos.length>1&&!state.splitting)suggestionTools.append(split);
   suggestionTools.append(button('Select suggested',()=>{for(const id of eligible)state.selected.add(id);updateSelection()}),
    button('Clear selection',()=>{state.selected.clear();updateSelection()}));
  }
  suggestions.append(suggestionTools);
  const proposed=el('div',undefined,'likely-photos');
  suggestions.append(proposed);
  for(const photo of page.photos){
   const figure=photoChoice(photo,page.photos);
   if(page.source_posts?.some(post=>post.id===photo.source_key)){
    const label=photo.source_label||'Source post';
    const link=button(label,()=>openPost(photo.source_key,photo.id),'small likely-source');
    link.title='View post '+label;link.setAttribute('aria-label',link.title);figure.append(link);
   }else if(photo.source_label)figure.append(el('small',photo.source_label));
   proposed.append(figure);
  }
  if(state.target){
   const refTools=el('div',undefined,'likely-tools');
   if(!discarding)refTools.append(button('Use a separate Set',()=>task(async()=>{
    state.separateFrom=state.target;
    if(!state.named&&page.separate_name){state.name=page.separate_name;state.named=true}
    await chooseTarget('');
    const field=body.querySelector('[aria-label="New Set name"]');field?.focus();field?.select();
   })));
   suggestions.append(refTools);
  }
  function photoChoice(photo,list,source='',compact=false){
   state.known.set(photo.id,{...state.known.get(photo.id),...photo});
   const figure=photoFigure(photo,list,source,state.target,state.name), check=el('input');
   if(compact||photo.suggested||suggestionsInGroup.has(photo.id)){
    figure.classList.add('shoot-suggestion');
    figure.querySelector('.likely-enlarge').setAttribute('aria-description','Suggested photo');
   }
   const selected=discarding?state.discards:state.selected;
   check.type='checkbox';check.value=photo.id;check.checked=selected.has(photo.id);check.disabled=!discarding&&!!photo.unavailable_reason;
   const caption=el('label');caption.append(check);
   if(compact){
    caption.title=photo.unavailable_reason||(discarding?'Mark for discard':'Include photo');
   }else{
    const text=el('span',(photo.suggested?'Suggested · ':'')+(photo.source_position?'#'+photo.source_position+' · ':'')+(photo.display_name||photo.name));
    text.title=photo.display_name||photo.name;caption.append(text);
   }
   check.setAttribute('aria-label',(discarding?'Discard ':'Include ')+photo.name);
   let rangeClick=false;
   check.onclick=event=>{rangeClick=event.shiftKey};
   check.onchange=()=>{
    const start=list.findIndex(p=>p.id===state[rangeKey]),end=list.indexOf(photo);
    const range=rangeClick&&start>=0&&!photo.check_outfit
     ?list.slice(Math.min(start,end),Math.max(start,end)+1).filter(p=>!p.check_outfit):[photo];
    for(const item of range)if(discarding||!item.unavailable_reason){if(check.checked)selected.add(item.id);else selected.delete(item.id)}
    state[rangeKey]=photo.id;rangeClick=false;
    updateSelection();
   };
   const foot=el('div',undefined,'match-card-tools');
   const pin=button('◎',()=>sideControls?.reference(photo.id),'small quiet match-reference');pin.dataset.photo=photo.id;
   pin.setAttribute('aria-label','Use '+photo.name+' for suggestions');pin.title='Use this photo for suggestions';
   pin.setAttribute('aria-pressed',String(state.reference===photo.id));foot.append(caption,pin);figure.append(foot);
   if(compact){
    if(source){
     const viewPost=button('',()=>openPost(source,photo.id,photo.source_label),'small quiet likely-source');
     viewPost.title='View post';viewPost.setAttribute('aria-label','View post');
     viewPost.innerHTML='<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
     foot.insertBefore(viewPost,pin);
    }
   }
   if(!compact&&photo.reason)figure.append(el('small',photo.reason,'muted'));
   if(photo.set_names?.length){
    figure.classList.add('assigned');
    const band=el('div',undefined,'likely-membership');
    const targets=discarding?[]:Object.entries(photo.destination_sets||{});
    for(const name of photo.set_names){
     const memberships=targets.filter(([,label])=>label===name);
     if(!memberships.length)band.append(el('span','In '+name));
     for(const [id] of memberships){
      if(id===state.target){band.append(el('span','In '+name+' · Destination'));continue}
      const choose=button('In '+name,()=>task(()=>chooseTarget(id,photo.id)));
      choose.title='Use '+name+' as destination';band.append(choose);
     }
    }
    figure.prepend(band);
   }else if(!compact&&photo.unavailable_reason)figure.append(el('small',photo.unavailable_reason,'unavailable'));
   return figure;
  }
  const additions=el('section',undefined,'likely-additions'), batches=[], selectButtons=[];
  additions.setAttribute('aria-label','Possible additions');
  const additionCount=(page.additions||[]).reduce((n,p)=>n+p.photos.length,0);
  if(additionCount){
   comparison.append(additions);
   additions.append(el('h3','Possible additions'),el('small',discarding?'Check photos to discard.':'Check any photos to include when you approve.','muted'));
   for(const post of page.additions){
    const postHeading=el('div',undefined,'likely-tools');
    postHeading.append(el('h4',post.label));
    if(post.post)postHeading.append(button('View post',()=>openPost(post.post,post.photos[0].id),'small'));
    additions.append(postHeading);
    const start=batches.length;
    let batch;
    for(const p of post.photos){
     const reason=p.check_outfit?'Check outfit · '+p.reason:p.reason;
     if(!batch||batch.photos.length===12||(post.post&&batch.last+1!==p.source_position)||batch.reason!==reason){
      const strip=el('div',undefined,'likely-strip'),bar=el('div',undefined,'likely-tools'),grid=el('div',undefined,'likely-photos');
      batch={photos:[],reason,grid};batches.push(batch);
      const current=batch;
      current.note=el('span');bar.append(current.note);
      if(!discarding&&!p.check_outfit){
       current.toggle=selectPhotos(current.photos,post.label);
       bar.append(current.toggle);
      }
      strip.append(bar,grid);additions.append(strip);
     }
     batch.photos.push(p);batch.last=p.source_position;
     batch.grid.append(photoChoice(p,post.photos,post.post));
    }
    if(!discarding&&batches.length-start>1&&post.photos.length>3&&!post.photos.some(p=>p.check_outfit))
     postHeading.append(selectPhotos(post.photos,post.label,true));
   }
  }
  function selectPhotos(photos,label,wholePost=false){
   const control=button('',()=>{
    const remove=photos.every(p=>state.selected.has(p.id));
    for(const p of photos){if(remove)state.selected.delete(p.id);else state.selected.add(p.id)}
    updateSelection();
   },'small');
   selectButtons.push({control,photos,label,wholePost});return control;
  }
  const browser=el('details',undefined,'likely-post-browser'), postPicker=el('select');
  const controls=el('div',undefined,'likely-post-controls'), postStatus=el('span'), extraGrid=el('div',undefined,'likely-photos');
  const groupKey=page.key, basePosts=page.source_posts||[];
  function matchingOptions(related){
   const options=new Map();
   for(const p of [...basePosts,...(state.extraPosts||[]),...related])options.set(p.id,{...options.get(p.id),...p});
   return [...options.values()];
  }
  let posts=matchingOptions(state.shootPosts||[]);
  let request=0, displayed='', currentPage=null, selectableIds=null;
  postPicker.setAttribute('aria-label','Matching post');
  for(const post of posts)postPicker.add(new Option(post.label,post.id));
  if(!posts.some(p=>p.id===state.post))state.post=page.photos.find(p=>posts.some(post=>post.id===p.source_key))?.source_key||posts[0]?.id;
  postPicker.value=state.post||'';
  const back=button('Previous photos',()=>showPost(currentPage.offset-currentPage.limit),'small');
  const more=button('Next photos',()=>showPost(currentPage.offset+currentPage.limit),'small');
  const finish=button('Finish this shoot',()=>{
   const source=postPicker.value;
   const photo=currentPage?.photos.find(item=>item.id===currentPage.focus_id)||
    page.photos.find(item=>item.source_key===source);
   if(photo)openFinishShoot({focusId:photo.id,sourcePost:source,target:state.target,name:state.name});
  },'small primary');
  const similar=button('Group similar images',()=>{
   state.postOrder=state.postOrder==='similar'?'original':'similar';
   showPost(undefined,state.anchor);
  },'small');
  similar.title='Toggle between visual grouping and original post order.';
  const bulkSelect=button('Select entire post',()=>{
   const remove=selectableIds.every(id=>state.selected.has(id));
   for(const id of selectableIds){
    if(remove)state.selected.delete(id);else state.selected.add(id);
   }
   updateSelection();
  },'small');
  bulkSelect.title='Select available photos across all pages. Choose a Set on an assigned photo to add only the checked photos to it.';
  const merge=button('Merge into one Set…',()=>task(mergePost),'small likely-post-merge-button');
  merge.title='Combine the whole open post and checked photos with their existing Sets.';
  const columnsLabel=el('label','Photos per row','likely-post-columns');
  const columns=el('input'), columnCount=el('output');
  columns.type='range';columns.min='0';columns.max='8';columns.step='1';
  columns.setAttribute('aria-label','Matching post photos per row');
  columns.title='Auto follows Photo size. Choose 1 to 8 for a fixed number per row.';
  columns.value=localStorage.getItem('organizer-likely-post-columns')||'0';
  function applyColumns(){
   const count=columns.valueAsNumber;
   extraGrid.classList.toggle('fixed-columns',count>0);
   extraGrid.style.setProperty('--post-columns',String(count||1));
   columnCount.textContent=count?String(count):'Auto';
   columns.setAttribute('aria-valuetext',count?String(count)+' per row':'Auto');
  }
  columns.oninput=applyColumns;
  columns.onchange=()=>localStorage.setItem('organizer-likely-post-columns',columns.value);
  applyColumns();columnsLabel.append(columns,columnCount);
  const postTools=el('details',undefined,'match-post-tools'), toolsList=el('div');
  postTools.append(el('summary','Post tools'),toolsList);toolsList.append(similar,bulkSelect,merge,columnsLabel,finish);
  postTools.addEventListener('click',e=>{if(e.target.closest('button'))postTools.open=false});
  postTools.onkeydown=e=>{if(e.key==='Escape'){postTools.open=false;postTools.querySelector('summary').focus()}};
  postTools.onfocusout=e=>{if(e.relatedTarget&&!postTools.contains(e.relatedTarget))postTools.open=false};
  comparison.onpointerdown=e=>{if(!postTools.contains(e.target))postTools.open=false};
  const nextPost=button('Next post',()=>{
   const next=(postPicker.selectedIndex+1)%posts.length;postPicker.selectedIndex=next;postPicker.onchange();
  },'small');
  nextPost.hidden=posts.length<2;
  const filter=hideAssignedControl(()=>{
   if(currentPage){
    const top=controls.getBoundingClientRect().bottom;
    const first=[...extraGrid.querySelectorAll('figure')].find(f=>f.getBoundingClientRect().bottom>top);
    state.anchor=first?.querySelector('input')?.value||currentPage.photos[0]?.id;
    state.preservePosition=!!state.anchor;state.postOffset=undefined;delete state.postScroll;
   }
   render();
  });
  postStatus.setAttribute('role','status');controls.append(postPicker,nextPost,postTools,postStatus,back,more);
  if(discarding){bulkSelect.hidden=true;merge.hidden=true}
  browser.append(el('summary','Browse matching posts'),controls,extraGrid);
  comparison.append(browser);
  async function showPost(at,focusId){
   const source=postPicker.value, serial=++request;
   if(source!==displayed)selectableIds=null;
   state.post=source;state.postOffset=at;displayed=source;
   browser.scrollTop=0;
   currentPage=null;finish.disabled=merge.disabled=bulkSelect.disabled=back.disabled=more.disabled=true;
   similar.setAttribute('aria-pressed',String(state.postOrder==='similar'));
   extraGrid.replaceChildren();postStatus.textContent='Loading photos…';
   try{
    const result=await api('likely-groups',{job,session,key:groupKey,source_post:source,destination:state.target,
     post_context:true,hide_assigned:hideAssigned,preserve_position:!!state.preservePosition,focus_id:focusId,post_offset:at,post_order:state.postOrder||'original',include_selectable:selectableIds===null});
    if(serial!==request||!browser.isConnected||closed)return;
    if(result.selectable_ids)selectableIds=result.selectable_ids;
    delete state.preservePosition;currentPage=result;state.postOffset=at===undefined?undefined:result.offset;
    state.visited??=new Set();state.visited.add(source);
    for(const option of postPicker.options){
     const post=posts.find(p=>p.id===option.value);
     option.textContent=postLabel(post);
    }
    back.hidden=more.hidden=result.total<=result.limit;
    postStatus.textContent=result.total?'Page '+(1+Math.floor(result.offset/result.limit))+' of '+Math.ceil(result.total/result.limit)+' · '+(result.offset+1)+'–'+(result.offset+result.photos.length)+' of '+result.total+' photos':'No photos in this post.';
    if(result.total)postStatus.textContent+=' · '+(state.postOrder==='similar'?'Grouped by similarity':'Original post order');
    if(result.hidden_assigned)postStatus.textContent+=' · '+result.hidden_assigned+' hidden in Sets';
    if(posts.length>1)nextPost.title=state.visited.size+' of '+posts.length+' matching posts viewed';
    if(at===undefined&&focusId&&result.focus_id!==focusId&&!result.hidden_assigned)postStatus.textContent+=' · Requested photo unavailable';
    else if(at===undefined&&result.total&&!result.focus_id)postStatus.textContent+=' · No visible match in this post';
    if(at===undefined)state.anchor=result.focus_id;
    back.disabled=!result.offset;more.disabled=result.offset+result.limit>=result.total;
    finish.disabled=!result.focus_id&&!page.photos.some(photo=>photo.source_key===source);
    for(const photo of result.photos){
     const figure=photoChoice(photo,result.photos,source);extraGrid.append(figure);
     if(photo.id!==result.focus_id)continue;
     figure.classList.add('located');figure.tabIndex=-1;
     postStatus.textContent+=' · Located #'+photo.source_position;
     requestAnimationFrame(()=>{
      if(serial!==request||!browser.open||!figure.isConnected||closed)return;
      const frame=browser.getBoundingClientRect(), tile=figure.getBoundingClientRect(), tools=controls.offsetHeight;
      if(tile.top<frame.top+tools||tile.bottom>frame.bottom)
       browser.scrollTop+=tile.top-frame.top-tools-Math.max(0,(frame.height-tools-tile.height)/2);
      figure.focus({preventScroll:true});
     });
    }
    if(state.postScroll!=null){browser.scrollTop=state.postScroll;delete state.postScroll}
    updateSelection();
   }catch(error){if(serial===request&&browser.isConnected){postStatus.textContent=error.message;displayed='';extraGrid.append(button('Retry',()=>showPost(at,focusId)))}}
  }
  function openPost(source,focusId,label){
   if(!posts.some(p=>p.id===source)){
    const p={id:source,label:label||source};posts.push(p);(state.extraPosts??=[]).push(p);postPicker.add(new Option(p.label,source));
   }
   nextPost.hidden=posts.length<2;viewButtons.get('posts').textContent='Matching posts ('+posts.length+')';
   matchWorkspace.side(false);
   state.postOrder='original';delete state.postScroll;delete state.postOffset;state.anchor=focusId;
   postPicker.value=source;setPane('posts');
   showPost(undefined,focusId);
   postPicker.focus({preventScroll:true});
  }
  browser.ontoggle=()=>{
   state.browsing=browser.open;
   if(browser.open&&state.pane!=='posts')setPane('posts');
   if(browser.open&&!displayed)showPost(state.postOffset,state.anchor);
   if(!browser.open){request++;displayed=''}
  };
  postPicker.onchange=()=>{
   state.postOrder='original';
   const source=postPicker.value;
   showPost(undefined,posts.find(p=>p.id===source)?.anchor_id);
   updatePosts(state.shootPosts||[]);
  };
  function postLabel(post){
   return (state.visited?.has(post.id)?'✓ ':'')+post.label+(post.viewing?' · currently open':'');
  }
  function updatePosts(related){
   state.shootPosts=related;
   const current=postPicker.value, next=matchingOptions(related);
   // Keep the post being inspected open until the reviewer navigates away.
   if(current&&browser.open&&!next.some(p=>p.id===current)){
    const viewing=posts.find(p=>p.id===current);
    if(viewing)next.push({...viewing,viewing:true});
   }
   posts=next;
   postPicker.replaceChildren(...posts.map(p=>new Option(postLabel(p),p.id)));
   if(posts.some(p=>p.id===current))postPicker.value=current;
   nextPost.hidden=posts.length<2;
   const tab=viewButtons.get('posts');
   tab.hidden=!posts.length;tab.textContent='Matching posts ('+posts.length+')';
  }
  const viewButtons=new Map();
  function viewButton(key,label){
   const control=button(label,()=>{setPane(key);body.scrollTop=0},'small');
   viewButtons.set(key,control);nav.append(control);
  }
  viewButton('posts','Matching posts ('+posts.length+')');
  viewButtons.get('posts').hidden=!posts.length;
  viewButton('group','Group ('+page.photos.length+')');
  if(additionCount)viewButton('additions','Possible additions ('+additionCount+')');
  const checkedPane=el('section',undefined,'likely-checked'), checkedGrid=el('div',undefined,'likely-photos');
  checkedPane.append(checkedGrid);comparison.append(checkedPane);
  viewButton('checked','Checked ('+state.selected.size+')');
  nav.append(filter);
  const checkedPages=el('div',undefined,'likely-tools');checkedPane.prepend(checkedPages);
  let checkedRequest=0;
  async function drawChecked(){
   const serial=++checkedRequest;
   if(state.pane!=='checked')return;
   const ids=[...(discarding?state.discards:state.selected)];
   state.checkedOffset=Math.min(state.checkedOffset||0,Math.floor(Math.max(0,ids.length-1)/60)*60);
   const at=state.checkedOffset, slice=ids.slice(at,at+60);
   checkedPages.replaceChildren();
   if(ids.length>60){
    for(const [label,to] of [['Previous checked',at-60],['Next checked',at+60]]){
     const b=button(label,()=>{state.checkedOffset=to;drawChecked();checkedPane.scrollTop=0},'small');
     b.disabled=to<0||to>=ids.length;checkedPages.append(b);
    }
    checkedPages.append(el('span',(at+1)+'–'+(at+slice.length)+' of '+ids.length));
   }
   const missing=slice.filter(id=>!state.known.has(id));
   if(missing.length){
    checkedGrid.replaceChildren(el('p','Loading checked photos…','muted'));
    try{
     const result=await api('selection-images',{job,scope,ids:missing});
     if(serial!==checkedRequest||!checkedGrid.isConnected)return;
     for(const photo of result.images)if(!state.known.has(photo.id))state.known.set(photo.id,photo);
    }catch(error){
     if(serial===checkedRequest&&checkedGrid.isConnected)checkedGrid.replaceChildren(el('p',error.message),button('Retry',drawChecked));
     return;
    }
   }
   const photos=slice.map(id=>state.known.get(id)).filter(Boolean);
   checkedGrid.replaceChildren(...photos.map(p=>photoChoice(p,photos,p.source_key)));
   if(!ids.length)checkedGrid.append(el('p','No photos checked.','muted'));
   if(photos.length<slice.length)checkedGrid.append(el('p','Some checked photos are no longer available. Refresh groups to update this review.','muted'));
  }
  function setPane(key){
   if(!viewButtons.has(key))key='group';
   if(browser.open&&key!=='posts'&&currentPage){state.postScroll=browser.scrollTop;state.postOffset=currentPage.offset}
   state.pane=key;comparison.dataset.pane=key;
   if(shootReview&&!discarding)(key==='group'?suggestionTools:secondary).append(discard);
   for(const [value,control] of viewButtons)control.setAttribute('aria-pressed',String(value===key));
   browser.open=key==='posts';drawChecked();
  }
  function runDecision(action,hold=false,join=null){
   if(busy){if(!saving)status.textContent='Workbench is finishing the previous action. Try again in a moment.';return}
   return task(()=>decide(action,hold,join));
  }
  const dismiss=button('Dismiss group',()=>runDecision('dismiss_likely'));
  const finishingAdditions=breadth==='started'&&state.target===page.proposed_target&&!state.splitting&&!state.separateFrom;
  const approve=button('Approve group',()=>runDecision(finishingAdditions&&!state.selected.size?'dismiss_likely':'approve_likely'),'primary');
  if(finishingAdditions)approve.title='Finish this Set and skip its unchecked suggestions. New suggestions can appear later.';
  const hold=button('Approve and hold for review',()=>runDecision('approve_likely',true));
  hold.title='Save the checked photos to this Set under review.';
  function suggestionsScroll(top){
   const grid=body.querySelector('.likely-suggestions');
   if(grid)grid.scrollTop=top;
  }
  function discardMode(on){
   if(currentPage){state.postOffset=currentPage.offset;state.postScroll=browser.scrollTop}
   const scroll=body.scrollTop, within=suggestions.scrollTop;
   delete state.discardRangeStart;
   if(on)state.discards=new Set();else delete state.discards;
   render();body.scrollTop=scroll;suggestionsScroll(within);
   if(shootReview){
    const focus=likelyPanel.querySelector(on?'.likely-discard-note':'.likely-discard');
    (focus?.getClientRects().length?focus:footer.querySelector('.likely-more-actions'))?.focus({preventScroll:true});
   }
  }
  const discard=button('Discard photos…',()=>discardMode(true));
  if(shootReview){
   discard.classList.add('likely-discard');
   discard.title='Start a separate, empty selection for Discard';
  }
  const cancelDiscard=button('Cancel discard',()=>discardMode(false));
  const sendDiscard=button('Send to Discard',()=>runDecision('discard_likely'),'primary');
  if(discarding)footer.append(cancelDiscard,sendDiscard);
  else{
   if(!finishingAdditions)footer.append(dismiss);
   footer.append(discard,hold,approve);
  }
  const primary=discarding?sendDiscard:approve, secondary=el('div',undefined,'likely-secondary-actions');
  for(const control of [...footer.querySelectorAll('button')]){
   if(control!==primary&&!(shootReview&&control===cancelDiscard))secondary.append(control);
  }
  const moreActions=button('More actions',()=>moreActions.setAttribute('aria-expanded',String(moreActions.getAttribute('aria-expanded')!=='true')),'small likely-more-actions');
  const firstAction=shootReview&&discarding?cancelDiscard:primary;
  moreActions.setAttribute('aria-expanded','false');footer.insertBefore(moreActions,firstAction);footer.insertBefore(secondary,firstAction);
  setPane(state.pane||(!shootReview&&posts.length&&!page.pair&&!page.visual_only&&!page.check_individually?'posts':'group'));
  function showDestination(){
   if(discarding)return;
   const label=state.details.get(state.target)?.name||data.sets.find(g=>g.id===state.target)?.name||state.name;
   primary.dataset.destination=label||'New Set';primary.setAttribute('aria-description','Destination Set: '+primary.dataset.destination);
  }
  showDestination();name?.addEventListener('input',showDestination);
  footer.onkeydown=event=>{
   if(event.key==='Escape'&&moreActions.getAttribute('aria-expanded')==='true'){
    event.preventDefault();event.stopPropagation();moreActions.setAttribute('aria-expanded','false');moreActions.focus();
   }
  };
  function updateSelection(){
   updateDraft();
   updateMemberStrip();
   for(const check of [...comparison.querySelectorAll('input[type=checkbox]'),...matchWorkspace.right.querySelectorAll('.match-photo input[type=checkbox]')])check.checked=!check.disabled&&(discarding?state.discards:state.selected).has(check.value);
   bulkSelect.disabled=!currentPage||!selectableIds?.length;
   merge.disabled=!currentPage||hideAssigned;
   if(hideAssigned)merge.title='Show photos already in Sets to merge the whole post.';
   const allInPost=selectableIds?.length&&selectableIds.every(id=>state.selected.has(id));
   bulkSelect.textContent=allInPost?'Deselect entire post':'Select entire post';
   const count=state.selected.size;
   viewButtons.get('checked').textContent='Checked ('+(discarding?state.discards.size:count)+')';drawChecked();sideControls?.schedule();
   for(const batch of batches){
    const first=batch.photos[0].source_position;
    batch.note.textContent=first==null?batch.reason:'#'+first+(first===batch.last?'':'–'+batch.last)+' · '+batch.reason;
   }
   for(const {control,photos,label,wholePost} of selectButtons){
    const all=photos.every(p=>state.selected.has(p.id));
    control.textContent=(all?'Uncheck ':'Select ')+(wholePost?'all ':'')+photos.length+(wholePost?' additions':'');
    const range=wholePost||photos[0].source_position==null?'':' from #'+photos[0].source_position+'–'+photos[photos.length-1].source_position;
    control.setAttribute('aria-label',control.textContent+range+' in '+label);
   }
   const entireGroup=count===page.photos.length&&page.photos.every(photo=>state.selected.has(photo.id));
   approve.textContent=(entireGroup?'Approve group (':'Approve selected (')+count+')';
   hold.disabled=approve.disabled=count<(state.target?1:2);
   if(finishingAdditions){
    approve.textContent=count?'Add '+count+' and finish':'Finish review';
    approve.disabled=false;
   }
   if(state.splitting)approve.textContent='Save Set ('+count+')';
   approve.setAttribute('aria-label',approve.textContent);
   sendDiscard.textContent='Send to Discard ('+(state.discards?.size||0)+')';
   sendDiscard.disabled=!state.discards?.size;
  }
  function canJoin(fragment){
   const other=choices.get(fragment.join_key||fragment.key);
   if(shootDraft(fragment.join_key||fragment.key))return false;
   return !discarding&&!state.splitting&&!state.separateFrom&&!state.target&&!state.reference&&
    (!state.showAll||fragment.browse)&&page.key===groupKey&&state.selected.size===page.photos.length&&
    page.photos.every(p=>state.selected.has(p.id))&&
    (!other||(!other.named&&!other.target&&!other.splitting&&!other.separateFrom&&!other.discards&&
     other.selected?.size===fragment.ids.length&&fragment.ids.every(id=>other.selected.has(id))));
  }
  sideControls=groupRelatedPanel({request:{job,scope,session,key:groupKey},state,updatePosts,current:()=>!closed&&comparison.isConnected,
   separate:part=>{if(canJoin(part))runDecision('separate_likely',false,part)},
   canJoin,join:fragment=>{if(canJoin(fragment))runDecision('approve_likely',false,fragment)},
   checkFragment:discarding||state.splitting?null:photos=>{
    for(const photo of photos)state.selected.add(photo.id);
    updateSelection();
   },
   tile:(photo,list)=>photoChoice(photo,list,photo.source_key,true),preview:(p,list)=>photoFigure(p,list,'',state.target,state.name),useSet:chooseTarget,openPost});
  invalidateSide=sideControls.dispose;
  likelyViewerActions={state,choose:id=>{
   const p=state.known.get(id);if(!p||(!discarding&&p.unavailable_reason))return;
   const set=discarding?state.discards:state.selected;if(set.has(id))set.delete(id);else set.add(id);updateSelection();
  },pin:id=>sideControls.reference(id),discarding,session,key:groupKey,
  async changed(result){
   dirty=true;pageRevision=data.state.revision;
   const left=result.viewer_remaining;
   if(!left)return;
   for(const saved of choices.values())for(const id of left.consumed){
    saved.selected?.delete(id);saved.discards?.delete(id);
    if(saved.reference===id)saved.reference='';
    if(saved.destinationAnchor===id)delete saved.destinationAnchor;
   }
   choices.delete(groupKey);
   if(left.key){
    if(currentPage){state.postOffset=currentPage.offset;state.postScroll=browser.scrollTop}
    choices.set(left.key,state);
   }
   queueChanged=true;
   const bodyTop=body.scrollTop,sidePosition=sideControls?.position();
   await load(left.offset??index);
   if(left.key){
    body.scrollTop=bodyTop;
    if(sidePosition)sideControls?.restoreScroll(sidePosition);
   }
  }};
  updateSelection();
  const explanation=el('details'),cal=page.training;
  explanation.append(el('summary','How suggestions are ranked'));
  const wording=breadth==='started'?(mode==='outfit'?'These suggestions use clothing similarity across all sources. Post order and scene scores do not affect the ranking.':'These suggestions use clothing, scene details and shared posts across Library Sets and Workbench drafts.'):breadth==='partial'?'Suggestions come from a single post with photos already in the same Set. Each suggested photo has at least two visual matches in that Set.':cal.adapted?'Workbench tuned outfit and setting weights using confirmed Sets. On '+cal.held_out_sets+
   ' separate Sets, the first cross-post reference matched the shoot '+Math.round(100*cal.baseline)+'% before tuning and '+
   Math.round(100*cal.candidate)+'% after tuning, averaged per Set.':'Workbench is using the standard outfit and setting weights. It checks possible adjustments using confirmed Sets from different posts.';
  const how=breadth==='shoots'?'Photoshoot compares clothing, surroundings and the original upload order. A different outfit starts a new Set. Removed layers can stay together. Compare group shows strong matches and other photos to check individually. Check all selects a matching group for editing. When both groups recommend every photo in the other, Approve both saves them as one new Set.':wording;
  explanation.append(el('p',how));if(page.source_reason)explanation.append(el('p',page.source_reason));suggestions.append(explanation);
  async function mergePost(){
   const serial=request, payload={session,key:groupKey,source_post:postPicker.value,ids:[...state.selected],
    target:state.target,name:state.name,set_details:state.details.get(state.target)};
   try{
    const plan=await api('post-merge-preview',{job,...payload});
    if(closed||!browser.isConnected||serial!==request)return;
    if(state.target!==payload.target||state.name!==payload.name||state.selected.size!==payload.ids.length||
       !payload.ids.every(id=>state.selected.has(id))){
     toast('Your selection changed. Open Merge into one Set again.');return;
    }
    const hold=await confirmMatchingPostMerge(plan);
    if(hold===null)return;
    await mutate('merge_likely_post',{...payload,stamp:plan.stamp,hold_for_review:hold});
    dirty=true;queueChanged=true;choices.delete(groupKey);
    for(const [key,saved] of choices){
     if(saved.target&&!data.sets.some(g=>g.id===saved.target&&!g.in_purgatory))choices.delete(key);
    }
    if(closed){await refreshPost();return}
    await load(index);toast('Merged into '+plan.name+' · '+plan.count+' photos');
   }catch(e){
    if(closed)return;
    postStatus.textContent=e.message;
    if(!footer.querySelector('[data-reload]')){
     const reload=button('Refresh groups',()=>task(restart));reload.dataset.reload='1';footer.prepend(reload);
    }
   }
  }
  async function decide(action,holdForReview=false,join=null){
   if(saving)return;
   if(join&&!canJoin(join))return;
   const keepApart=action==='separate_likely';
   const ids=join?[...page.photos.map(p=>p.id),...join.ids]:[...(discarding?state.discards:state.selected)];
   const key=page.key, target=state.target;
   const name=state.details.get(target)?.name||data.sets.find(g=>g.id===target)?.name||state.name;
   saving=true;body.inert=header.inert=true;
   const buttons=[...footer.querySelectorAll('button:not(:disabled)')];for(const b of buttons)b.disabled=true;
   status.classList.remove('likely-error');
   status.textContent=discarding?'Sending photos to Discard…':action==='dismiss_likely'?(finishingAdditions?'Finishing Set review…':'Dismissing group…'):'Saving '+ids.length+' photos to '+name+'…';
   try{
    if(keepApart){
     const position=sideControls?.position();
     status.textContent='Keeping groups separate…';
     await mutate(action,{session,key,other_key:join.key});
     dirty=true;
     if(!closed){
      await load(index);
      if(position)sideControls?.restoreScroll(position);
      status.prepend(document.createTextNode('Kept groups separate · '));
     }
     return;
    }
    const result=await mutate(action,{session,key,ids,target,join_key:join?.join_key,name:state.name,set_details:state.details.get(target),
     finish_additions:finishingAdditions,hold_for_review:holdForReview,keep_remaining:true,separate:!!(state.splitting||state.separateFrom),separate_from:state.separateFrom,
     destination_anchor:state.destinationAnchor,
     retain_ids:discarding?[...state.selected].filter(i=>!state.discards.has(i)):undefined});
    if(!result)return;
    dirty=true;queueChanged=true;choices.delete(key);
    if(join)choices.delete(join.join_key);
    const left=result.likely_result?.remaining_key;
    if(shootReview&&discarding){
     const {discards,...before}=state;
     discardUndo={key,left,index,mode,revision:data.state.revision,scroll:suggestions.scrollTop,
      state:{...before,selected:new Set(state.selected),details:new Map(state.details)}};
    }
    if(left){
     if(discarding){
      state.selected=new Set(result.likely_result.retained_ids);
      if(ids.includes(state.destinationAnchor))delete state.destinationAnchor;
      if(ids.includes(state.reference))delete state.reference;
      delete state.discards;
      if(currentPage){state.postOffset=currentPage.offset;state.postScroll=browser.scrollTop}
      choices.set(left,state);
     }else{
      choices.set(left,{selected:null,target:breadth==='started'?state.target:'',details:new Map(),splitting:state.splitting,
       post:state.post,postOrder:state.postOrder,browsing:state.browsing,postOffset:currentPage?.offset});
     }
    }
    if(closed){await refreshPost();return}
    await load(result.likely_result?.offset??index);
    if(shootReview&&discarding&&left&&page.key===left)suggestionsScroll(discardUndo.scroll);
    const message=discarding?'Sent '+ids.length+' to Discard':action==='dismiss_likely'?(finishingAdditions?'Set review finished':'Group dismissed'):'Saved '+ids.length+' to '+(result.likely_result?.saved_name||name);
    status.prepend(document.createTextNode(message+' · '));
   }catch(e){
    if(closed)return;
    status.classList.add('likely-error');
    status.textContent='Could not '+(keepApart?'separate groups':discarding?'discard photos':action==='dismiss_likely'?'dismiss group':'approve group')+'. '+e.message;
    if(!footer.querySelector('[data-reload]')){
     const reload=button('Refresh groups',()=>task(restart));reload.dataset.reload='1';footer.prepend(reload);
    }
   }finally{saving=false;body.inert=header.inert=false;for(const b of buttons)b.disabled=false}
  }
 }
 await load(index,undefined,focusPost,resumeKey);
}
