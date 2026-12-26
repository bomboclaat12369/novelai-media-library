// Per-collection presentation state. No scans or changes to set membership.
let sessionReady=false,sessionTimer,sessionFlight=Promise.resolve(),unassignedOnly=false,hideAssigned=false;
function hideAssignedControl(afterChange){
 const label=el('label',undefined,'hide-assigned'),input=el('input');input.type='checkbox';
 input.checked=hideAssigned;input.dataset.hideAssigned='1';
 input.onchange=()=>task(async()=>{
  hideAssigned=input.checked;syncAssignedFilter();afterChange?.();await saveSession();
  if(view){
   const grid=$('grid'),top=grid.getBoundingClientRect().top;
   const first=[...grid.querySelectorAll('.card')].find(c=>c.getBoundingClientRect().bottom>top);
   await open(currentKind,currentId,offset,false,first?.dataset.id||view.images[0]?.id||'','position');
  }
  await related();
 });
 label.append(input,document.createTextNode('Hide photos already in Sets'));return label;
}
function syncAssignedFilter(){
 for(const input of document.querySelectorAll('[data-hide-assigned]'))input.checked=hideAssigned;
 $('unassignedOnly').checked=hideAssigned||unassignedOnly;
}
const galleryAssignedFilter=hideAssignedControl();
$('order').after(galleryAssignedFilter);
const galleryFilterControls=controls;
controls=function(){
 galleryFilterControls();
 galleryAssignedFilter.hidden=!['post','source_gallery','all_images','unmatched','unsorted','up_next'].includes(currentKind);
 galleryAssignedFilter.firstChild.disabled=busy;
 $('unassignedOnly').disabled=busy||hideAssigned;
};
const sessionKey=()=>data?.scope?'organizer-session:'+data.scope:null;
// The bookmark and unfinished inputs expire together. Always resolve a fresh queue.
const reviewLists={matched:'matched Sets',shoots:'suggested shoots',started:'additions',closest:'closest matches',
 broader:'post order',partial:'partial Sets',filmstrip:'post filmstrip',batch:'batch review',pairs:'photo pairs'};
let reviewPlace=null;
function reviewStamp(){
 return JSON.stringify([data.job,data.scope,data.state.revision,data.image_revision,data.match_stills,data.match_analyzed,suggestionMode()]);
}
function rememberReview(list,key,latest=false,finished=false,offset=0){
 if(!finished&&!key)return;
 const stamp=reviewStamp(),last=reviewPlace?.stamp===stamp?reviewPlace:null;
 reviewPlace={list,key:key||'',latest,finished,stamp,offset,visited:Math.max(Date.now(),(last?.visited||0)+1),
  shootDrafts:Array.isArray(last?.shootDrafts)?last.shootDrafts:[],
  shootsDone:list==='shoots'?finished:!!last?.shootsDone,additionsDone:list==='started'?finished:!!last?.additionsDone};
 scheduleSession();
}
function shootDraft(key){
 if(reviewPlace?.stamp!==reviewStamp()||!Array.isArray(reviewPlace.shootDrafts))return;
 return reviewPlace.shootDrafts.find(d=>d?.key===key);
}
function rememberShootDraft(key,draft){
 if(reviewPlace?.list!=='shoots'||reviewPlace.key!==key||reviewPlace.stamp!==reviewStamp())return;
 const previous=shootDraft(key);
 if(!draft&&!previous)return;
 const others=reviewPlace.shootDrafts.filter(d=>d&&d.key!==key);
 reviewPlace={...reviewPlace,visited:Math.max(Date.now(),reviewPlace.visited+1),
  shootDrafts:draft?[draft,...others]:others};
 scheduleSession();
}
function reviewBookmark(){
 if(!reviewPlace?.key||reviewPlace.finished||reviewPlace.stamp!==reviewStamp())return null;
 return reviewPlace;
}
function pendingMatchedSets(){
 return data.sets.filter(g=>{
  if(!g.auto_members?.length)return false;
  const reviewed=new Set(g.auto_reviewed),members=new Set(g.members);
  return g.auto_members.some(id=>members.has(id)&&!reviewed.has(id));
 });
}
// The shortcut opens existing review surfaces. Only an explicit first-pass
// match can start analysis here. Duplicate checks and transfers stay manual.
function collectionStep(state){
 const a=state.auto||{},batch=a.batch;
 if(data.pending_receipt&&!state.running&&!batch?.running)return {label:'Check last import',action:'import'};
 if(state.running||batch?.running)return {label:'View download progress',action:'downloads'};
 if(batch?.paused)return {label:'Resume in Downloads',action:'downloads'};
 if(a.counts?.checking||batch?.screen_error)return {label:'Check duplicates in Downloads',action:'downloads'};
 if(a.pairs)return {label:'Review duplicates ('+a.pairs+')',action:'duplicates'};
 if(a.counts?.duplicate)return {label:'Check duplicates in Downloads',action:'downloads'};
 const resume=reviewBookmark();
 if(resume)return {label:'Resume '+reviewLists[resume.list],action:'resume'};
 const pending=pendingMatchedSets().length;
 if(pending)return {label:'Review matched Sets ('+pending+')',action:'matched'};
 const missing=data.match_stills-data.match_analyzed;
 const last=reviewPlace?.stamp===reviewStamp()?reviewPlace:null;
 if(!data.sets.length&&data.match_remaining>1&&(missing||!last?.shootsDone))
  return {label:missing?'Analyze and match photos':'Find draft Sets',action:'first'};
 if(data.match_remaining>1&&!last?.shootsDone)
  return {label:'Review suggested shoots',action:'shoots'};
 if(data.match_remaining&&data.sets.length&&!last?.additionsDone)
  return {label:'Check Set additions',action:'started'};
 if(data.individuals?.length||data.sets.some(g=>g.saved&&g.count&&(g.applied_partial||g.purgatory_edited||
    !(g.under_review?g.review_applied_at:g.applied_at)||g.updated>(g.under_review?g.review_applied_at:g.applied_at))))
  return {label:'Preview Library import',action:'import'};
 if(!data.match_stills&&!data.sets.length&&!data.posts.length){
  if(batch?.rows?.some(r=>r.phase==='Stopped'||r.failed_posts>0))
   return {label:'Review stopped downloads',action:'downloads'};
  if(!a.sources?.length)return {label:'Add download sources',action:'downloads'};
  if(!batch||a.sources.some(s=>!batch.rows?.some(r=>r.url===s.url)))
   return {label:'Start download in Downloads',action:'downloads'};
 }
 return null;
}
let intakeStatus=null;
const nextStep=button('',()=>{
 if(!sessionReady||busy||!data?.job||intakeStatus?.job!==data.job||data.progress.running||data.inventory_running)return;
 const step=collectionStep(intakeStatus.state);
 if(!step||step.action!==nextStep.dataset.action)return;
 if(step.action==='downloads')return $('openDownloads').click();
 if(step.action==='duplicates')return document.dispatchEvent(new Event('review-post-duplicates'));
 if(step.action==='import')return $('applyDrafts').click();
 if(step.action!=='first')return task(()=>openAutoSets(step.action));
 task(async()=>{
  const job=data.job;
  const revision=data.state.revision;
  await refresh();
  if(revision!==data.state.revision||draftSerial!==(data.state.draft_serial||0))
   return toast('Draft changed in another window. Reopen this collection before matching.');
  const state=await api('download-status',{job});
  setIntakeStatus(job,state);
  if(job!==data.job||collectionStep(state)?.action!=='first'||data.progress.running)
   return toast('The collection changed. Check the current step before matching.');
  await openAutoSets(undefined,undefined,true);
 });
},'small');
nextStep.id='collectionNext';nextStep.hidden=true;
$('search').before(nextStep);
function setIntakeStatus(job,state){
 if(job!==data?.job)return;
 intakeStatus={job,state};
 drawCollectionStep();
}
function drawCollectionStep(){
 const step=data?.job&&intakeStatus?.job===data.job&&!data.inventory_running&&!data.progress.running&&collectionStep(intakeStatus.state);
 nextStep.hidden=!step;
 if(!step)return;
 nextStep.disabled=busy||!sessionReady;
 nextStep.dataset.action=step.action;
 nextStep.textContent=step.label+' →';
 nextStep.title=step.action==='first'?'Analyze photos and create draft Sets for your review. Nothing is imported.':
  step.action==='resume'?'Return to the last review. Unfinished shoot choices still need approval.':step.label;
}
const collectionControls=controls;
controls=function(){collectionControls();drawCollectionStep()};
function cachedSession(){
 try{return JSON.parse(localStorage.getItem(sessionKey())||'null')}catch{return null}
}
function latestReview(...places){
 const stamp=reviewStamp();
 return places.filter(p=>p?.stamp===stamp&&Object.hasOwn(reviewLists,p.list)&&typeof p.key==='string')
  .sort((a,b)=>(b.visited||0)-(a.visited||0))[0]||null;
}
function captureSession(){
 const ui={savedAt:Date.now(),tab,limit,columns:Number($('columns').value),sidebarWidth:sidebarWidth||defaultSidebarWidth(),
  highlight:$('workspace').classList.contains('highlight-unassigned'),relatedVisible:$('workspace').classList.contains('show-related'),
  sidebarSet:sidebarSet||'',sidebarOffset,relatedOffset,unassignedOnly,hideAssigned,
  gridScroll:$('grid').scrollTop,navScroll:document.querySelector('.workspace>nav').scrollTop,suggestionsScroll:$('suggestions').scrollTop};
 for(const id of ['search','sourceFilter','filter','postSort','setFilter','setSort','order'])ui[id]=$(id).value;
 if(view)ui.view={kind:currentKind,id:currentId,offset};
 // Closing an idle window updates layout, never the time of its last review.
 const place=latestReview(reviewPlace,data.state.ui?.match,cachedSession()?.match);
 if(place)ui.match=place;
 return ui;
}
function saveSession(leaving=false){
 clearTimeout(sessionTimer);if(!sessionReady||!data?.job)return Promise.resolve();
 const ui=captureSession(),payload={job:data.job,ui};
 try{if(sessionKey())localStorage.setItem(sessionKey(),JSON.stringify(ui))}catch{}
 if(leaving){fetch('/api/organizer/session',{method:'POST',keepalive:true,headers:{'X-Review-Token':TOKEN,'Content-Type':'application/json'},body:JSON.stringify(payload)}).catch(()=>{});return Promise.resolve()}
 sessionFlight=sessionFlight.catch(()=>{}).then(()=>api('session',payload));return sessionFlight;
}
function scheduleSession(){if(!sessionReady)return;clearTimeout(sessionTimer);sessionTimer=setTimeout(()=>saveSession().catch(e=>toast(e.message)),250)}
function restoreSession(){
 draftSerial=data.state.draft_serial||0;
 const server=data.state.ui||{},cached=cachedSession();
 const ui=cached&&Number(cached.savedAt)>Number(server.savedAt||0)?cached:server;
 reviewPlace=latestReview(server.match,cached?.match);
 tab=ui.tab==='sets'?'sets':ui.tab==='posts'?'posts':tab;
 for(const id of ['search','sourceFilter','filter','postSort','setFilter','setSort','order'])if(typeof ui[id]==='string'){
  if(id==='search'||[...$(id).options].some(o=>o.value===ui[id]))$(id).value=ui[id];
 }
 limit=Math.max(80,Number(ui.limit)||80);
 if(ui.columns){$('columns').value=Math.max(2,Math.min(8,ui.columns));$('grid').style.setProperty('--cols',$('columns').value)}
 if(typeof ui.highlight==='boolean')applyHighlight(ui.highlight);
 if(ui.sidebarWidth){sidebarWidth=ui.sidebarWidth;applySidebarWidth()}
 $('workspace').classList.toggle('show-related',!!ui.relatedVisible);
 sidebarSet=data.sets.some(g=>g.id===ui.sidebarSet)?ui.sidebarSet:null;
 sidebarOffset=Number(ui.sidebarOffset)||0;relatedOffset=Number(ui.relatedOffset)||0;
 unassignedOnly=ui.unassignedOnly===true;hideAssigned=ui.hideAssigned===true;syncAssignedFilter();
 if(ui.view){currentKind=ui.view.kind;currentId=ui.view.id;offset=Number(ui.view.offset)||0}
 return ui;
}
async function restoreScroll(ui){
 await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
 $('grid').scrollTop=ui.gridScroll||0;document.querySelector('.workspace>nav').scrollTop=ui.navScroll||0;$('suggestions').scrollTop=ui.suggestionsScroll||0;
}
$('unassignedOnly').onchange=()=>task(async()=>{
 unassignedOnly=$('unassignedOnly').checked;relatedOffset=0;sidebarSet=null;++sidebarSerial;
 await related();$('suggestions').scrollTop=0;await saveSession();
});
// Event listeners run after the existing controls, and async navigation also saves on completion.
for(const event of ['input','change','click','pointerup','keyup'])document.addEventListener(event,e=>{
 if(e.target.closest('header,nav,main,.right'))scheduleSession();
});
for(const target of [$('grid'),document.querySelector('.workspace>nav'),$('suggestions')])target.addEventListener('scroll',scheduleSession,{passive:true});
addEventListener('pagehide',()=>saveSession(true));
document.addEventListener('visibilitychange',()=>{if(document.hidden)saveSession(true)});
