// The suite proxy can return plain text or drop an upstream response.
function organizerRequest(path, body) {
 return workbenchJSONRequest('/api/organizer/'+path,body);
}

function workbenchJSONRequest(url, body) {
 return typeof workbenchProgress==='undefined' ? readWorkbenchJSON(url,body)
   : workbenchProgress.track(url,()=>readWorkbenchJSON(url,body));
}

async function readWorkbenchJSON(url, body) {
 let response, result;
 try {
  response = await fetch(url, {
   method:body===undefined?'GET':'POST',
   headers:{'X-Review-Token':TOKEN,'Content-Type':'application/json'},
   body:body===undefined?undefined:JSON.stringify(body)
  });
  result = await response.json();
 } catch {
  throw Object.assign(new Error('Workbench did not respond. Try again, or reopen its section if it stays disconnected.'), {uncertain:true});
 }
 if (!response.ok) {
  throw Object.assign(new Error(result?.error || 'Workbench could not complete the request.'), {
   uncertain:response.status>=500,
   code:result?.code
  });
 }
 return result;
}

let pendingSetSave=null, organizerDraftNotice=null, organizerDraftError=null, organizerRelatedNotice=null;
const basketStatus=el('small',undefined,'muted hidden');
basketStatus.setAttribute('role','status');
$('membershipHint').after(basketStatus);
const retrySuggestions=button('Retry suggestions',()=>refreshDraftSuggestions(),'small quiet hidden');
$('suggestions').before(retrySuggestions);
const retrySetView=button('Refresh Set view',()=>task(async()=>{
 await refreshSetView();
 organizerDraftNotice=null;
 renderOrganizerNotices();
}),'small quiet hidden');
const retryDraftSave=button('Retry draft save',()=>task(async()=>{
 try {
  if(organizerDraftError?.code==='review_changed')await refresh();
  await saveDraft();
 } catch(error) { reportDraftError(error); }
}),'small quiet hidden');
basketStatus.after(retrySetView,retryDraftSave);

const organizerControls=controls;
function draftEditsLocked(){return busy||!!pendingSetSave}
controls=function(){
 organizerControls();
 const locked=draftEditsLocked();
 for(const id of ['target','setName','clear','draftSetColors'])$(id).disabled=locked||!data;
 if(pendingSetSave) {
  for(const id of ['selectPage','selectAll','collectionPicker','discardSelected','unsortSelected','restoreUnsorted','remove','undo'])$(id).disabled=true;
  $('save').disabled=busy||pendingSetSave.holdForReview;
  if(!pendingSetSave.holdForReview)$('save').textContent='Retry Set save';
 } else {
  $('save').textContent=$('target').value?'Add to set':'Save set';
  if($('target').value&&!data?.sets.some(g=>g.id===$('target').value))$('save').disabled=true;
 }
 for(const button of document.querySelectorAll('[data-use-set]'))button.disabled=locked;
 for(const pick of document.querySelectorAll('.card[data-id] [data-pick]')){
  const photo=images.get(pick.closest('.card').dataset.id);
  pick.disabled=locked||!!photo?.quarantined||!!photo?.discarded;
 }
 retryDraftSave.disabled=locked;
};

function renderOrganizerNotices() {
 const message=[organizerDraftNotice,organizerRelatedNotice].filter(Boolean).join(' ');
 basketStatus.textContent=message;
 basketStatus.classList.toggle('hidden',!message);
 retrySuggestions.classList.toggle('hidden',!organizerRelatedNotice);
 retryDraftSave.classList.toggle('hidden',!organizerDraftError||!!pendingSetSave);
}

async function refreshDraftSuggestions() {
 const request=related();
 const serial=relatedSerial;
 try {
  await request;
  if (serial!==relatedSerial) return;
  organizerRelatedNotice=null;
 } catch {
  if (serial!==relatedSerial) return;
  organizerRelatedNotice='Suggestions are temporarily unavailable. Retry suggestions when Workbench reconnects.';
 }
 renderOrganizerNotices();
}

function reportDraftError(error) {
 organizerDraftError=error;
 organizerDraftNotice=error.code==='review_changed'
  ? 'This review changed in another window. Your draft is still here. Review current Set membership before saving.'
  : 'Your draft is still here. Workbench could not confirm that it was saved. '+error.message;
 renderOrganizerNotices();
}

// This belongs to the editable form. A background refresh must never advance it.
let draftSerial=0;
function applyOrganizerDraft() {
 clearTimeout(draftTimer);
 if (!data) return Promise.resolve();
 if (pendingSetSave) return Promise.reject(new Error('Check the previous Set save before continuing.'));
 const payload={
  job:data.job,scope:data.scope,revision:data.state.revision,
  new_name:$('setName').value,ids:[...selection],target:$('target').value,
  new_colors:draftColors,new_categories:draftCategories,new_favorite:draftFavorite,
  suggestion_reference:suggestionReference
 };
 draftFlight=draftFlight.catch(()=>{}).then(async()=>{
  // Every write uses its original review revision, even when a previous request was delayed.
  const result=await api('draft',{...payload,draft_serial:draftSerial});
  if (!result?.saved) throw Error('Workbench did not confirm the draft.');
  draftSerial=result.draft_serial;
  if(data.job===payload.job&&data.scope===payload.scope)data.state.draft_serial=draftSerial;
  organizerDraftNotice=null;
  organizerDraftError=null;
  renderOrganizerNotices();
  return result;
 });
 return draftFlight;
}

function pickOrganizerSet(id) {
 if (busy || pendingSetSave) return;
 if (!data.sets.some(g=>g.id===id)) {
  toast('This Set is no longer available. Refresh suggestions to choose a destination.');
  return;
 }
 $('target').value=id;
 targetChanged();
}

async function refreshSetView() {
 await refresh();
 if (view) await open(currentKind,currentId,offset,false);
 await refreshDraftSuggestions();
 retrySetView.classList.add('hidden');
}

async function submitOrganizerSet(holdForReview=false) {
 if (pendingSetSave && pendingSetSave.holdForReview!==holdForReview) return;
 try {
  if (!pendingSetSave) {
   const target=$('target').value;
   if (target && !data.sets.some(g=>g.id===target)) throw Error('Choose an available destination Set.');
   const payload={
    job:data.job,scope:data.scope,revision:data.state.revision,
    request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''),
    ids:[...selection],target,name:target?'':$('setName').value,
    ...(holdForReview?{hold_for_review:true}:{}),
    ...(target?{}:{colors:draftColors,categories:draftCategories,favorite:draftFavorite})
   };
   try { await saveDraft(); }
   catch(error) { organizerDraftError=error;throw error; }
   pendingSetSave={payload,holdForReview,skipped:0};
  }
  let receipt;
  while (pendingSetSave) {
   const attempt=pendingSetSave, result=await api('save',attempt.payload);
   if (result?.save_receipt?.id && Number.isInteger(result.save_receipt.revision)) {
    receipt={...result.save_receipt,skipped:attempt.skipped};
    break;
   }
   if (!result?.confirmation_required) throw Object.assign(new Error('Workbench did not confirm the Set save.'),{uncertain:true});
   const choice=await confirmMembership(result);
   if (choice==='cancel') {
    pendingSetSave=null;
    organizerDraftNotice=null;
    renderOrganizerNotices();
    return;
   }
   if (choice==='skip') {
    const conflicts=new Set(result.conflicts.map(i=>i.id));
    const ids=attempt.payload.ids.filter(id=>!conflicts.has(id));
    if (!ids.length) {
     pendingSetSave=null;
     organizerDraftNotice=null;
     renderOrganizerNotices();
     toast('All selected photos already belong to another Set. Choose a different selection or review the move.');
     return;
    }
    attempt.skipped+=attempt.payload.ids.length-ids.length;
    attempt.payload={...attempt.payload,ids};
    delete attempt.payload.membership_confirmation;
   } else attempt.payload={...attempt.payload,membership_confirmation:result.membership_confirmation};
  }
  pendingSetSave=null;
  data.state.revision=Math.max(data.state.revision,receipt.revision);
  data.state.undo=true;
  clearTimeout(draftTimer);
  clearTimeout(relatedTimer);
  selection.clear();
  $('setName').value='';
  $('target').value='';
  draftColors=[];
  draftCategories=[];
  draftFavorite=false;
  targetChanged(false);
  updateSelection(false);
  const saved=receipt.saved+' selected '+(receipt.saved===1?'photo':'photos')+' saved in “'+receipt.name+'”.'+
   (holdForReview?' Find it in Sets under review.':'')+
   (receipt.skipped?' '+receipt.skipped+' already-assigned photos skipped.':'');
  organizerDraftNotice=null;
  renderOrganizerNotices();
  toast(saved);
  try {
   await refreshSetView();
  } catch {
   organizerDraftNotice=saved+' Refresh the Set view to see the changes.';
   retrySetView.classList.remove('hidden');
   renderOrganizerNotices();
  }
 } catch (error) {
  if (pendingSetSave && error.uncertain) {
   organizerDraftNotice='Workbench could not confirm the Set save. Use Retry Set save to recover it safely.';
  } else {
   pendingSetSave=null;
   if (error.code==='review_changed') {
    try {
     await refresh();
     organizerDraftNotice='This review changed in another window. Review the destination and selected photos, then save again.';
    } catch (refreshError) {
     organizerDraftNotice=refreshError.message+' Your draft is still here.';
    }
   } else organizerDraftNotice=error.message+' Your draft is still here.';
  }
  renderOrganizerNotices();
  toast(organizerDraftNotice);
 }
}
