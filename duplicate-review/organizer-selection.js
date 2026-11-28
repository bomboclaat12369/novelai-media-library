const selectedPhotoPageSize=60;
const selectionDialog=el('dialog');
selectionDialog.id='selectedPhotos';
selectionDialog.setAttribute('aria-labelledby','selectedPhotosHeading');
selectionDialog.style.cssText='width:min(1120px,96vw);height:auto;max-height:92vh;overflow:auto;padding:18px';
const selectedPhotoHeading=el('h2','Selected photos');
selectedPhotoHeading.id='selectedPhotosHeading';
const selectedPhotoCount=el('small');
selectedPhotoCount.setAttribute('role','status');
const returnToOrganizer=button('Back to organizer',()=>selectionDialog.close(),'small quiet');
const selectedPhotoHeader=el('div',undefined,'row');
selectedPhotoHeader.style.cssText='flex-wrap:wrap;position:sticky;top:-18px;z-index:3;padding:8px 0;background:#11151b';
const selectedPhotoGrid=el('div',undefined,'suggest-grid');
const selectedPhotoStatus=el('p','','muted');
selectedPhotoStatus.setAttribute('role','status');
const previousSelectedPhotos=button('← Previous page',()=>loadSelectedPhotos(selectedPhotoOffset-selectedPhotoPageSize));
const nextSelectedPhotos=button('Next page →',()=>loadSelectedPhotos(selectedPhotoOffset+selectedPhotoPageSize));
const selectedPhotoPages=el('div',undefined,'row');
selectedPhotoPages.style.marginLeft='auto';
selectedPhotoPages.append(previousSelectedPhotos,nextSelectedPhotos);
selectedPhotoHeader.append(returnToOrganizer,selectedPhotoHeading,selectedPhotoCount,selectedPhotoPages);
selectionDialog.append(selectedPhotoHeader,selectedPhotoStatus,selectedPhotoGrid);
document.body.append(selectionDialog);
const reviewSelection=button('Review selected',()=>openSelectedPhotos(),'small quiet');
reviewSelection.id='reviewSelection';
$('selectionCount').after(reviewSelection);
const selectionControls=controls;
controls=function(){
 selectionControls();
 reviewSelection.disabled=busy||!data?.job;
};

let selectedPhotoOffset=0, selectedPhotoSerial=0, selectedPhotoContext=null, selectedPhotosEdited=false;
let selectedPhotoViewerContext=null, selectedPhotoRefreshAfterViewer=false;
const selectedPhotoMetadata=new Map();
const selectionContext=()=>({job:data?.job,scope:data?.scope});
const viewerOpenStatus=el('small','','muted');
viewerOpenStatus.setAttribute('role','status');
viewerOpenStatus.classList.add('hidden');
$('imageArea').before(viewerOpenStatus);

function setViewerOpenStatus(message='') {
 viewerOpenStatus.textContent=message;
 viewerOpenStatus.classList.toggle('hidden',!message);
}

async function openViewedOriginal() {
 const id=viewerIds[viewerAt];
 const context=selectedPhotoViewerContext;
 setViewerOpenStatus();
 try {
  await workbenchJSONRequest('/api/history/open',{id,...context});
 } catch(error) {
  if ($('viewer').open && viewerIds[viewerAt]===id && selectedPhotoViewerContext===context)
   setViewerOpenStatus(error.message);
 }
}

function selectedViewerParams() {
 return selectedPhotoViewerContext ? '&'+new URLSearchParams(selectedPhotoViewerContext) : '';
}

function openSelectedPhotos() {
 if (!data?.job || busy) return;
 selectedPhotoContext=selectionContext();
 selectedPhotoMetadata.clear();
 selectedPhotosEdited=false;
 selectedPhotoOffset=0;
 selectionDialog.showModal();
 loadSelectedPhotos(0);
}

async function loadSelectedPhotos(offset, preserveScroll=false, nextFocus=null) {
 const serial=++selectedPhotoSerial;
 const total=selection.size,context=selectedPhotoContext;
 const scroll=selectionDialog.scrollTop;
 selectedPhotoOffset=Math.max(0,Math.min(offset,Math.ceil(total/selectedPhotoPageSize)*selectedPhotoPageSize-selectedPhotoPageSize));
 const ids=[...selection].slice(selectedPhotoOffset,selectedPhotoOffset+selectedPhotoPageSize);
 selectedPhotoCount.textContent=total ? (selectedPhotoOffset+1)+'–'+(selectedPhotoOffset+ids.length)+' of '+total+' selected' : '0 selected';
 selectedPhotoPages.classList.toggle('hidden',total<=selectedPhotoPageSize);
 previousSelectedPhotos.disabled=selectedPhotoOffset===0;
 nextSelectedPhotos.disabled=selectedPhotoOffset+ids.length>=total;
 selectedPhotoStatus.textContent=total?'Loading selected photos…':'No photos selected. Select photos from any post or Set to review them here.';
 if (!preserveScroll || !total) selectedPhotoGrid.replaceChildren();
 if (!total) {
  if (nextFocus!==null) returnToOrganizer.focus({preventScroll:true});
  return;
 }
 try {
  const missing=ids.filter(id=>!selectedPhotoMetadata.has(id));
  if (missing.length) {
   const {images:rows}=await api('selection-images',{...context,ids:missing});
   if (serial!==selectedPhotoSerial || !selectionDialog.open) return;
   for (const id of missing) selectedPhotoMetadata.set(id,null);
   for (const photo of rows) {
    selectedPhotoMetadata.set(photo.id,photo);
    images.set(photo.id,photo);
   }
  }
  const active=selectionContext();
  if (active.job!==context.job || active.scope!==context.scope)
   throw Error('The active collection changed. Reopen this Workbench collection to continue.');
  const availableIds=ids.filter(id=>selectedPhotoMetadata.get(id));
  selectedPhotoGrid.replaceChildren(...ids.map(id=>selectedPhotoCard(id,selectedPhotoMetadata.get(id),availableIds,context)));
  selectedPhotoStatus.textContent='';
  if (nextFocus!==null) {
   const controls=selectedPhotoGrid.querySelectorAll('[data-deselect]');
   (controls[Math.min(nextFocus,controls.length-1)]||returnToOrganizer).focus({preventScroll:true});
  }
  selectionDialog.scrollTop=preserveScroll?scroll:0;
 } catch (error) {
  if (serial!==selectedPhotoSerial || !selectionDialog.open) return;
  selectedPhotoStatus.textContent=error.message;
  const retry=button('Retry selected photos',()=>loadSelectedPhotos(selectedPhotoOffset,preserveScroll,nextFocus));
  selectedPhotoGrid.replaceChildren(retry);
  retry.focus();
 }
}

function selectedPhotoCard(id, photo, pageIds, context) {
 const tile=el('article',undefined,'card selected');
 if (photo) {
  const zoom=button('',()=>{
   selectedPhotoViewerContext=context;
   showViewer(id,false,pageIds);
  },'quiet');
  zoom.style.cssText='display:block;width:100%;border:0;padding:0';
  const name=photo.display_name||photo.name;
  zoom.setAttribute('aria-label','Inspect '+name);
  const preview=el('img');
  preview.alt=name;
  preview.src=imageURL(id,600,context);
  preview.loading='lazy';
  preview.decoding='async';
  preview.onerror=()=>{preview.alt='Photo unavailable'};
  zoom.append(preview);
  tile.append(zoom);
 }
 const footer=el('footer');
 const name=photo?.display_name||photo?.name||'Photo unavailable';
 const caption=el('span',name,'caption');
 caption.title=name;
 const deselect=button('Deselect',()=>{
  if (busy || pendingSetSave || !selection.has(id)) return;
  const at=[...selectedPhotoGrid.children].indexOf(tile);
  selection.delete(id);
  updateSelection();
  loadSelectedPhotos(selectedPhotoOffset,true,at);
 },'small quiet');
 deselect.dataset.deselect='1';
 deselect.disabled=!!pendingSetSave;
 deselect.setAttribute('aria-label','Deselect '+name);
 footer.append(caption,deselect);
 tile.append(footer);
 return tile;
}

function selectionSuggestionsChanged() {
 if (!selectionDialog.open) return false;
 selectedPhotosEdited=true;
 if (selectedPhotoViewerContext) selectedPhotoRefreshAfterViewer=true;
 return true;
}

selectionDialog.addEventListener('close',()=>{
 ++selectedPhotoSerial;
 selectedPhotoContext=null;
 selectedPhotoMetadata.clear();
 if (selectedPhotosEdited) refreshDraftSuggestions();
});
$('viewer').addEventListener('close',()=>{
 setViewerOpenStatus();
 if (!selectedPhotoViewerContext) return;
 selectedPhotoViewerContext=null;
 if (selectedPhotoRefreshAfterViewer && selectionDialog.open) loadSelectedPhotos(selectedPhotoOffset,true,0);
 selectedPhotoRefreshAfterViewer=false;
});
