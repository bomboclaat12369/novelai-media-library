// Durable workflow controls. This file extends the existing organizer functions.
const upNextButton=button('★ Up next · 0',()=>task(()=>open('up_next','up_next')));
upNextButton.id='upNext';$('unsorted').before(upNextButton);
const laterButton=button('Later · 0',()=>{tab='posts';$('filter').value='deferred';limit=80;renderList();scheduleSession()});
laterButton.id='laterQueue';upNextButton.after(laterButton);
const returnButton=button('Return to queue',()=>task(async()=>{await mutate('post',{id:currentId,status:'pending'});workflowControls();toast('Post returned to the active queue.')}));
returnButton.id='returnToQueue';$('defer').after(returnButton);
const viewerStar=button('☆ Up next',()=>task(()=>togglePin(viewerIds[viewerAt])));
viewerStar.id='viewerStar';$('viewerReference').before(viewerStar);

function workflowControls(){
 if(!data)return;
 for(const id of ['postsTab','setsTab'])$(id).disabled=busy&&matchWorkspace.active;
 for(const b of document.querySelectorAll('#matchingTools button:not([data-match-stop])')){
  if(busy&&!b.disabled){b.disabled=true;b.dataset.matchBusy='1'}
  else if(!busy&&b.dataset.matchBusy){b.disabled=false;delete b.dataset.matchBusy}
 }
 matchWorkspace.setBusy(busy);
 upNextButton.textContent='★ Up next · '+(data.up_next||[]).length;
 laterButton.textContent='Later · '+(data.later_count||0);
 returnButton.classList.toggle('hidden',currentKind!=='post'||data.posts.find(p=>p.id===currentId)?.status!=='deferred');
 returnButton.disabled=busy;
 document.querySelectorAll('[data-star]').forEach(b=>{
  const pinned=(data.up_next||[]).includes(b.dataset.star);
  b.textContent=pinned?'★':'☆';b.setAttribute('aria-pressed',String(pinned));
  b.title=pinned?'Remove from Up next':'Save to Up next';b.setAttribute('aria-label',b.title);b.disabled=busy;
 });
 const id=viewerIds[viewerAt],i=images.get(id);
 viewerStar.disabled=busy||!i||i.quarantined||i.discarded;
 viewerStar.textContent=(data.up_next||[]).includes(id)?'★ Saved for next':'☆ Up next';
}
async function togglePin(id){
 await mutate('pin',{id,pinned:!(data.up_next||[]).includes(id)});
 if(currentKind==='up_next')await open('up_next','up_next',offset,false);
 workflowControls();
}
const workflowCard=card;
card=function(i,suggestion=false){
 const c=workflowCard(i,suggestion);
 if(!i.quarantined&&!i.discarded){
  const star=button((data?.up_next||[]).includes(i.id)?'★':'☆',()=>task(()=>togglePin(i.id)),'small quiet');
  star.dataset.star=i.id;star.title='Save to Up next';star.setAttribute('aria-label','Save to Up next');
  c.querySelector('footer').prepend(star);
  if(currentKind==='up_next'&&!suggestion){
   c.querySelector('footer').append(button('Start here',()=>task(async()=>{
    await saveDraft();const source=i.sources.find(s=>data.posts.some(p=>p.id===s));
    if(source)await open('post',source,0,true,i.id);
    else toast('Source post unavailable; this image can still guide suggestions.');
    if(suggestionReference!==i.id)await pinSuggestion(i.id);
   }),'small'));
  }
 }
 return c;
};
const workflowCount=renderCounts;renderCounts=function(){workflowCount();workflowControls()};
const workflowControl=controls;controls=function(){workflowControl();workflowControls()};
const workflowViewer=drawViewer;drawViewer=function(){workflowViewer();workflowControls()};
mark=async function(status){
 const old=currentId;await mutate('post',{id:old,status});
 const next=filtered().find(p=>p.id!==old&&p.status==='pending');
 if(next)await open('post',next.id);
 else toast(status==='deferred'?'Saved in Later. All active posts in this view are finished.':'Post updated.');
 workflowControls();
};

const applyDrafts=button('Import to library',()=>task(previewTransfer),'primary');
applyDrafts.id='applyDrafts';$('export').before(applyDrafts);
const transferDialog=el('dialog');transferDialog.id='transferDialog';
transferDialog.style.cssText='width:min(740px,94vw);height:auto;max-height:88vh;overflow:auto;padding:24px';
document.body.append(transferDialog);
let transferIncludeSets=true,transferIncludeIndividuals=true,transferReconcileOnly=false,transferOwner='';
function transferScope(){
 const scope=el('div',undefined,'row');
 const choices=transferReconcileOnly?[]:[
  ['Include individual images',transferIncludeIndividuals,v=>transferIncludeIndividuals=v],
  ['Include saved Set drafts',transferIncludeSets,v=>transferIncludeSets=v],
 ];
 if(transferReconcileOnly||data.sets.some(g=>g.saved&&g.under_review)){
  choices.push(['Only update review status for previously imported Sets',transferReconcileOnly,v=>transferReconcileOnly=v]);
 }
 for(const [labelText,value,change] of choices){
  const label=el('label'),input=el('input');
  input.type='checkbox';input.checked=value;
  input.onchange=()=>task(async()=>{change(input.checked);await previewTransfer({keepScope:true})});
  label.append(input,document.createTextNode(' '+labelText));scope.append(label);
 }
 return scope;
}
// Keep a stopped preview's picks only within this import dialog. Only submit
// IDs in the live preview, even after the transfer scope has changed.
const oldPicks=new Set();
async function previewTransfer(options={}){
 await saveDraft();
 if(!options.keepScope){
  oldPicks.clear();
  transferIncludeIndividuals=true;
  transferIncludeSets=!(data.individuals||[]).length||data.sets.some(g=>g.saved);
  transferReconcileOnly=false;
  transferOwner='';
 }
 transferDialog.oncancel=null;
 transferDialog.replaceChildren(el('h2','Import to library'),el('p','Preparing import preview…'),button('Close',()=>transferDialog.close()));
 if(!transferDialog.open)transferDialog.showModal();
 if(!transferReconcileOnly&&!transferIncludeSets&&!transferIncludeIndividuals){
  transferDialog.replaceChildren(el('h2','Import to library'),transferScope(),el('p','Choose what to include in the preview.'),button('Close',()=>transferDialog.close()));
  return;
 }
 let result;
 try{result=await api('transfer-preview',{job:data.job,revision:data.state.revision,
  include_sets:transferReconcileOnly||transferIncludeSets,include_individuals:!transferReconcileOnly&&transferIncludeIndividuals,
  review_set_reconcile_only:transferReconcileOnly,character_id:transferOwner,check_pending:true});}
 catch(error){if(transferDialog.open)transferDialog.replaceChildren(el('h2','Import preview could not load'),transferScope(),el('p',error.message,'error'),button('Retry preview',()=>task(()=>previewTransfer({keepScope:true})),'primary'),button('Close',()=>transferDialog.close()));return;}
 if(!transferDialog.open)return;
 if(result.choose_character){
  transferDialog.replaceChildren(el('h2','Choose the destination girl'),transferScope());
  for(const c of result.choose_character)transferDialog.append(button(c.name,()=>task(async()=>{transferOwner=c.id;await previewTransfer({keepScope:true});})));
  transferDialog.append(button('Cancel',()=>transferDialog.close()));if(!transferDialog.open)transferDialog.showModal();return;
 }
 await showTransfer(result);
}
function oldPhotoPicker(parent,group,ids,picks,queued){
 const row=el('div',undefined,'row'),label=el('label'),all=el('input'),status=el('span'),buttons=[];
 const details=el('details'),summary=el('summary','Choose photos'),grid=el('div');
 all.type='checkbox';all.setAttribute('aria-label','Exclude Set from references · '+group.name);
 label.append(all,document.createTextNode(' Exclude from references'),status);
 details.append(summary,grid);summary.style.cursor='pointer';
 row.append(label,details);parent.append(row);
 row.style.cssText='display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;margin:-6px 0 12px';
 details.style.cssText='flex:1;min-width:160px';
 grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fill,minmax(94px,1fr));gap:8px;margin:8px 0';
 const marked=id=>picks.has(id)||queued.has(id);
 function paint(){
  const n=ids.filter(marked).length;
  status.textContent=' · '+n+' / '+ids.length;
  all.checked=n===ids.length;all.indeterminate=n>0&&!all.checked;
  all.disabled=ids.every(id=>queued.has(id));
  buttons.forEach((input,i)=>{input.checked=marked(ids[i]);input.parentNode.style.borderColor=input.checked?'#e6c68b':'#414650'});
 }
 all.onchange=()=>{for(const id of ids)if(!queued.has(id))all.checked?picks.add(id):picks.delete(id);paint()};
 details.ontoggle=()=>{
  if(!details.open||buttons.length)return;
  for(const [i,id] of ids.entries()){
   const tile=el('label'),img=el('img'),input=el('input');
   input.type='checkbox';input.disabled=queued.has(id);
   input.setAttribute('aria-label',group.name+' · Exclude photo '+(i+1));
   input.onchange=()=>{input.checked?picks.add(id):picks.delete(id);paint()};
   img.alt='';img.loading='lazy';img.src=imageURL(id,240);
   img.style.cssText='display:block;width:100%;height:112px;object-fit:contain;margin-bottom:5px';
   tile.style.cssText='border:2px solid;border-radius:8px;padding:5px;text-align:center;cursor:pointer';
   tile.append(img,input,document.createTextNode(input.disabled?'Excluded':'Exclude'));grid.append(tile);buttons.push(input);
  }
  paint();
 };
 paint();
}
async function showTransfer(plan){
 const imageCount=amount=>amount+' individual '+(amount===1?'image':'images');
 const setCount=(amount,label='Set')=>amount+' '+label+(amount===1?'':'s');
 const status=el('p'),copyMeter=el('progress');
 status.setAttribute('role','status');
 copyMeter.style.cssText='width:100%;accent-color:#89dcbd';
 if(plan.recovered)return showReceipt(plan.recovered,true);
 const individuals=plan.individuals||[];
 const unchanged=plan.sets.filter(g=>g.action==='unchanged').length,readySets=plan.sets.length-unchanged;
 const reconcile=plan.sets.filter(g=>g.action==='reconcile').length;
 const held=plan.sets.filter(g=>g.under_review&&!['unchanged','reconcile'].includes(g.action)).length;
 const regular=readySets-reconcile-held;
 const queued=(data.individuals||[]).length;
 const summary=transferReconcileOnly?[reconcile?setCount(reconcile)+' to move to Sets under review':'No previously imported Sets need a review status update']:[
  transferIncludeIndividuals?imageCount(individuals.length)+' queued':imageCount(queued)+' excluded',
  transferIncludeSets?regular+' regular Set '+(regular===1?'change':'changes'):'Saved Set drafts excluded',
  ...(held?[setCount(held)+' to send to Sets under review']:[]),
  ...(reconcile?[setCount(reconcile)+' to move to Sets under review']:[]),
  ...(unchanged?[setCount(unchanged)+' up to date']:[]),
  plan.imports.length+(plan.imports.length===1?' new file':' new files'),plan.existing_count+' already imported or queued',
 ];
 transferDialog.replaceChildren(el('h2','Import to library'),el('p',summary.join(' · ')+'.'),transferScope());
 const list=el('div');list.style.cssText='max-height:40vh;overflow:auto';
 // A filename is not a clip identity. Only link a reference to a member of
 // the exact Set in this preview. Other Companion versions keep plain text.
 const flags=Array.isArray(plan.frame_issues)?plan.frame_issues.filter(f=>f&&typeof f.message==='string'&&
  (f.can_skip?(plan.review_warnings||[]):plan.issues).includes(f.message)):[];
 const described=new Set(flags.map(f=>f.message));
 const previewScope=data.scope,revision=data.state.revision;
 if(flags.length){
  const cards=el('div');
  cards.style.cssText='max-height:24vh;overflow:auto;overflow-wrap:anywhere';
  const title=el('strong',flags.length===1?'Check a video reference':'Check '+flags.length+' video references');
  const repeat=button('Preview again',()=>task(()=>previewTransfer({keepScope:true})));
  const heading=el('div',undefined,'row');heading.append(title,repeat);
  transferDialog.append(heading,cards);
  for(const f of flags){
   const row=el('div',undefined,'row'),label=el('p',f.message,f.can_skip?'muted':'error');
   label.style.cssText='flex:1;min-width:150px;margin:6px 0';
   row.append(label);cards.append(row);
   const draft=data.sets.find(g=>g.id===f.set_id&&g.members.includes(f.id));
   if(!draft||!plan.sets.some(g=>g.id===draft.id)||!/^video:[a-f0-9]{64}$/.test(f.id))continue;
   const review=button('Review video',()=>task(async()=>{
    if(!review.isConnected||!transferDialog.open||data.scope!==previewScope||data.state.revision!==revision)return;
    const queue=await api('videos');
    const clip=queue.videos.find(v=>v.reference_id===f.id);
    if(!transferDialog.open||!review.isConnected)return;
    if(!clip){label.textContent=f.message+' Video unavailable. Check the source and preview again.';return}
    await openVideoQueue({clip,id:f.id,message:f.message,revision,saved:async()=>{
     await refresh(true);
     if(transferDialog.open&&review.isConnected)await task(()=>previewTransfer({keepScope:true}));
    }});
   }));
   review.setAttribute('aria-label','Review video · '+f.message);
   row.append(review);
  }
  transferDialog.scrollTop=0;
 }
 const queuedOld=new Set(individuals.filter(i=>i.options.reference_old).map(i=>i.id));
 const availableOld=new Set(plan.sets.flatMap(g=>g.reference_photos||[]));
 if(availableOld.size||queuedOld.size)list.append(el('p','Excluded photos stay in the Library. This flag applies only to character references. Unchecked photos keep any existing flags.','muted'));
 if(queuedOld.size)list.append(el('p',queuedOld.size+' queued for reference exclusion'));
 for(const g of plan.sets){
  const action={reconcile:'Move to Sets under review',unchanged:'Up to date',promote:'Promote to regular Set'}[g.action]||
   (g.action==='create'?'Create':'Update')+(g.under_review?' under review':' regular Set');
  list.append(el('p',g.name+' — '+action+' · '+g.count+(g.count===1?' item':' items')));
  if(g.reference_photos?.length)oldPhotoPicker(list,g,g.reference_photos,oldPicks,queuedOld);
 }
 const names={main:'Main',categories:'Selected categories',review:'Review first',purgatory:'Purgatory'};
 for(const destination of Object.keys(names)){
  const rows=individuals.filter(i=>i.options.destination===destination);if(rows.length)list.append(el('p',names[destination]+' · '+rows.length+' images'));
 }
 const pending=individuals.filter(i=>i.status==='already_in_review').length;
 if(pending)list.append(el('p',pending+' already in Rapid Review. Their saved review choices will be kept.','muted'));
 if(individuals.some(i=>i.status==='existing'&&['review','purgatory'].includes(i.options.destination)))list.append(el('p','Images already in the library keep their placement; Review/Purgatory stages new images only.','muted'));
 for(const c of plan.conflicts)list.append(el('p',c.name+': move from '+c.from.join(', ')+' to '+c.to,'muted'));
 for(const warning of plan.review_warnings||[])if(!described.has(warning))list.append(el('p',warning,'muted'));
 for(const issue of plan.issues)if(!described.has(issue))list.prepend(el('p',issue,'error'));
 const description=transferReconcileOnly?'Updates review status for the listed Library Sets. New Sets and individual imports are excluded.':
  'Copies originals without resizing. Exact existing images are reused. Ratings, framing and existing metadata stay attached. Changes are applied together after the final check.';
 transferDialog.append(list,el('p',description,'muted'));
 const cancel=button('Cancel',()=>transferDialog.close()),stop=button('Stop after current file',()=>{stopping=true;stop.disabled=true;status.textContent='Stopping after the current file…'});let stopping=false;
 copyMeter.hidden=true;copyMeter.dataset.job='import';copyMeter.setAttribute('aria-label','Import progress');
 const retry=button('Preview again',()=>task(()=>previewTransfer({keepScope:true})),'primary');
 let request;
 const confirmed=result=>Number.isInteger(result?.sets)&&(!plan.receipt_instance||
    (result.owner===plan.character_id&&typeof result.receipt_id==='string'&&result.receipt_id.length===32));
 const check=button('Check receipt',()=>task(()=>checkReceipt()),'primary');
 stop.hidden=true;retry.hidden=true;check.hidden=true;
 transferDialog.oncancel=event=>{if(applying){event.preventDefault();stopping=true;stop.disabled=true;}};let applying=false;
 const skipVideo=Array.isArray(plan.frame_issues)&&plan.frame_issues.some(f=>f?.can_skip===true);
 const moveBlocked=!!plan.protected_auto_conflicts||skipVideo;
 async function apply(mode){
  if(applying||plan.issues.length||(mode==='move'&&moveBlocked))return;
  let result,failed;
  applying=true;stopping=false;for(const control of transferDialog.querySelectorAll('button,input'))control.disabled=true;
  stop.hidden=false;stop.disabled=false;copyMeter.hidden=false;copyMeter.removeAttribute('value');
  try{
   for(let n=0;n<plan.imports.length;n++){
    if(stopping)break;
    copyMeter.max=plan.imports.length;copyMeter.value=n;
    status.textContent='Copying '+(n+1)+' / '+plan.imports.length+' · '+plan.imports[n].name;
    await api('transfer-import',{job:data.job,token:plan.token,id:plan.imports[n].id});
   }
   if(stopping){status.textContent='Stopped. Your queue and copied originals are saved.';cancel.disabled=false;retry.hidden=false;retry.disabled=false;return;}
   stop.disabled=true;copyMeter.removeAttribute('value');status.textContent='Checking and applying imports…';
   const old_photos=[...oldPicks].filter(id=>availableOld.has(id)&&!queuedOld.has(id));
   request={job:data.job,revision:data.state.revision,token:plan.token,conflicts:mode,...(old_photos.length?{old_photos}:{})};
   result=await api('transfer-apply',request);
   if(!confirmed(result))throw Error('The Library did not confirm the import.');
  }catch(e){
   if(!request){status.textContent=e.message+' Preview again to resume safely.';cancel.disabled=false;retry.hidden=false;retry.disabled=false;return;}
   failed=e;
  }finally{applying=false;stop.disabled=true;copyMeter.hidden=true;}
  if(failed)return checkReceipt(failed.message);
  await showReceipt(result);
 }
 async function checkReceipt(reason=''){
  applying=true;check.disabled=retry.disabled=cancel.disabled=true;stop.hidden=true;copyMeter.hidden=false;
  status.textContent='Checking the saved import receipt…';
  let result;
  try{
   result=(await api('transfer-receipt',request))?.receipt;
   if(!confirmed(result))throw Error('No matching receipt was available.');
  }catch(error){
   status.textContent=[reason,error.message,'Import unconfirmed. Check the Library before applying again.'].filter(Boolean).join(' ');
   check.hidden=retry.hidden=false;check.disabled=retry.disabled=cancel.disabled=false;
   return;
  }finally{applying=false;copyMeter.hidden=true;}
  await showReceipt(result,true);
 }
 async function showReceipt(result,recovered=false){
   const outcomes=Object.values(result.individuals||{}),review=outcomes.filter(i=>i.destination==='review').length;
   const moved=result.reconciled_sets||0,sent=(result.review_sets||0)-moved;
   const messages=[];
   if(result.sets)messages.push(setCount(result.sets,'regular Set')+' applied.');
   if(result.marked_old)messages.push(imageCount(result.marked_old)+' excluded from references.');
   if(sent>0)messages.push(setCount(sent)+' sent to Sets under review.');
   if(moved)messages.push(setCount(moved)+' moved to Sets under review.');
   if(outcomes.length)messages.push(imageCount(outcomes.length)+' processed.');
   if(result.unchanged_sets)messages.push(setCount(result.unchanged_sets)+' already up to date.');
   if(result.skipped?.length){
    const noun=result.skipped.some(id=>String(id).startsWith('video:'))?'item':'photo';
    messages.push(result.skipped.length+' conflicting '+noun+(result.skipped.length===1?'':'s')+' skipped.');
   }
   if(!messages.length)messages.push('No import changes were needed.');
   transferDialog.replaceChildren(el('h2','Import complete'),...messages.map(message=>el('p',message)));
   if(recovered)transferDialog.append(el('p','Confirmed from the saved receipt. No files were sent again.'));
   if(review)transferDialog.append(el('p',review+(review===1?' image is':' images are')+' in the library’s persistent Rapid Review queue. Select this girl in the library and choose Resume Rapid Review for crops, categories, favorites, flags and individual or bulk decisions.'));
   if(result.library_url){const link=el('a','Open Media Library');link.href=result.library_url;link.target='_blank';link.rel='noopener';transferDialog.append(link);}
   if(result.receipt_id&&result.media_ids?.length)transferDialog.append(el('p','Choose Filters → Latest import to review these items.'));
   const retryRefresh=button('Retry refresh',()=>task(refreshView),'primary');
   copyMeter.dataset.job='refresh';
   copyMeter.setAttribute('aria-label','Refreshing Workbench');
   transferDialog.append(el('p','Original source files remain in place. A checkpoint was created before applying changes.','muted'),status,copyMeter,retryRefresh,button('Close',()=>transferDialog.close()));
   transferDialog.scrollTop=0;
   await refreshView();

   async function refreshView(){
    retryRefresh.hidden=true;copyMeter.hidden=false;
    const start=performance.now(),elapsed=el('span');
    elapsed.setAttribute('aria-hidden','true');
    status.replaceChildren('Refreshing Workbench…',elapsed);
    const timer=setInterval(()=>{elapsed.textContent=' · '+duration(Math.floor((performance.now()-start)/1000))+' elapsed'},1000);
    try{
     await refresh();if(view)await open(currentKind,currentId,offset,false);
     status.remove();
    }catch(error){
     status.textContent='Your import is saved. Workbench could not refresh. '+error.message;
     retryRefresh.hidden=false;
     if(!transferDialog.open)transferDialog.showModal();
     retryRefresh.focus();
    }finally{clearInterval(timer);copyMeter.hidden=true;}
   }
 }
 if(skipVideo)transferDialog.append(el('p','To move memberships, review the video and preview again. Skipping conflicts includes videos and keeps their existing Set memberships.'));
 else if(plan.protected_auto_conflicts)transferDialog.append(el('p','Some automatically matched photos already belong to another Library Set. Skip conflicting images to keep their existing memberships.'));
 const confirm=button(transferReconcileOnly?'Apply review status changes':plan.conflicts.length?'Apply and move memberships':'Apply changes',()=>task(()=>apply('move')),'primary');
 confirm.disabled=moveBlocked||!!plan.issues.length||(!readySets&&!individuals.length);
 transferDialog.append(status,copyMeter,confirm,stop,check,retry);
 if(plan.conflicts.length){const skip=button('Skip conflicting set images',()=>task(()=>apply('skip')));skip.disabled=!!plan.issues.length;transferDialog.append(skip)}
 transferDialog.append(cancel);if(!transferDialog.open)transferDialog.showModal();
}

const videoQueueButton=button('Video set matching',()=>task(openVideoQueue));
$('export').before(videoQueueButton);
// Automatic and manual frame review share the same queue in video-matches.js.

const checkpointButton=button('Checkpoints',()=>task(openCheckpoints));$('export').before(checkpointButton);
const diagnosticButton=button('Diagnostics',()=>task(async()=>{
 const report=await api('diagnostics');const a=el('a'),url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));a.href=url;a.download='media-project-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}));$('export').before(diagnosticButton);
async function openCheckpoints(){
 await saveDraft();const dialog=el('dialog');dialog.style.cssText='width:min(720px,94vw);height:auto;max-height:88vh;overflow:auto;padding:24px';
 const status=el('p'),list=el('div'),include=el('input'),label=el('label');include.type='checkbox';label.append(include,document.createTextNode(' Include original media and source files (can be large)'));
 status.setAttribute('role','status');
 const exclusions=result=>result.source_exclusions>0?' Earlier source paths unavailable when saved: '+result.source_exclusions+'.':'';
 function warnMissing(parent,record){
  const count=record.missing_file_count;
  if(!Number.isSafeInteger(count)||count<=0)return;
  const message=count===1?'1 Library file was missing at capture.':count+' Library files were missing at capture.';
  const warning=el('strong',message+' Choose Preview restore before relying on this checkpoint.','error');
  warning.style.display='block';
  parent.append(warning);
 }
 async function checkpoint(path,body,message){
  status.textContent=message;
  try{const result=await api(path,body);status.textContent='';return result}
  catch(error){status.textContent=error.message;throw error}
 }
 const create=button('Create complete checkpoint',()=>task(async()=>{
  create.disabled=true;
  try{
   const result=await checkpoint('checkpoint-create',{include_media:include.checked},'Saving Library, Battles, organizer and duplicate history…');
   status.textContent='Saved checkpoint '+result.id+'.'+exclusions(result);
   warnMissing(status,result);await reload();
  }finally{create.disabled=false}
 }),'primary');
 async function reload(){const data=await api('checkpoints');list.replaceChildren();for(const item of data.checkpoints){const row=el('div');row.className='row';row.append(el('span',item.at+' · '+item.label),button('Preview restore',()=>task(async()=>{
  const plan=await checkpoint('checkpoint-preview',{id:item.id},'Checking Library and Workbench files…');
  const missing=[...plan.missing_files,...plan.companion.missing_media];
  const changed=[...plan.changed_files,...(plan.companion.changed_media||[])];
  const needsUpdate=plan.companion.restore_protocol!==1;
  list.replaceChildren(el('h3','Restore preview'),el('p','Library: '+plan.companion.current.media+' → '+plan.companion.restore.media+' items; '+plan.companion.current.sets+' → '+plan.companion.restore.sets+' sets.'),el('p','Restores battle history, all organizer collections, stars, deferred posts, and duplicate decisions. A recovery checkpoint is made first.'));
  if(plan.source_exclusions)list.append(el('p',exclusions(plan)));
  if(needsUpdate)list.append(el('p','Update the Media Library companion before restoring both apps.','error'));
  if(missing.length||changed.length){
   list.append(el('p','Restore blocked. '+missing.length+' missing, '+changed.length+' changed. Recover the original files and preview again.','error'));
   for(const name of changed.slice(0,15))list.append(el('p','Changed: '+name,'error'));
   for(const name of missing.slice(0,15))list.append(el('p','Missing: '+name,'error'));
  }
  const confirm=button('Restore this checkpoint',()=>task(async()=>{
   confirm.disabled=true;
   await checkpoint('checkpoint-restore',{id:item.id,token:plan.token},'Restoring both apps…');
   dialog.close();location.reload();
  }),'primary');
  confirm.disabled=needsUpdate||!!(missing.length||changed.length);
  list.append(confirm,button('Back',()=>task(reload)));
 })));warnMissing(row.firstElementChild,item);list.append(row)}}
 dialog.append(el('h2','Complete project checkpoints'),el('p','Includes library metadata, cards, battle history, and Workbench databases. Original media is optional.'),label,create,status,list,button('Close',()=>dialog.close()));
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});document.body.append(dialog);dialog.showModal();await reload();
}

const missingFilesButton=button('Missing files',()=>window.naiOpenMissingFiles({host:document.body,request:(action,body)=>api('missing-'+action,body)}));$('export').before(missingFilesButton);

const matchOptions=el('section');
matchOptions.setAttribute('aria-label','Matching tools');
matchWorkspace.tools.append(matchOptions);
const autoSetsButton=button('Auto-match Sets',()=>task(()=>matchWorkspace.active?matchWorkspace.browse():openAutoSets()));
autoSetsButton.id='autoSets';
autoSetsButton.setAttribute('aria-pressed','false');
$('setsTab').after(autoSetsButton);
const startedSetsButton=button('Additions for my Sets',()=>task(()=>openAutoSets('started')),'small quiet');
startedSetsButton.id='startedSetAdditions';$('unsorted').before(startedSetsButton);

async function reviewUnmatched(){
 matchWorkspace.leave();
 await open('unmatched','unmatched');
}

const postStripButton=button('Review post filmstrip',()=>task(()=>openAutoSets('filmstrip',currentId)));
$('postEvidence').prepend(postStripButton);
const postControls=evidenceControls;
evidenceControls=function(){
 postControls();
 const mixed=$('ignorePostEvidence').checked;
 postStripButton.disabled=busy||mixed;
 postStripButton.title=mixed?'This post is excluded from grouping.':'Review adjacent shoots in original order';
};
async function openAutoSets(start,focusPost,matchCleared=false){
 if(!data?.job){toast('Choose a collection first.');return}
 matchWorkspace.enter();
 const sourceJob=data.job;
 const missing=data.match_stills-data.match_analyzed;
 const resume=start==='resume'?reviewBookmark():null;
 if(start==='resume')start=undefined;
 const firstPass=!start&&!resume&&!data.sets.length;
 start??=resume?.list||(pendingMatchedSets().length?'matched':!data.sets.length?'shoots':'started');
 const status=el('p');
 status.setAttribute('role','status');
 const actions=el('div',undefined,'row');actions.style.flexWrap='wrap';
 const likelyGroups=button('Review likely groups',()=>task(()=>openLikelyGroups('closest')));
 const splits=button('Review split Sets',()=>task(()=>openSplitReview()));
 const history=button('Match history',()=>task(()=>openManualBrowser(null,true)));
 const heldSets=button('Sets under review',()=>{
  matchWorkspace.leave();$('search').value='';$('setsTab').click();
  $('setFilter').value='under_review';$('setFilter').dispatchEvent(new Event('change',{bubbles:true}));
 });
 let token=null,closed=false;
 matchWorkspace.onToolsClose(()=>{closed=true;if(token)api('cancel-matching',{match_token:token}).catch(()=>{})});
 const close=button('Back to Workbench',()=>matchWorkspace.leave());
 close.dataset.matchStop='1';
 const holdLabel=el('label'),holdNew=el('input');holdNew.type='checkbox';
 holdLabel.append(holdNew,document.createTextNode(' Keep new auto-matched Sets under review'));
 const meter=el('progress');meter.dataset.job='match';meter.hidden=true;
 meter.setAttribute('aria-label','Matching photos');meter.style.cssText='width:100%;accent-color:#89dcbd';
 function stage(p={}){
  meter.hidden=false;
  if(p.total>0){meter.max=p.total;meter.value=p.done||0}else meter.removeAttribute('value');
 }
 matchOptions.replaceChildren(holdLabel,status,meter,actions);
 status.textContent=missing?data.match_analyzed+' photos have saved analysis. '+missing+' still need analysis.':'Visual analysis ready. Match photos makes high-confidence assignments. Suggestion mode only changes manual review.';
 async function run(analyze,intake){
  const revision=data.state.revision;
  holdNew.disabled=true;stage();matchWorkspace.tools.open=true;
  actions.replaceChildren(close);
  if(intake)intake.append(status,meter,close);
  try{
   await saveDraft();
   if(!matchWorkspace.active||closed)return;
   if(analyze){
    const started=await api('index',{job:sourceJob,revision,for_set_matching:true});
    const progress=await followAnalysis(started,()=>matchWorkspace.active&&!closed,p=>{
     stage(p);status.textContent=p.phase+(p.total?' · '+(p.done||0)+' / '+p.total:'…');
    });
    if(!matchWorkspace.active||closed)return;
    if(progress.phase!=='Visual analysis saved'&&!progress.phase.startsWith('All saved images already indexed')){
     throw Error(progress.phase+' Reopen Auto-match Sets to use the finished analysis.');
    }
   }
   if(!matchWorkspace.active||closed)return;
   stage();status.textContent='Comparing saved analysis…';
   let progress=await api('prepare-matches',{job:sourceJob,revision});
   token=progress.token;
   if(!matchWorkspace.active||closed){await api('cancel-matching',{match_token:token});return}
   close.textContent='Stop';
   close.title='Stop this comparison in every Workbench tab using it.';
   while(progress.running&&matchWorkspace.active&&!closed){
    stage(progress);status.textContent=progress.phase+(progress.total?' · '+progress.done+' / '+progress.total+' groups':'…');
    await new Promise(resolve=>setTimeout(resolve,600));
    if(!matchWorkspace.active||closed)return;
    progress=await api('match-progress?token_id='+encodeURIComponent(token));
   }
   if(!matchWorkspace.active||closed)return;
   if(progress.error)throw Error(progress.error);
   const matchToken=token;token=null;close.textContent='Back to Workbench';close.title='';
   stage();status.textContent='Saving draft matches…';
   const result=await api('auto_sets',{job:sourceJob,revision,match_token:matchToken,hold_for_review:holdNew.checked});
   const counts=result.auto_result;
   const position=captureSession();
   await refresh();
   if(view){await open(currentKind,currentId,offset,false);await related();await restoreScroll(position);scheduleSession()}
   if(!matchWorkspace.active||closed)return;
   matchWorkspace.tools.open=true;
   status.textContent='Automatic matches · '+counts.new_members+' photos in '+counts.created_sets+' new '+(counts.created_sets===1?'Set':'Sets')+' · '+
    counts.added_members+' added to '+counts.extended_sets+' existing '+(counts.extended_sets===1?'Set':'Sets')+' · '+counts.remaining+' unmatched. The review list shows separate suggestions.';
   const matches=button('Review matched photos',()=>task(()=>openMatchReview('latest')),'primary');
   matches.disabled=!data.sets.some(g=>g.auto_members?.length);
   const review=button('Review unmatched photos',()=>task(reviewUnmatched));
   review.disabled=!counts.remaining;
   if(counts.held_fragments)status.textContent+=' '+counts.held_fragments+' possible split '+(counts.held_fragments===1?'group is':'groups are')+' waiting in Review split Sets.';
   actions.replaceChildren(matches,splits,likelyGroups,history,review,close);
   if(data.sets.some(g=>g.under_review))close.before(heldSets);
   workflowControls();
   meter.hidden=true;
   if(counts.new_members||counts.added_members)await openMatchReview('latest');
   else await openLikelyGroups('shoots');
  }catch(error){token=null;close.textContent='Back to Workbench';close.title='';status.textContent=error.message;actions.replaceChildren(close)}
  finally{meter.hidden=true}
 }
 if(missing)actions.append(button('Analyze and match',()=>task(()=>run(true)),'primary'));
 if(data.match_analyzed)actions.append(button(missing?'Match analyzed photos':'Match photos',()=>task(()=>run(false)),missing?'small':'primary'));
 if(data.sets.some(g=>g.auto_members?.length))actions.append(button('Review matched photos',()=>task(()=>openMatchReview('all'))));
 if(data.match_stills)actions.append(likelyGroups);
 if(data.sets.length)actions.append(splits);
 actions.append(history);
 if(data.sets.some(g=>g.under_review))actions.append(heldSets);
 actions.append(button('Review unmatched photos',()=>task(reviewUnmatched)),close);
 matchWorkspace.tools.open=firstPass||!data.match_analyzed;workflowControls();
 if(matchCleared&&firstPass&&data.match_stills){
  const panel=el('section',undefined,'match-intake');
  panel.append(el('h2','Finding draft Sets'));
  matchWorkspace.mount(panel);
  matchWorkspace.tools.hidden=true;
  try{await run(missing>0,panel)}
  finally{
   matchWorkspace.tools.hidden=false;
   actions.before(status,meter);
   if(panel.isConnected){
    panel.replaceChildren(el('h2','Matching paused'),el('p',status.textContent),
     button('Reopen Auto-match Sets',()=>task(async()=>{matchWorkspace.leave();await refresh();await openAutoSets()})));
   }
  }
  return;
 }
 if(firstPass&&data.match_analyzed&&!missing)
  status.textContent=data.match_analyzed.toLocaleString()+' photos analyzed. Choose Match photos to create draft Sets.';
 if(start==='matched')await openMatchReview(resume?.latest?'latest':'all',resume?.key,resume?.offset);
 else if(resume&&['filmstrip','batch','pairs'].includes(start))await openLikelyGroups(start,0,resume.key);
 else await openLikelyGroups(start,resume?0:undefined,focusPost,resume?.key);
 if(firstPass&&matchWorkspace.active&&matchMedia('(max-width:800px)').matches)matchWorkspace.browse();
}

const allImagesButton=button('All images',()=>task(()=>open('all_images','all_images')));
allImagesButton.id='allImages';upNextButton.before(allImagesButton);
const individualQueueButton=button('Import queue · 0',()=>task(()=>open('imports','imports')));
individualQueueButton.id='individualQueue';allImagesButton.after(individualQueueButton);
const queueIndividuals=button('Save individual images…',()=>task(()=>editIndividualImports()),'primary');
queueIndividuals.id='queueIndividuals';$('save').before(queueIndividuals);
const removeIndividuals=button('Remove from import queue',()=>task(async()=>{await mutate('remove_individuals',{ids:[...selection]});await open('imports','imports',offset,false);}));
removeIndividuals.id='removeIndividuals';queueIndividuals.after(removeIndividuals);
const individualControls=controls;
controls=function(){individualControls();const rows=data?.individuals||[],byId=new Map(rows.map(r=>[r.id,r]));individualQueueButton.textContent='Import queue · '+rows.length;
 queueIndividuals.disabled=busy||!selection.size||!!data?.inventory_running;
 removeIndividuals.classList.toggle('hidden',currentKind!=='imports');removeIndividuals.disabled=busy||!selection.size;
 for(const c of document.querySelectorAll('.card')){
  let badge=c.querySelector('.individualBadge');const entry=byId.get(c.dataset.id);
  if(entry){if(!badge){badge=el('div',undefined,'individualBadge muted');c.append(badge)}badge.textContent='Queued → '+({main:'Main',review:'Review first',categories:'Categories',purgatory:'Purgatory'}[entry.options.destination])+(entry.options.reference_old?' · Excluded from references':'');}
  else badge?.remove();
 }
};
async function editIndividualImports(owner='',ids=[...selection],queue=mutate){
 if(!ids.length)return;
 const catalog=await api('import-catalog',{job:data.job,character_id:owner});
 const dialog=el('dialog');dialog.id='individualImportDialog';dialog.style.cssText='width:min(660px,94vw);height:auto;max-height:90vh;overflow:auto;padding:24px';document.body.append(dialog);
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 if(catalog.choose_character){dialog.append(el('h2','Choose the destination girl'));for(const c of catalog.choose_character)dialog.append(button(c.name,()=>task(async()=>{dialog.close();await editIndividualImports(c.id,ids,queue)})));dialog.append(button('Cancel',()=>dialog.close()));dialog.showModal();return;}
 const existing=(data.individuals||[]).filter(r=>ids.includes(r.id)),preset=existing.length===ids.length&&existing.every(r=>JSON.stringify(r.options)===JSON.stringify(existing[0].options))?existing[0].options:{};
 dialog.append(el('h2','Save '+ids.length+' individual images · '+catalog.name),el('p','No set is required. Existing set memberships are kept. These choices are saved locally until you use Import to library.'));
 const destination=el('select');destination.id='individualDestination';destination.setAttribute('aria-label','Individual import destination');
 for(const [value,label]of [['main','Main'],['review','Review first · full Rapid Review tools'],['categories','Selected categories · respect ghost categories'],['purgatory','Purgatory']])destination.append(new Option(label,value));destination.value=preset.destination||'main';
 const categoryList=el('div');categoryList.id='individualCategories';categoryList.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:14px 0';
 for(const category of catalog.categories){const label=el('label'),input=el('input');input.type='checkbox';input.value=category.id;input.checked=(preset.categories||[]).includes(category.id);label.append(input,document.createTextNode(' '+category.name+(category.ghost?' (ghost)':'')));categoryList.append(label)}
 if(!catalog.categories.length)categoryList.append(el('p','No image categories yet. You can assign them later in the library.','muted'));
 const flags=el('div');flags.className='row';const fields={};
 for(const [key,name] of [['favorite','Favorite'],['featured','Featured'],['needs_replacement','Needs replacement'],['reference_old','Exclude from references']]){const label=el('label'),input=el('input');input.type='checkbox';input.checked=!!preset[key];input.setAttribute('aria-label',name);fields[key]=input;label.append(input,document.createTextNode(' '+name));flags.append(label)}
 dialog.append(destination,el('h3','Image categories'),categoryList,flags,el('p','For existing library images, categories and checked flags are added; unchecked flags do not clear saved metadata. Review first and Purgatory only stage new images.','muted'));
 const createRow=el('div'),categoryName=el('input');createRow.className='row';categoryName.placeholder='New image category';categoryName.maxLength=100;categoryName.setAttribute('aria-label','New image category');
 const createCategory=button('Create category',()=>task(async()=>{
  if(!categoryName.value.trim())return;createCategory.disabled=true;
  try{const category=await api('import-category-create',{job:data.job,character_id:catalog.character_id,name:categoryName.value.trim()});
   if(![...categoryList.querySelectorAll('input')].some(i=>i.value===category.id)){categoryList.querySelector('p')?.remove();const label=el('label'),input=el('input');input.type='checkbox';input.value=category.id;input.checked=true;label.append(input,document.createTextNode(' '+category.name));categoryList.append(label);}categoryName.value='';
  }finally{createCategory.disabled=false;}
 }));createRow.append(categoryName,createCategory);dialog.append(createRow);
 const save=button('Save to import queue',()=>task(async()=>{
  const options={destination:destination.value,categories:[...categoryList.querySelectorAll('input:checked')].map(i=>i.value)};for(const [key,input]of Object.entries(fields))options[key]=input.checked;
  if(options.destination==='categories'&&!options.categories.length){toast('Choose a category or use Main.');return;}
  const grid=$('grid'),nav=document.querySelector('.workspace>nav'),gridScroll=grid.scrollTop,navScroll=nav.scrollTop;
  save.disabled=true;try{
   await queue('queue_individuals',{ids,character_id:catalog.character_id,library_instance:catalog.library_instance,options});dialog.close();
   if(queue!==mutate)return;
   // Queueing only changes saved choices and badges. Keep this post's images,
   // page, viewer and Back history; the queue button is explicit navigation.
   grid.scrollTop=gridScroll;nav.scrollTop=navScroll;scheduleSession();
   toast(ids.length+' images saved in the import queue.');
  }catch(error){
   let message=dialog.querySelector('[role=alert]');
   if(!message){message=el('p');message.setAttribute('role','alert');dialog.append(message)}
   message.textContent=error.message;
  }finally{save.disabled=false}
 }),'primary');save.id='saveIndividualImports';dialog.append(save,button('Cancel',()=>dialog.close()));dialog.showModal();
}
const configureMainPreset=button('Set up Main shortcut',()=>task(()=>openMainPreset()));
configureMainPreset.id='configureMainPreset';
const applyMainPreset=button('',()=>task(()=>queueWithMainPreset(false)),'small primary');
applyMainPreset.id='applyMainPreset';
const viewerMainPreset=button('',()=>task(()=>queueWithMainPreset(true)),'small primary');
viewerMainPreset.id='viewerMainPreset';
queueIndividuals.before(applyMainPreset,configureMainPreset);
viewerStar.before(viewerMainPreset);
for(const b of [applyMainPreset,viewerMainPreset]){
 b.setAttribute('aria-keyshortcuts','M');
 b.style.cssText='max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
}

function mainPresetCanQueue(id,excluded){
 const photo=images.get(id);
 return id&&(!photo||!photo.quarantined&&!photo.discarded&&!photo.reference&&photo.media_type!=='video'
             &&!photo.in_review&&!photo.in_purgatory)
  &&!excluded.has(id);
}
function drawMainPreset(){
 const preset=data?.state.main_preset;
 const idle=!!data?.job&&!draftEditsLocked()&&!data.inventory_running;
 configureMainPreset.disabled=!idle;
 configureMainPreset.textContent=preset?'Edit Main shortcut':'Set up Main shortcut';
 if(preset){
  const route='Main'+(preset.category_names.length?' + '+preset.category_names.join(', '):'');
  const label='Queue '+route+' · '+preset.name;
  for(const b of [applyMainPreset,viewerMainPreset]){
   b.textContent=label;
   b.title=label+' (M)';
  }
 }
 for(const b of [applyMainPreset,viewerMainPreset])b.classList.toggle('hidden',!preset);
 const excluded=new Set((data?.individuals||[]).map(r=>r.id));
 for(const g of data?.sets||[])if(g.under_review||g.in_purgatory)for(const id of g.members)excluded.add(id);
 applyMainPreset.disabled=!idle||!preset||![...selection].some(id=>mainPresetCanQueue(id,excluded));
 viewerMainPreset.disabled=!idle||!preset||!mainPresetCanQueue(viewerIds[viewerAt],excluded);
}
const mainPresetControls=controls;
controls=function(){mainPresetControls();drawMainPreset()};
const mainPresetViewer=drawViewer;
drawViewer=function(){mainPresetViewer();drawMainPreset()};

async function openMainPreset(repair=''){
 const preset=data.state.main_preset;
 const dialog=el('dialog');dialog.id='mainPresetDialog';
 dialog.style.cssText='width:min(630px,94vw);height:auto;max-height:88vh;overflow:auto;padding:24px';
 dialog.setAttribute('aria-label','Main shortcut');
 const status=el('p');status.setAttribute('role','status');
 const close=button('Close',()=>dialog.close());
 const clear=button('Remove shortcut',()=>task(async()=>{
  try{await mutate('set_main_preset',{scope:data.scope,clear:true});dialog.close()}
  catch(error){status.textContent=error.message}
 }));
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 const heading=el('h2','Main shortcut');
 async function load(owner){
  status.textContent='Loading image categories…';
  dialog.replaceChildren(heading,status);
  if(preset)dialog.append(clear);
  dialog.append(close);
  try{
   const catalog=await api('import-catalog',{job:data.job,character_id:owner});
   if(!dialog.open)return;
   status.textContent=repair;
   if(catalog.choose_character){
    status.textContent='Choose the destination girl.';
    for(const c of catalog.choose_character)close.before(button(c.name,()=>task(()=>load(c.id))));
    return;
   }
   heading.textContent='Main shortcut · '+catalog.name;
   const choices=el('div');
   choices.id='mainPresetCategories';
   choices.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0';
   const same=preset?.character_id===catalog.character_id&&preset.library_instance===catalog.library_instance;
   for(const category of catalog.categories){
    const label=el('label'),input=el('input');input.type='checkbox';input.value=category.id;
    input.checked=!!same&&preset.categories.includes(category.id);
    label.append(input,document.createTextNode(' '+category.name+(category.ghost?' (ghost)':'')));choices.append(label);
   }
   const hint=el('p',catalog.categories.length?'Choose the image categories to add with Main.':'This girl has no image categories. The shortcut can still queue Main.');
   heading.after(hint,choices,el('p','Press M to queue the selection or the photo open in the viewer.','muted'));
   const save=button('Save shortcut',()=>task(async()=>{
    const categories=[...choices.querySelectorAll('input:checked')].map(input=>input.value);
    try{
     await mutate('set_main_preset',{scope:data.scope,character_id:catalog.character_id,library_instance:catalog.library_instance,categories});
     dialog.close();
    }catch(error){status.textContent=error.message}
   }),'primary');
   if(repair){
    const showChoice=()=>{save.textContent=choices.querySelector('input:checked')?'Save shortcut':'Save Main only'};
    choices.addEventListener('change',showChoice);showChoice();
   }
   status.after(save);save.focus();
  }catch(error){status.textContent=error.message}
 }
 document.body.append(dialog);dialog.showModal();
 await load(preset?.character_id||'');
}

async function queueWithMainPreset(inViewer){
 const activeId=viewerIds[viewerAt],activeList=viewerIds,at=viewerAt;
 const ids=inViewer?[activeId]:[...selection];
 if(!ids.length||!data?.state.main_preset||pendingSetSave)return;
 try{
  const result=await mutate('queue_main_preset',{scope:data.scope,ids,following:inViewer?activeList.slice(at+1,at+61):[]});
  const {queued,skipped,next_id,repair}=result.main_preset_result;
  if(repair){await openMainPreset(repair);return}
  const message=queued?queued+' '+(queued===1?'image':'images')+' queued for Main.'+(skipped?' '+skipped+' unavailable, held, or already queued or reviewed.':''):
   'Nothing queued. The selected images are unavailable, held, or already queued or reviewed.';
  toast(message);scheduleSession();
  if(inViewer&&$('viewer').open&&activeList===viewerIds&&activeId===viewerIds[viewerAt]){
   const next=queued&&next_id?viewerIds.indexOf(next_id):-1;
   if(next>viewerAt){viewerAt=next;drawViewer()}
   setViewerOpenStatus(message);
  }
 }catch(error){
  if(inViewer&&$('viewer').open&&activeId===viewerIds[viewerAt])setViewerOpenStatus(error.message);
  throw error;
 }
}

document.addEventListener('keydown',event=>{
 if(event.defaultPrevented||event.repeat||event.isComposing||event.keyCode===229
    ||event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||event.key.toLowerCase()!=='m')return;
 const target=event.target;
 if(target.closest?.('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]'))return;
 const viewer=$('viewer'),inViewer=viewer.open;
 if(matchWorkspace.active|| (inViewer?!viewer.contains(target):document.querySelector('dialog[open]')))return;
 const action=inViewer?viewerMainPreset:applyMainPreset;
 if(!action.disabled){
  event.preventDefault();
  action.click();
 }
});
// Shift selects a range in the visible grid; browsing and zooming remain separate.
let rangeAnchor='';const individualCard=card;
card=function(i,suggestion=false){const c=individualCard(i,suggestion),pick=c.querySelector('[data-pick]');
 if(pick){pick.title='Select image · Shift-click selects a range on this page';pick.onclick=event=>{
  if(draftEditsLocked())return;
  if(!suggestion&&event.shiftKey&&view?.images.some(r=>r.id===rangeAnchor)){
   const ids=view.images.filter(r=>!r.quarantined&&!r.discarded).map(r=>r.id),a=ids.indexOf(rangeAnchor),b=ids.indexOf(i.id);
   if(a>=0&&b>=0){for(const id of ids.slice(Math.min(a,b),Math.max(a,b)+1))selection.add(id);updateSelection();return;}
  }
  rangeAnchor=i.id;toggle(i);
 };}return c;
};
const originalQuality=button('Original quality',()=>{const i=images.get(viewerIds[viewerAt]);if(!i||i.media_type==='video')return;$('largeImage').src='/api/organizer/original?'+new URLSearchParams({id:i.id,token:TOKEN})+selectedViewerParams();originalQuality.disabled=true;originalQuality.textContent='Original quality selected';});
originalQuality.id='originalQuality';$('viewerOriginal').before(originalQuality);
const individualViewer=drawViewer;drawViewer=function(){individualViewer();const i=images.get(viewerIds[viewerAt]);originalQuality.disabled=i?.media_type==='video';originalQuality.textContent='Original quality';};

const missingQueued=button('Remove unavailable queue entries',()=>task(async()=>{
 const rows=(data.individuals||[]).filter(r=>!r.id);if(!rows.length)return;
 if(!confirm('Remove '+rows.length+' unavailable entries from the import queue? Source files and library images are kept.'))return;
 await mutate('remove_individuals',{keys:rows.map(r=>r.key),ids:[]});await open('imports','imports',offset,false);
}));missingQueued.id='removeUnavailableImports';removeIndividuals.after(missingQueued);
const availableImportControls=controls;controls=function(){availableImportControls();const count=(data?.individuals||[]).filter(r=>!r.id).length;missingQueued.classList.toggle('hidden',currentKind!=='imports'||!count);missingQueued.disabled=busy;missingQueued.textContent='Remove '+count+' unavailable queue entries';};

// Edit the existing record; import choices stay local until explicitly imported.
const editSelected=button('Edit selected image',()=>task(()=>editWorkbenchImage([...selection][0])),'small quiet');
editSelected.id='editSelectedImage';queueIndividuals.after(editSelected);
const viewerEdit=button('Edit image',()=>task(()=>editWorkbenchImage(viewerIds[viewerAt])),'small quiet');
viewerEdit.id='viewerEdit';$('viewerReference').before(viewerEdit);
const metadataControls=controls;
controls=function(){metadataControls();editSelected.disabled=busy||selection.size!==1;document.querySelectorAll('[data-edit-image]').forEach(b=>b.disabled=busy);const i=images.get(viewerIds[viewerAt]);viewerEdit.disabled=busy||!i||i.quarantined||i.discarded;};
const metadataViewer=drawViewer;drawViewer=function(){metadataViewer();const i=images.get(viewerIds[viewerAt]);viewerEdit.disabled=busy||!i||i.quarantined||i.discarded;};
const metadataCard=card;
card=function(i,suggestion=false){const c=metadataCard(i,suggestion);if(!i.quarantined&&!i.discarded){const edit=button('Edit',()=>task(()=>editWorkbenchImage(i.id)),'small quiet');edit.dataset.editImage=i.id;edit.setAttribute('aria-label','Edit '+i.name);c.querySelector('footer').append(edit);}return c;};

const setNameLabel=el('label','Name'),setEditName=el('input');setEditName.id='setEditName';setEditName.maxLength=250;setEditName.setAttribute('aria-label','Set name');setEditName.style.cssText='display:block;width:100%;margin:8px 0 14px';setNameLabel.append(setEditName);$('colorSetName').after(setNameLabel);$('colorSetName').hidden=true;
const metadataOpenColors=openColors;openColors=function(target=''){metadataOpenColors(target);setEditName.value=(target?data.sets.find(g=>g.id===target)?.name:$('setName').value)||'';setEditName.focus();};
$('editSetColors').textContent='Edit set';
$('editSetColors').onclick=()=>task(async()=>{
 const group=data.sets.find(g=>g.id===currentId);
 if(group?.under_review&&group.library_review_id){toast('Edit the transferred Set’s details in Media Library.');return;}
 if(group?.library_id&&!group.under_review)await editLibraryMetadata('set',currentId);
 else openColors(currentId);
});

async function editWorkbenchImage(id){
 if(!id)return;
 if(currentKind==='imports'&&(data.individuals||[]).some(row=>row.id===id)){await editIndividualImports('',[id]);return;}
 await editLibraryMetadata('image',id);
}

async function editLibraryMetadata(kind,id){
 await saveDraft();
 const dialog=el('dialog');dialog.id='libraryMetadataEditor';dialog.style.cssText='width:min(600px,94vw);height:auto;max-height:88vh;overflow:auto;padding:24px';
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});document.body.append(dialog);
 dialog.append(el('h2',kind==='set'?'Edit set':'Edit image'),el('p','Loading current library details…'),button('Close',()=>dialog.close()));dialog.showModal();
 let record;
 try{record=await api('edit-read',{job:data.job,kind,id});}
 catch(error){dialog.replaceChildren(el('h2','Could not load details'),el('p',error.message,'error'),button('Close',()=>dialog.close()));return;}
 if(!dialog.open)return;
 if(record.not_imported){dialog.close();await editIndividualImports(record.character_id,[id]);return;}
 const pending=record.location==='rapid_review';
 dialog.replaceChildren(el('h2',kind==='set'?'Edit library set':pending?'Edit Rapid Review image':'Edit library image'),el('p',record.name,'muted'));
 const fields={};
 if(kind==='set'){
  for(const [key,label]of [['name','Name'],['colors','Colors (comma-separated)']]){const row=el('label',label),input=el('input');input.id='metadata-'+key;input.setAttribute('aria-label',label);input.style.cssText='display:block;width:100%;margin:8px 0 14px';input.value=key==='colors'?(record.fields.colors||[]).join(', '):record.fields.name;input.maxLength=key==='name'?250:7500;row.append(input);dialog.append(row);fields[key]=input;}
  const flags=el('div',undefined,'row');for(const [key,label]of [['favorite','Favorite set'],['in_purgatory','Set Purgatory']]){const row=el('label'),input=el('input');input.type='checkbox';input.checked=!!record.fields[key];input.setAttribute('aria-label',label);row.append(input,document.createTextNode(' '+label));flags.append(row);fields[key]=input;}dialog.append(flags);
 }
 dialog.append(el('h3',kind==='set'?'Set categories':'Image categories'));
 const categories=el('div');categories.id='metadataCategories';categories.style.cssText='display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:14px 0';
 for(const category of record.categories){const row=el('label'),input=el('input');input.type='checkbox';input.value=category.id;input.checked=record.fields.categories.includes(category.id);row.append(input,document.createTextNode(' '+category.name+(category.ghost?' (ghost)':'')));categories.append(row);}
 if(!record.categories.length)categories.append(el('p','No categories have been created for this girl.','muted'));
 dialog.append(categories,el('p',pending?'Saves these choices in Rapid Review. The image stays in the queue.':kind==='set'?'Saves directly to the library. Pending image additions remain in your organizer draft.':'Saves directly to the library. Checked categories replace this image’s current categories.','muted'));
 if(kind==='image'&&!pending&&(record.in_review||record.in_purgatory))dialog.append(el('p','Adding a new category moves this image out of Review or Purgatory, following the library’s usual category rules.','muted'));
 const status=el('p');status.setAttribute('role','status');dialog.append(status);
 const save=button(pending?'Save review choices':'Save to library',()=>task(async()=>{
  const values={categories:[...categories.querySelectorAll('input:checked')].map(input=>input.value)};
  if(kind==='set'){values.name=fields.name.value.trim();values.colors=fields.colors.value.split(',').map(s=>s.trim()).filter(Boolean);values.favorite=fields.favorite.checked;values.in_purgatory=fields.in_purgatory.checked;}
  save.disabled=true;status.textContent='Saving…';let saved=false;
  try{await api('edit-save',{job:data.job,token:record.token,fields:values});saved=true;dialog.close();await refresh();if(view)await open(currentKind,currentId,offset,false);toast(pending?'Review choices saved. The image remains in the queue.':'Library details saved.');}
  catch(error){if(saved)toast('The library edit was saved. Refresh Workbench to reload it: '+error.message);else status.textContent=error.message;}
  finally{save.disabled=false;}
 }),'primary');save.id='saveLibraryMetadata';dialog.append(save,button('Cancel',()=>dialog.close()));
 if(kind==='image'&&(data.individuals||[]).some(row=>row.id===id))dialog.append(button('Edit queued import choices',()=>task(async()=>{dialog.close();await editIndividualImports('',[id]);}),'small quiet'));
}
