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

async function openMatchReview(period='all',initial='',initialOffset=0){
 const job=data.job;
 let target=initial,offset=Number.isSafeInteger(initialOffset)&&initialOffset>=0?initialOffset:0;
 const {range}=matchWorkspace.navigation('matched',value=>openLikelyGroups(value));
 let dirty=false,jumping=false,request=0,sidePanel;
 const pendingBySet=new Map();
 matchWorkspace.tools.open=false;
 matchWorkspace.closeDrawer();
 matchWorkspace.mount(matchedDialog,()=>{
  ++request;sidePanel?.dispose();
  if(dirty&&!jumping&&!matchWorkspace.active&&view&&job===data.job)
   open(currentKind,currentId,offset,false).then(related).catch(e=>toast(e.message));
 });
 matchedDialog.replaceChildren();
 const bar=el('div',undefined,'match-bar'),title=el('h2','Review matched photos');
 const close=button('Back to groups',()=>task(()=>openLikelyGroups('shoots')));
 bar.append(button('Sets',()=>matchWorkspace.browse(),'small match-mobile-nav'),title,close);
 matchWorkspace.setQueue([],-1,()=>{},range);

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
  sidePanel?.dispose();
  matchedDialog.querySelector('.match-footer')?.remove();
  matchWorkspace.side(false);
  try{page=await api('match-review',{job,period,target,offset,suggestions:true,previous_session:pendingBySet.get(target)?.session})}
  catch(e){status.textContent=e.message;body.replaceChildren(button('Retry',()=>task(render)));matchWorkspace.right.replaceChildren();return}
  if(n!==request||!matchedDialog.isConnected)return;
  target=page.target||'';offset=page.offset;
  const tools=el('div',undefined,'match-tools'),which=el('select');
  which.setAttribute('aria-label','Match history');
  which.add(new Option('All matches','all'));which.add(new Option('Latest batch','latest'));which.value=period;
  which.onchange=()=>task(async()=>{period=which.value;target='';offset=0;await render()});
  range.querySelector('.period')?.remove();
  const periodLabel=el('label','Show','period');periodLabel.append(which);range.append(periodLabel);
  const current=page.sets.findIndex(g=>g.id===target);
  async function pick(i){
   target=page.sets[i].id;offset=0;
   await render();
   matchedDialog.scrollTop=body.scrollTop=0;
  }
  matchWorkspace.setQueue(page.sets,current,pick,range);
  rememberReview('matched',target,period==='latest',!page.sets.some(g=>g.reviewed<g.count),offset);
  const done=page.sets.reduce((sum,g)=>sum+g.reviewed,0);
  const progress=el('progress');progress.max=page.total||1;progress.value=done;
  progress.setAttribute('aria-label','Matched photos reviewed');
  const summary=el('div',undefined,'review-meter');
  summary.append(el('small',done+' / '+page.total+' photos reviewed'),progress);
  periodLabel.append(summary);
  const undo=button('Undo last review',()=>task(async()=>{
   const restored=data.state.undo?.id;
   await mutate('undo');dirty=true;
   if(restored&&restored!==target){target=restored;offset=0}
   await render();
  }));
  const continueReview=button('Review suggested shoots',()=>task(()=>openLikelyGroups('shoots')),'primary');
  if(data.state.undo?.match_review)tools.append(undo);
  body.replaceChildren(tools);
  matchWorkspace.right.replaceChildren();
  if(!page.sets.length){
   tools.append(continueReview);
   status.textContent='No current matches in this view.';
   body.append(el('p',period==='latest'?'Try All matches or open Suggested shoots.':'Try Suggested shoots to review unassigned photos.'));
   return;
  }
  const selected=page.sets[current];
  const prev=button('Previous Set',()=>task(()=>pick(current-1)),'small');
  const next=button('Next Set',()=>task(()=>pick(current+1)),'small');
  prev.disabled=current===0;next.disabled=current+1===page.sets.length;
  const upcoming=[...page.sets.slice(current+1),...page.sets.slice(0,current)].find(g=>g.reviewed<g.count);
  const pendingSet=page.sets.indexOf(upcoming);
  tools.prepend(el('h3',selected.name),prev,next);
  if(pendingSet>=0&&selected.reviewed===selected.count)
   tools.append(button('Next unreviewed',()=>task(()=>pick(pendingSet)),'primary'));
  tools.append(button('Open full Set',()=>task(async()=>{jumping=true;matchWorkspace.leave();$('setsTab').click();await open('set',target)})));
  tools.append(button('Compare with another Set',()=>task(()=>openSplitReview(target,()=>openMatchReview(period,target)))));
  tools.querySelector('h3').title=selected.name;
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
  const footer=el('div',undefined,'match-tools match-footer');
  const pending=page.photos.filter(i=>!i.reviewed).map(i=>i.id);
  async function advance(decline){
   if(n!==request)return;
   const ids=[...state.selected];
   if(decline&&ids.length)return;
   const result=decline
    ?await mutate('remove',{target,ids:pending,match_review:true,decline_draft:true})
    :ids.length
     ?await mutate('approve_likely',{session:page.session,key:page.session,target,ids,keep_matches:pending})
     :await mutate('confirm_matches',{target,ids:pending,match_review:true});
   if(!result)return;
   dirty=true;
   pendingBySet.delete(target);
   if(!decline&&selected.count-selected.reviewed>pending.length){
    offset=offset+24<page.count?offset+24:0;
   }else{target=upcoming?.id||'';offset=0}
   await render();body.scrollTop=0;
   toast(decline?'Draft returned to unmatched':ids.length?'Kept matches and added '+ids.length+' to '+selected.name:'Kept matches in '+selected.name);
  }
  const keep=button('',()=>task(()=>advance(false)),'primary');
  const decline=button('Return whole draft',()=>task(()=>advance(true)));
  decline.title='Return these photos to unmatched. They stay available for manual review.';
  if(pending.length)footer.append(keep);
  if(page.can_decline&&pending.length===page.count)footer.append(decline);
  if(done===page.total)footer.append(continueReview);
  if(page.count>24){
   const prev=button('Previous page',()=>task(async()=>{offset-=24;await render()}));
   const next=button('Next page',()=>task(async()=>{offset+=24;await render()}));
   prev.disabled=!offset;next.disabled=offset+24>=page.count;footer.append(prev,el('small',Math.floor(offset/24)+1+' / '+Math.ceil(page.count/24)),next);
  }
  status.before(footer);
  status.textContent=selected.reviewed+' of '+selected.count+' reviewed in this Set · '+page.total+' matched photos across '+page.sets.length+' Sets';
  const more=button('Suggested photos',()=>matchWorkspace.side(true),'small match-mobile-related');
  tools.append(more);
  const state=pendingBySet.get(target)||{target,selected:new Set(),known:new Map()};
  pendingBySet.set(target,state);
  if(!page.retained&&state.selected.size){
   state.selected.clear();toast('Refresh the suggestions and recheck your choices for this Set.');
  }
  state.session=page.session;
  const header=el('div',undefined,'suggested-head');
  const mode=el('select');mode.setAttribute('aria-label','Matched suggestion mode');
  mode.add(new Option('Photoshoot','photoshoot'));mode.add(new Option('Outfit','outfit'));
  mode.value=suggestionMode();mode.onchange=()=>{setSuggestionMode(mode.value);sidePanel.schedule()};
  const picked=el('div',undefined,'matched-picks');
  const add=button('Add to Set',()=>task(async()=>{
   if(n!==request||!state.selected.size)return;
   const ids=[...state.selected];
   const result=await mutate('approve_likely',{session:page.session,key:page.session,target,ids});
   if(!result)return;
   dirty=true;state.reference='';state.selected.clear();await render();toast('Added '+ids.length+' to '+selected.name);
  }),'primary');
  add.disabled=true;
  const clear=button('Clear',()=>{state.selected.clear();updatePicked()},'quiet small');
  clear.disabled=true;header.append(mode,add,clear,picked);
  function updatePicked(){
   const ids=[...state.selected];
   const morePages=selected.count-selected.reviewed>pending.length;
   const action=ids.length?'Keep + add '+ids.length:page.count>24?'Keep page':'Keep Set';
   keep.textContent=action+(morePages||upcoming?' & next':'');
   keep.title='Keep the '+pending.length+' unreviewed matches shown here'+(ids.length?' and add the checked suggestions':'');
   decline.disabled=ids.length>0;
   add.textContent='Add to Set ('+ids.length+')';
   add.disabled=clear.disabled=!ids.length;
   picked.replaceChildren();
   for(const id of ids){
    const remove=button('',()=>{state.selected.delete(id);updatePicked()});
    remove.title='Uncheck '+state.known.get(id).name;remove.setAttribute('aria-label',remove.title);
    const im=el('img');im.src=imageURL(id,110);im.alt='';remove.append(im);picked.append(remove);
   }
   for(const box of matchWorkspace.right.querySelectorAll('[data-candidate]'))box.checked=state.selected.has(box.value);
  }
  function tile(photo,list,previewOnly=false){
   state.known.set(photo.id,photo);
   const figure=el('figure',undefined,'match-photo'),zoom=button('',()=>openPhoto(photo,list),'likely-enlarge');
   const im=el('img');im.loading='lazy';im.src=imageURL(photo.id,600);im.alt=photo.name;zoom.append(im);figure.append(zoom);
   if(previewOnly)return figure;
   const row=el('div',undefined,'match-card-tools'),label=el('label'),box=el('input');
   box.type='checkbox';box.value=photo.id;box.dataset.candidate='1';box.disabled=!!photo.unavailable_reason;
   box.checked=state.selected.has(photo.id);
   box.setAttribute('aria-label','Select suggested photo '+photo.name);
   box.onchange=()=>{if(box.checked)state.selected.add(photo.id);else state.selected.delete(photo.id);updatePicked()};
   label.append(box,document.createTextNode(box.disabled?'Assigned':'Select'));
   label.title=photo.unavailable_reason||photo.reason||photo.name;
   const pin=button('◎',()=>sidePanel.reference(photo.id),'match-reference');
   pin.title='Use this photo for suggestions';pin.setAttribute('aria-label','Use '+photo.name+' for suggestions');
   pin.dataset.photo=photo.id;pin.setAttribute('aria-pressed',String(state.reference===photo.id));
   row.append(label,pin);figure.append(row);
   if(photo.unavailable_reason)figure.append(el('small',photo.unavailable_reason,'muted'));
   const source=photo.source_key;
   if(source)figure.append(button('View in Posts',()=>task(()=>openInPosts(source,photo.id)),'small quiet likely-source'));
   return figure;
  }
  sidePanel=groupRelatedPanel({
   request:{job,scope:data.scope,session:page.session,key:page.session},state,
   current:()=>n===request&&matchedDialog.isConnected,updatePosts:()=>{},
   tile,preview:(p,list)=>tile(p,list,true),openPost:(p,id)=>task(()=>openInPosts(p,id)),
   useSet:id=>{jumping=true;matchWorkspace.leave();pickOrganizerSet(id)},
   onResults:r=>{more.textContent='Suggested photos ('+r.total+')'}
  });
  const sideHead=matchWorkspace.right.querySelector('.right-head');
  sideHead.querySelector('h2').textContent='Suggested photos';
  sideHead.append(header);
  updatePicked();sidePanel.schedule();

 }
 await render();
}
