// Automatic memberships are persisted in the same Set records as manual work.
const matchedDialog=el('section');
matchedDialog.id='matchedDialog';
matchedDialog.setAttribute('aria-label','Review matched photos');
const matchStyles=el('style');
matchStyles.textContent=`
 #matchedDialog{width:min(1050px,94vw);height:auto;max-height:88vh;padding:0}
 #matchedDialog h2,#matchedDialog h3{margin:0}
 .match-bar,.match-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
 .match-bar{padding:16px 20px;border-bottom:1px solid var(--line);justify-content:space-between}
 .match-body{padding:14px 20px;overflow:auto;max-height:64vh}
 .match-tools{margin-bottom:12px}.match-tools select{max-width:100%}
 .match-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:12px}
 .match-photo{margin:0;padding:7px;border:1px solid var(--line);border-radius:8px;min-width:0}
 .match-photo>button:first-child,.match-photo>.likely-enlarge{display:block;width:100%;padding:0;background:#0c1015;border:0}
 .match-photo img{display:block;width:100%;height:178px;object-fit:contain}
 .match-photo figcaption{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin:6px 0}
 .match-actions{display:flex;flex-wrap:wrap;gap:4px}.match-examples{display:flex;gap:6px;margin:6px 0 12px}
 .match-examples img{height:72px;max-width:92px;object-fit:contain;display:block}
 .match-status{margin:8px 0;color:var(--muted)}
`;
document.head.append(matchStyles);

async function openMatchReview(period='all'){
 const job=data.job;
 let target='',offset=0;
 let dirty=false,jumping=false,request=0;
 matchWorkspace.tools.open=false;
 matchWorkspace.closeDrawer();
 matchWorkspace.mount(matchedDialog,()=>{
  ++request;
  if(dirty&&!jumping&&!matchWorkspace.active&&view&&job===data.job)
   open(currentKind,currentId,offset,false).then(related).catch(e=>toast(e.message));
 });
 matchedDialog.replaceChildren();
 const bar=el('div',undefined,'match-bar'),title=el('h2','Review matched photos');
 const close=button('Back to groups',()=>task(()=>openLikelyGroups()));
 bar.append(title,close);
 const body=el('div',undefined,'match-body'),status=el('p',undefined,'match-status');
 status.setAttribute('role','status');
 matchedDialog.append(bar,body,status);
 async function openInPosts(source,focus){
  jumping=true;matchWorkspace.leave();$('postsTab').click();$('order').value='original';
  await open('post',source,0,true,focus);
  if(focus&&focus!==suggestionReference)await pinSuggestion(focus);
  else await related();
 }
 async function render(){
  const n=++request;let page;
  try{page=await api('match-review',{job,period,target,offset})}catch(e){status.textContent=e.message;return}
  if(n!==request||!matchedDialog.isConnected)return;
  target=page.target||'';offset=page.offset;
  const tools=el('div',undefined,'match-tools'),which=el('select');
  which.setAttribute('aria-label','Match history');
  which.add(new Option('All matches','all'));which.add(new Option('Latest batch','latest'));which.value=period;
  which.onchange=()=>task(async()=>{period=which.value;target='';offset=0;await render()});
  tools.append(which);
  const undo=button('Undo last review',()=>task(async()=>{await mutate('undo');dirty=true;await render()}));
  if(data.state.undo?.match_review)tools.append(undo);
  body.replaceChildren(tools);
  matchWorkspace.right.replaceChildren();
  if(!page.sets.length){status.textContent='No current matches in this view.';return}
  const picker=el('select');picker.setAttribute('aria-label','Destination Set');
  for(const s of page.sets)picker.add(new Option(s.name+' · '+s.count+(s.under_review?' · under review':''),s.id));
  picker.value=target;picker.onchange=()=>task(async()=>{target=picker.value;offset=0;await render()});
  tools.append(picker,button('Open full Set',()=>task(async()=>{jumping=true;matchWorkspace.leave();$('setsTab').click();await open('set',target)})));
  tools.append(button('Compare with another Set',()=>task(()=>openSplitReview(target,()=>openMatchReview(period)))));
  const selected=page.sets.find(s=>s.id===target);
  body.append(el('h3',selected.name));
  const decision=el('div',undefined,'match-tools');
  if(selected.under_review)decision.append(el('span','Set under review'));
  if(!selected.under_review||selected.unconfirmed_in_set){
   const hold=button('Confirm Set and hold for review',()=>task(()=>setPlacement(true)));
   hold.title='Confirm the whole Set ('+selected.members+' photos) and save it under review.';
   decision.append(hold);
  }
  if(selected.under_review)decision.append(button('Promote to regular Set',()=>task(()=>setPlacement(false))));
  body.append(decision);
  if(selected.members>page.photos.length)decision.append(el('small','Whole Set · '+selected.members+' photos','muted'));
  async function setPlacement(held){
   try{await mutate('set_review',{target,under_review:held,match_review:true});dirty=true;await render()}
   catch(e){status.textContent=e.message}
  }
  const openPhoto=(photo,list)=>{
   const priorRevision=data.state.revision;
   $('viewer').addEventListener('close',async()=>{
    if(n!==request||!matchedDialog.isConnected||data.state.revision===priorRevision)return;
    const top=body.scrollTop;dirty=true;await render();body.scrollTop=top;
   },{once:true});
   for(const item of list)images.set(item.id,item);
   viewerIds=list.map(i=>i.id);viewerAt=viewerIds.indexOf(photo.id);drawViewer();$('viewer').showModal();
  };
  if(page.examples.length){
   body.append(el('small','Previously assigned photos','muted'));
   const examples=el('div',undefined,'match-examples');
   for(const item of page.examples){const b=button('',()=>openPhoto(item,page.examples)),im=el('img');im.src=imageURL(item.id,240);im.alt=item.name;b.append(im);examples.append(b)}
   body.append(examples);
  }
  async function decide(action,ids){
   try{await mutate(action,{target,ids,match_review:true});dirty=true;await render()}catch(e){status.textContent=e.message}
  }
  const grid=el('div',undefined,'match-grid');body.append(grid);
  for(const item of page.photos){
   const card=el('figure',undefined,'match-photo'),preview=button('',()=>openPhoto(item,page.photos));
   const im=el('img');im.loading='lazy';im.src=imageURL(item.id,600);im.alt=item.name;preview.append(im);
   const caption=el('figcaption',item.name);caption.title=item.name;
   const actions=el('div',undefined,'match-actions');
   for(const post of item.sources||[])if(data.posts.some(p=>p.id===post)){
    const link=button('View post',()=>task(()=>openInPosts(post,item.id)),'small quiet');
    link.title=data.posts.find(p=>p.id===post).label;actions.append(link);break;
   }
   if(item.reviewed)actions.append(el('small','Kept','muted'));
   else actions.append(button('Keep',()=>task(()=>decide('confirm_matches',[item.id]))));
   if(item.removable)actions.append(button(item.other_membership?'Remove from draft':'Return to unmatched',()=>task(()=>decide('remove',[item.id]))));
   else actions.append(el('small','In Library','muted'));
   card.append(preview,caption,actions);grid.append(card);
  }
  const footer=el('div',undefined,'match-tools');
  const pending=page.photos.filter(i=>!i.reviewed).map(i=>i.id);
  if(pending.length)footer.append(button('Keep all on this page',()=>task(()=>decide('confirm_matches',pending))));
  if(page.count>24){
   const prev=button('Previous page',()=>task(async()=>{offset-=24;await render()}));
   const next=button('Next page',()=>task(async()=>{offset+=24;await render()}));
   prev.disabled=!offset;next.disabled=offset+24>=page.count;footer.append(prev,el('small',Math.floor(offset/24)+1+' / '+Math.ceil(page.count/24)),next);
  }
  body.append(footer);
  status.textContent=selected.reviewed+' of '+selected.count+' reviewed in this Set · '+page.total+' matched photos across '+page.sets.length+' Sets';
  const back=button('Back to matched photos',()=>matchWorkspace.side(false),'small match-mobile-related');
  const head=el('div',undefined,'right-head'),area=el('div',undefined,'match-related-list');
  head.append(back,el('h2','Find the rest'));matchWorkspace.right.replaceChildren(head,area);
  tools.append(button('Find the rest',()=>matchWorkspace.side(true),'small match-mobile-related'));
  async function showRelated(at){
   const result=await api('related',{job,scope:data.scope,target,ids:[],offset:at,suggestion_mode:suggestionMode(),unassigned_only:hideAssigned||unassignedOnly});
   if(n!==request||!area.isConnected)return;
   const openSet=id=>task(async()=>{jumping=true;matchWorkspace.leave();$('setsTab').click();await open('set',id)});
   paintRelatedResults(area,result,{inline:true,only:hideAssigned||unassignedOnly,
    disableUse:g=>g.in_purgatory,viewSet:openSet,useSet:id=>{if(!busy){jumping=true;matchWorkspace.leave();pickOrganizerSet(id)}},
    openPost:p=>task(()=>openInPosts(p.id,p.anchor_id)),goPage:pos=>task(()=>showRelated(pos)),
    tile:(photo,list)=>{
     const tile=el('figure',undefined,'match-photo'),zoom=button('',()=>openPhoto(photo,list),'likely-enlarge');
     if(photo.sets?.length){
      tile.classList.add('assigned');
      const band=el('div',undefined,'likely-membership');
      for(const name of photo.sets)band.append(el('span','In '+name));
      tile.append(band);
     }
     const im=el('img');im.loading='lazy';im.src=imageURL(photo.id,600);im.alt=photo.name;zoom.append(im);tile.append(zoom);
     const source=photo.sources.find(id=>data.posts.some(p=>p.id===id));
     if(source)tile.append(button('View in Posts',()=>task(()=>openInPosts(source,photo.id)),'small quiet'));
     return tile;
    }});
  }
  area.textContent='Finding related photos…';
  showRelated(0).catch(error=>{if(area.isConnected)area.textContent=error.message});
 }
 await render();
}
