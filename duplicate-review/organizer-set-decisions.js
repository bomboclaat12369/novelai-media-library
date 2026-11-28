// Membership and the decision to import a Set have separate controls.
let applyPendingSetDetails=null;
(()=>{
 const filter=$('setFilter'),reviewOption=new Option('Sets under review','under_review');
 const sort=$('setSort');
 sort.querySelector('[value="updatedDesc"]').textContent='Recently updated';
 const byName=(a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:'base'});
 const byRecent=(a,b)=>(b.recent_updated||0)-(a.recent_updated||0)||byName(a,b);
 filter.add(reviewOption,1);
 if(localStorage.getItem('organizer-setFilter')==='under_review')filter.value='under_review';

 const saveHeld=button('Save for review',()=>task(()=>submitOrganizerSet(true)));
 saveHeld.id='saveForReview';
 saveHeld.title='Keep this shoot together in Workbench until you promote it';
 $('save').after(saveHeld);

 const change=button('Confirm Set and hold for review',()=>task(async()=>{
  const group=data.sets.find(g=>g.id===currentId);if(!group)return;
  await mutate('set_review',{target:group.id,under_review:!group.under_review});
  await open('set',group.id,offset,false);
  toast(group.under_review?'Promoted. This Set is eligible for Import to library.':'Set confirmed. Find it in Sets → Sets under review.');
 }));
 change.id='setReviewStatus';change.classList.add('hidden');$('editSetColors').before(change);
 const previousControls=controls;
 controls=function(){
  previousControls();
  const retryHeld=pendingSetSave?.holdForReview;
  saveHeld.disabled=busy||(!retryHeld&&$('save').disabled)||pendingSetSave?.holdForReview===false;
  saveHeld.textContent=retryHeld?'Retry Set save':'Save for review';
  const group=currentKind==='set'&&data?.sets.find(g=>g.id===currentId);
  change.classList.toggle('hidden',!group);change.disabled=busy||!view;
  change.textContent=group?.under_review?'Promote to regular Set':'Confirm Set and hold for review';
  change.title=group?.library_id?'Applies to this Workbench draft. Previously imported photos keep their Library placement.':'Sets under review stay in Workbench until promoted.';
 };
 const previousRenderSets=renderSets;
 renderSets=function(target){
  previousRenderSets(target);
  const destination=$('target'),options=new Map([...destination.options].map(option=>[option.value,option]));
  const selected=destination.value;
  const groups=sort.value==='updatedDesc'?data.sets.slice().sort(byRecent):data.sets;
  for(const group of groups){
   const option=options.get(group.id);
   if(!option)continue;
   if(group.under_review)option.textContent+=' · under review';
   if(sort.value==='updatedDesc')destination.append(option);
  }
  destination.value=selected;
 };
 sort.addEventListener('change',()=>{if(data)renderSets()});
 const previousFiltered=filtered;
 filtered=function(){
  if(tab!=='sets')return previousFiltered();
  if(filter.value!=='under_review'){
   const rows=previousFiltered().filter(g=>!g.under_review);
   return sort.value==='updatedDesc'?rows.sort(byRecent):rows;
  }
  const search=$('search').value.trim().toLowerCase(),mode=$('setSort').value;
  const rows=data.sets.filter(g=>g.under_review&&[g.name,...(g.colors||[])].join(' ').toLowerCase().includes(search));
  if(mode==='nameAsc'||mode==='nameDesc')rows.sort((a,b)=>(mode==='nameAsc'?1:-1)*byName(a,b));
  else if(mode==='updatedDesc')rows.sort(byRecent);
  else if(['createdAsc','createdDesc'].includes(mode)){
   const direction=mode==='createdAsc'?1:-1;
   rows.sort((a,b)=>{const x=Number(a.created)||0,y=Number(b.created)||0;return !x||!y?(!!y-!!x)||byName(a,b):direction*(x-y)||byName(a,b)});
  }
  return rows;
 };

 const previousRestore=restoreSession;
 restoreSession=function(){
  const ui=previousRestore(),address=new URL(location.href);
  renderSets();
  if(address.searchParams.get('setList')!=='under_review')return ui;
  $('search').value='';$('setsTab').click();filter.value='under_review';
  filter.dispatchEvent(new Event('change',{bubbles:true}));
  const first=filtered()[0];if(first){currentKind='set';currentId=first.id;offset=0}
  address.searchParams.delete('setList');history.replaceState(null,'',address);
  return {...ui,gridScroll:0,navScroll:0};
 };

 // The same details editor can stage fields for a likely group until approval.
 const originalOpen=openColors,originalSave=$('saveSetColors').onclick;
 openColors=function(target=''){
  applyPendingSetDetails=null;originalOpen(target);
  const group=target&&data.sets.find(g=>g.id===target);
  if(group){
   const format=seconds=>new Date(seconds*1000).toLocaleString();
   $('setDates').textContent='Created: '+(group.display_created?format(group.display_created):'Not recorded')+
    (group.recent_updated?' · Last modified: '+format(group.recent_updated):'');
  }
 };
 $('colorDetails').addEventListener('close',()=>{applyPendingSetDetails=null});
 $('saveSetColors').onclick=event=>{
  if(!applyPendingSetDetails)return originalSave(event);
  return task(async()=>{
   const name=$('setEditName').value.trim();
   if(!name||name.length>250)throw Error('Give the Set a name (up to 250 characters).');
   const colors=[...new Set($('setColors').value.split(',').map(s=>s.trim()).filter(Boolean))];
   if(colors.length>50||colors.some(c=>c.length>150))throw Error('Use up to 50 color descriptors, each at most 150 characters.');
   const details={name,colors,categories:chosenCategories(),favorite:$('setFavorite').checked};
   if(colorTarget)details.in_purgatory=$('setPurgatory').checked;
   applyPendingSetDetails(details);$('colorDetails').close();
  });
 };
})();
