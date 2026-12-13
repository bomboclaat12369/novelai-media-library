// Each command captures a single photo and its collection before opening any picker.
function photoActions(host, current, completed, existing={}) {
 const star=existing.star||button('☆ Up next'), discard=existing.discard||button('Discard');
 const queue=button('Individual / Main…'), add=button('Add to Set…',null,'small primary');
 const row=el('div',undefined,'viewer-photo-actions'), status=el('small','','muted');
 status.setAttribute('role','status');
 row.append(star,queue,add,discard,status);host.append(row);
 function update(){
  const photo=current(), id=photo?.id;
  const disabled=!id||draftEditsLocked()||data?.inventory_running||photo.quarantined||photo.media_type==='video';
  const pinned=data?.up_next?.includes(id);
  star.disabled=disabled||!!photo?.discarded;
  star.textContent=pinned?'★ Up next':'☆ Up next';star.setAttribute('aria-pressed',String(!!pinned));
  const queued=data?.individuals?.find(item=>item.id===id);
  queue.textContent=queued?'Edit queued image…':'Individual / Main…';
  const held=data?.sets.some(g=>(g.under_review||g.in_purgatory)&&g.members?.includes(id));
  queue.disabled=star.disabled||!!photo?.reference||!!photo?.in_review||!!photo?.in_purgatory||held;
  add.disabled=star.disabled||!!photo?.reference||!!photo?.savedMember||!!photo?.unavailable_reason||photo?.eligible===false;
  discard.disabled=disabled||!!photo?.reference||!!photo?.savedMember;
  discard.textContent=photo?.discarded?'Restore':'Discard';
  if(status.dataset.photo!==id){status.textContent='';status.dataset.photo=id||''}
 }
 function action(run){
  return ()=>task(async()=>{
   const photo=current(), id=photo?.id;
   if(!id)return;
   const group=existing.star&&groupViewer();
   const request={scope:data.scope,viewer_photo:id,viewer_session:group?.session,viewer_key:group?.key,
    viewer_checks:group?[...group.state.selected]:undefined};
   const job=data.job,revision=data.state.revision;
   async function commit(kind,params){
    if(current()?.id!==id||job!==data.job||data.scope!==request.scope||data.state.revision!==revision)
     throw Error('This photo or collection changed. Reopen the action.');
    const result=await mutate(kind,{...params,...request});
    if(!result)return;
    if(kind==='discard'||kind==='restore_discard')photo.discarded=kind==='discard';
    if(group&&['save','queue_individuals'].includes(kind))photo.unavailable_reason='Already saved';
    if(group)await group.changed(result);
    await completed(photo,kind,result);
    update();
    if(current()?.id===id)status.textContent=({pin:params.pinned?'Saved to Up next':'Removed from Up next',
     save:'Saved to '+params.name,queue_individuals:'Queued for import',discard:'Sent to Discard',restore_discard:'Restored'})[kind];
   }
   try{await run(photo,commit,group)}
   catch(error){status.textContent=error.message}
  });
 }
 star.onclick=action((photo,commit)=>commit('pin',{id:photo.id,pinned:!data.up_next.includes(photo.id)}));
 discard.onclick=action((photo,commit)=>{
  if(!photo.discarded&&!confirm('Send this photo to Discard? It will be hidden from posts, Sets and suggestions. You can restore it from Discarded.'))return;
  return commit(photo.discarded?'restore_discard':'discard',{ids:[photo.id]});
 });
 queue.onclick=action((photo,commit)=>editIndividualImports('',[photo.id],commit));
 add.onclick=action((photo,commit,group)=>{
  const dialog=el('dialog',undefined,'viewer-set-picker'),select=el('select'),name=el('input'),error=el('p');
  dialog.setAttribute('aria-label','Add photo to Set');select.setAttribute('aria-label','Destination Set');
  select.add(new Option('New Set…',''));
  for(const set of data.sets.filter(s=>!s.in_purgatory)){
   const member=set.members?.includes(photo.id);
   const option=new Option(set.name+(member?' · already in Set':set.under_review?' · under review':''),set.id);
   option.disabled=!!member;select.add(option);
  }
  const preferred=group?.state.target||$('target').value||(currentKind==='set'?currentId:'');
  if([...select.options].some(o=>o.value===preferred&&!o.disabled))select.value=preferred;
  name.placeholder='New Set name';name.maxLength=250;name.setAttribute('aria-label','New Set name');
  const save=button('Add photo',()=>task(async()=>{
   const target=select.value, set=data.sets.find(s=>s.id===target);
   const payload={ids:[photo.id],target,name:set?.name||name.value.trim()};
   if(!target)Object.assign(payload,{colors:[],categories:[],favorite:false});
   save.disabled=true;
   try{await commit('save',payload);dialog.close()}catch(e){error.textContent=e.message}
   finally{save.disabled=false}
  }),'primary');
  select.onchange=name.oninput=()=>{name.hidden=!!select.value;save.disabled=!select.value&&!name.value.trim()};
  select.onchange();
  const footer=el('div',undefined,'row');footer.append(button('Cancel',()=>dialog.close()),save);
  dialog.append(el('h2','Add photo to Set'),select,name,error,footer);
  document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();
 });
 return update;
}
const photoActionStyle=el('style',`
.viewer-photo-actions{display:flex;gap:6px;align-items:center;flex-wrap:wrap;padding:5px 6px;flex-shrink:0}
.viewer-photo-actions [aria-pressed=true]{color:var(--accent)}
.viewer-photo-actions small{overflow-wrap:anywhere;flex:1;min-width:100px}
dialog.viewer-set-picker[open]{width:min(430px,94vw);height:auto;padding:20px;display:grid;gap:12px}
.viewer-set-picker :is(input,select){width:100%;min-width:0}
.viewer-set-picker .row{justify-content:flex-end}
#viewer>.row{flex-wrap:wrap;padding-bottom:2px}
#viewer>.row button{font-size:12px;padding:6px 9px}
#viewer .viewer-photo-actions{order:1}
#viewer>small.muted:not([role=status]){order:2}
`);
document.head.append(photoActionStyle);
const viewerPhoto=()=>images.get(viewerIds[viewerAt]);
let viewerDirty=false;
const updatePhotoActions=photoActions($('viewer'),viewerPhoto,async(photo,kind)=>{
 if(kind!=='pin'||currentKind==='up_next')viewerDirty=true;
 if(selectedPhotoViewerContext)selectedPhotoRefreshAfterViewer=true;
 updateViewerSelection();
},{star:viewerStar,discard:$('viewerDiscard')});
const beforePhotoControls=controls;
controls=function(){beforePhotoControls();if($('viewer').open)updatePhotoActions()};
const beforePhotoDraw=drawViewer;
drawViewer=function(){beforePhotoDraw();updatePhotoActions()};
$('viewer').addEventListener('close',async()=>{
 if(!viewerDirty)return;
 if(matchWorkspace.active){viewerDirty=false;return}
 viewerDirty=false;
 if(!view||!currentId)return;
 const saved=captureSession();
 try{await open(currentKind,currentId,offset,false);await related();await restoreScroll(saved)}
 catch(error){toast(error.message)}
});
