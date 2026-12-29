// Review sampled timestamps without changing the saved reference or membership.
async function openVideoQueue(review=null){
 if(!review)await saveDraft();
 const context={job:data.job,scope:data.scope};
 const dialog=el('dialog',undefined,'video-match');
 dialog.setAttribute('aria-label','Video set matching');
 const style=el('style',`
 dialog.video-match[open]{width:min(97vw,2060px);max-width:98vw;height:94vh;max-height:96vh;padding:0;display:grid;grid-template-rows:auto auto minmax(0,1fr) auto;overflow:hidden;background:#10151c;color:#edf2f7;border:1px solid #384452;border-radius:14px}
 .video-match .vm-bar,.video-match .vm-actions{display:flex;align-items:center;flex-wrap:wrap;gap:9px;padding:13px 18px;border-bottom:1px solid #33404e}
 .video-match .vm-actions{border-top:1px solid #33404e;border-bottom:none}
 .video-match h2,.video-match h3,.video-match p{margin:0}
 .video-match .vm-fill{flex:1;min-width:0;overflow-wrap:anywhere}
 .video-match .vm-body{display:grid;grid-template-columns:clamp(208px,20%,345px) minmax(0,1fr) minmax(0,1fr);min-height:0}
 .video-match .vm-side,.video-match .vm-pane{padding:14px;min-height:0;overflow:auto;border-right:1px solid #2b3543}
 .video-match .vm-side{background:#141b24;padding:9px}
 .video-match .vm-side button{display:block;text-align:left;width:100%;white-space:normal;overflow-wrap:anywhere;margin:4px 0;background:transparent;padding:10px;border-color:transparent}
 .video-match .vm-side small{display:block;color:#aabaca;margin-top:6px}
 .video-match .vm-side .matched small{color:#81dabc}
 .video-match .vm-side .check small,.video-match .vm-check{color:#f4ca85}
 .video-match .vm-side .failed small,.video-match .vm-error{color:#ffba94}
 .video-match [aria-pressed=true],.video-match .vm-side [aria-pressed=true]{border-color:#e8c58a;background:#302a22;color:#ffdc9e}
 .video-match .vm-pane{display:flex;flex-direction:column;gap:12px;min-width:0}
 .video-match .vm-visual{flex:1;min-height:180px;position:relative;background:#090d12;border-radius:8px;overflow:hidden}
 .video-match .vm-visual>img,.video-match video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
 .video-match .vm-row{display:flex;gap:7px;align-items:center;flex-wrap:wrap}
 .video-match .vm-muted{color:#acb9c9;font-size:13px;overflow-wrap:anywhere}
 .video-match .vm-results{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:5px}
 .video-match .vm-results button{min-width:0;padding:3px;display:grid;gap:4px}
 .video-match .vm-results img{width:100%;height:clamp(60px,10vh,132px);object-fit:contain;background:#090d12}
 .video-match .vm-results span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px}
 .video-match .vm-muted.vm-error{color:#ffba94}
 .video-match .vm-title{font-size:16px;font-weight:650;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
 .video-match .vm-thumbs{display:flex;gap:7px;min-height:0}
 .video-match .vm-thumbs button{display:grid;justify-items:center;padding:4px;gap:4px;flex:1;max-width:145px;min-width:0}
 .video-match .vm-thumbs img{width:100%;height:clamp(55px,9vh,108px);object-fit:contain;display:block}
 .video-match .vm-empty{margin:auto;max-width:380px;text-align:center;line-height:1.65;color:#b7c4d2}
 .video-match .vm-time{color:#efca8a;font-variant-numeric:tabular-nums}
 .video-match progress{width:min(24vw,350px);accent-color:#80d7be}
 .video-match [hidden]{display:none!important}
 @media(max-width:970px){.video-match .vm-body{grid-template-columns:180px 1fr 1fr}.video-match .vm-pane{padding:7px}.video-match .vm-thumbs img{height:58px}}
 `);
 const bar=el('div',undefined,'vm-bar'),stats=el('div',undefined,'vm-bar'),layout=el('div',undefined,'vm-body');
 const left=el('div',undefined,'vm-side'),middle=el('div',undefined,'vm-pane'),right=el('div',undefined,'vm-pane');
 const actions=el('div',undefined,'vm-actions'),notice=el('div',undefined,'vm-fill vm-muted'),message=el('div',undefined,'vm-fill');
 const list=el('div'),all=el('input'),filter=el('label'),only=el('input'),matches=el('label');
 all.type=only.type='checkbox';filter.append(all,' Show assigned');matches.append(only,' Matches only');
 const video=el('video'),still=el('img'),screen=el('div',undefined,'vm-visual'),name=el('div',undefined,'vm-title'),source=el('div',undefined,'vm-muted');
 const times=el('div',undefined,'vm-thumbs'),details=el('div',undefined,'vm-row'),manual=el('div',undefined,'vm-row');
 const marker=el('strong',undefined,'vm-time'),meter=el('progress'),count=el('strong');
 const found=new Map();
 const scope=el('select');scope.setAttribute('aria-label','Matching source');
 scope.append(new Option('Media Library only','library'),new Option('Library + Workbench','both'));
 const libraryOnly=()=>scope.value==='library';
 const transfers=el('label',undefined,'vm-row'),include=el('input'),caption=el('span','Include transferred Sets');
 include.type='checkbox';
 caption.append(el('small','Checks missing Set photos in the Library · slower','vm-muted'));
 caption.lastChild.style.display='block';
 transfers.append(include,caption);
 const wider=()=>libraryOnly()&&include.checked;
 const inScope=i=>!libraryOnly()||i.library;
 let items=[],queueRevision,chosen=null,choice=null,frame=null,scan=null,timer,working=false,epoch=0;
 const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0');
 const visible=()=>items.filter(i=>inScope(i)&&(all.checked||!i.assigned)&&(!only.checked||found.get(i.id)?.choices.length));
 const itemBody=()=>({...context,id:chosen.id});
 const suggest=()=>({...itemBody(),token:scan.token,target:choice.target,seconds:frame.seconds,manual:!!choice.manual});
 const say=(s,error=false)=>{notice.textContent=s;notice.className=error?'vm-fill vm-error':'vm-fill vm-muted'};
 async function perform(fn){
  if(working)return;
  working=true;controls();
  try{await fn()}catch(e){say(e.message,true)}finally{working=false;controls()}
 }
 const run=button('Scan unassigned videos',()=>perform(()=>start(items.filter(x=>inScope(x)&&!x.assigned))),'primary');
 const one=button('Scan this video',()=>perform(()=>start([chosen])));
 const pause=button('Pause scan',()=>perform(async()=>{await api('pause',{});say('Pausing after the current frame…')}));
 const close=button('Close',()=>dialog.close());
 const next=button('Next video',()=>selectNext());
 const undo=button('Undo last match',()=>perform(async()=>{
  await api('undo',{...context,revision:data.state.revision});await refresh(true);await loadList(chosen?.id);say('Undid the last video match.');
 }));
 const approve=button('Add video to Set',()=>perform(()=>save(false)),'primary');
 const hold=button('Add and hold for review',()=>perform(()=>save(true)));
 function controls(){
  const running=!!scan?.running;
  run.textContent=scan?.paused&&!!scan.include_transferred===wider()?'Resume scan':'Scan unassigned videos';
  scope.disabled=working||running;
  transfers.hidden=!libraryOnly();include.disabled=working||running;
  run.disabled=working||!items.some(i=>inScope(i)&&!i.assigned);run.hidden=running;pause.hidden=!running;pause.disabled=working;
  one.disabled=working||running||!chosen;next.disabled=working||visible().length<2;
  approve.disabled=hold.disabled=working||running||!!stepPreview||!frame||!!chosen?.assigned||!!(choice?.photo&&!selection().size);
  hold.hidden=!!choice?.under_review;undo.hidden=!data.state.undo?.video_match;undo.disabled=working||running;
  for(const b of manual.children)b.disabled=working||running||!chosen;
  all.disabled=only.disabled=working;
  play.disabled=working||!chosen;
  close.disabled=working;
 }
 function renderList(){
  const scroll=left.scrollTop;list.replaceChildren();
  const rows=visible();count.textContent=rows.length+(rows.length===1?' video':' videos');
  for(const item of rows){
   const r=found.get(item.id),best=r?.choices[0];
   const b=button('',()=>{if(!working)select(item)});
   b.setAttribute('aria-pressed',String(item.id===chosen?.id));
   const cue=reviewCue(best,r?.choices);
   b.classList.toggle('matched',!!best&&!cue);b.classList.toggle('check',!!cue);b.classList.toggle('failed',!!r?.error);
   const label=best?[cue,best.name,fmt(playerTime(best,best.evidence[0],r)??best.evidence[0].seconds)].filter(Boolean).join(' · '):'';
   b.append(el('strong',item.name),el('small',item.assigned?'Already assigned':label||(r?.error?'Could not scan':r?'No close match':item.library?'Media Library':'Workbench')));
   list.append(b);
  }
  if(!rows.length)list.append(el('p',only.checked?'No matches in this view.':'No unassigned videos in this collection.','vm-muted'));
  left.scrollTop=scroll;controls();
 }
 function selectNext(){
  const rows=visible();select(rows[(rows.indexOf(chosen)+1)%rows.length]);
 }
 // A paused variable-rate seek can display a different frame from the scrubber time.
 function playerTime(group,e,row=found.get(chosen?.id)){
  if(!e)return null;
  if(group?.manual)return e.seconds;
  if(!Number.isFinite(row?.origin))return null;
  const seconds=e.seconds+row.origin;
  return seconds<0?null:Number(seconds.toFixed(6));
 }
 let displayed=null,watchId,stream=0,stepPreview=null;
 function clearStep(){
  if(!stepPreview)return;
  URL.revokeObjectURL(stepPreview.url);
  stepPreview=null;still.removeAttribute('src');still.alt='Matched video frame';
 }
 video.addEventListener('seeking',()=>{displayed=null});
 function watch(source){
  if(!video.requestVideoFrameCallback)return;
  watchId=video.requestVideoFrameCallback((_,info)=>{
   if(!dialog.open||source!==stream)return;
   if(!video.seeking&&video.currentSrc===video.src){
    displayed=info.mediaTime;
    if(video.paused&&!video.hidden)marker.textContent=fmt(displayed);
   }
   watch(source);
  });
 }
 function reviewTime(){
  if(stepPreview)return stepPreview.seconds;
  if(video.hidden&&frame){
   const seconds=playerTime(choice,frame);
   if(seconds==null)throw Error('Play the clip and pause on the intended frame before matching.');
   return seconds;
  }
  if(!video.requestVideoFrameCallback)throw Error('This browser cannot identify the paused frame. Choose a matched frame.');
  if(video.seeking||video.currentSrc!==video.src||!Number.isFinite(displayed))
   throw Error('Wait for the video to show a frame, or select a matched frame.');
  return displayed;
 }
 function select(item){
  rememberComparison();
  browseAll=false;
  if(watchId!=null)video.cancelVideoFrameCallback(watchId);
  stream++;displayed=null;
  chosen=item||null;video.pause();video.removeAttribute('src');video.onloadedmetadata=null;
  if(item){
   video.src='/api/organizer/video-file?'+new URLSearchParams({id:item.id,token:TOKEN});
   video.onloadedmetadata=()=>{video.currentTime=playerTime(choice,frame)??item.frame_seconds??0};
   watch(stream);
  }else video.load();
  name.textContent=name.title=item?.name||'Video';source.textContent=item?.source||'';
  renderList();renderMatches();
  list.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
 }
 function showPlayer(){
  clearStep();
  still.hidden=true;video.hidden=false;play.textContent=frame?'Show matched frame':'Play video';
 }
 function chooseTime(e,preferred){
  clearStep();
  const at=playerTime(choice,e);
  frame=e;video.pause();if(video.readyState&&at!=null)video.currentTime=at;
  still.src=sampleURL(e);still.hidden=false;video.hidden=true;play.textContent='Play from here';
  marker.textContent=at==null?'Preview':fmt(at);
  for(const b of times.children)b.setAttribute('aria-pressed',String(Number(b.dataset.seconds)===e.seconds));
  showPhotos(preferred);controls();
 }
 function sampleURL(e,group=choice,extra={}){
  return '/api/organizer/video-sample?'+new URLSearchParams({...itemBody(),scan:scan.token,target:group.target,seconds:e.seconds,manual:group.manual?1:0,token:TOKEN,...extra});
 }
 function comparisonURL(group,e,id,size){
  return scan.reference_ids?.includes(id)?sampleURL(e,group,{reference:id,size}):imageURL(id,size,context);
 }
 const play=button('Play video',()=>{
  if(!chosen)return;
  if(!video.hidden&&frame){chooseTime(frame);return}
  const at=stepPreview?.seconds??playerTime(choice,frame)??(frame?0:null);
  showPlayer();if(at!=null)video.currentTime=at;
  controls();
  video.play().catch(()=>say('This browser cannot play this format. You can still inspect its matched frames.',true));
 });
 const checked=new Map(),draftNames=new Map();
 const selection=()=>{
  if(!checked.has(chosen.id))checked.set(chosen.id,new Set());
  return checked.get(chosen.id);
 };
 let browseAll=false;
 // A viewing position is never a checked photo, a decision, or an approval.
 const positions=new Map();
 const cursorKey='workbench.videoReview';
 function rememberComparison(){
  if(!chosen||!choice||!frame)return;
  const photo=right.querySelector('.vm-thumbs [aria-pressed=true]')?.dataset.photo;
  positions.set(chosen.id,{target:choice.target,manual:!!choice.manual,all:browseAll,seconds:frame.seconds,photo});
 }
 function savePosition(){
  if(!scan||!chosen||chosen.assigned)return;
  rememberComparison();
  try{
   sessionStorage.setItem(cursorKey,JSON.stringify({token:scan.token,id:chosen.id,matches:only.checked,position:positions.get(chosen.id)}));
  }catch{} // Storage may be disabled in a private browser.
 }
 async function restorePosition(last){
  if(!last.token)return;
  let cursor;
  try{cursor=JSON.parse(sessionStorage.getItem(cursorKey))}catch{return}
  if(cursor?.token!==last.token)return;
  const item=items.find(v=>v.id===cursor.id&&!v.assigned&&inScope(v));
  if(!item)return;
  const p=cursor.position;
  if(p?.all){
   const response=await api('video-more',{...context,id:item.id,token:last.token,manual:p.manual});
   p.remaining=response.choices;
  }
  if(p)positions.set(item.id,p);
  select(item);
  if(cursor.matches&&p)only.checked=true;
 }
 function reviewCue(row,options){
  if(!row||row.photo)return '';
  if(!row.visual)return 'Weak visual evidence';
  if(options.some(other=>!other.photo&&other.target!==row.target&&!!other.manual===!!row.manual&&other.score===row.score))
   return 'Tied score';
  return '';
 }
 function moreSets(result,manualMode){
  return perform(async()=>{
   const key=manualMode?'moreManual':'more';
   if(!result[key])result[key]=(await api('video-more',{...itemBody(),token:scan.token,manual:manualMode})).choices;
   // Expanding the list must not select a different approval target.
   if(choice&&!choice.photo&&!!choice.manual===manualMode){
    showGallery(true);
   }else{
    browseAll=true;
    renderMatches(result.choices.find(g=>!g.photo&&!!g.manual===manualMode)||result[key][0]);
   }
  });
 }
 function showGallery(expanded){
  rememberComparison();
  positions.get(chosen.id).all=expanded;
  renderMatches();
 }
 function showPhotos(preferred){
  const tabs=el('div',undefined,'vm-row'),main=el('div',undefined,'vm-visual'),photo=el('img'),strip=el('div',undefined,'vm-thumbs');
  const result=found.get(chosen.id),switcher=el('div',undefined,'vm-row');
  if(result.picked!=null){
   for(const mode of [true,false]){
    const first=result.choices.find(g=>!!g.manual===mode&&!!g.photo===!!choice.photo)||result.choices.find(g=>!!g.manual===mode);
    const b=button(mode?'Your frame · '+fmt(result.picked):'Automatic',()=>{if(!working){browseAll=false;renderMatches(first)}});
    b.disabled=!first;b.setAttribute('aria-pressed',String(!!choice.manual===mode));switcher.append(b);
   }
   if(!result.choices.some(g=>g.manual))switcher.append(el('small','No close match at your time. Showing automatic matches.'));
  }else if(result.manual_error)switcher.append(el('small',result.manual_error,'vm-error'));
  else switcher.hidden=true;
  const manualMode=!!choice.manual, single=!!choice.photo;
  const base=result.choices.filter(g=>!!g.manual===manualMode);
  const sets=base.filter(g=>!g.photo),photos=base.filter(g=>g.photo);
  const modes=el('div',undefined,'vm-row');
  for(const [label,group,active] of [['Suggested Sets',sets,!single&&!browseAll],['Individual photos',photos,single]]){
   const b=button(label+' ('+group.length+')',()=>{
    if(working||active)return;
    if(group.includes(choice))showGallery(false);
    else{
     browseAll=false;
     renderMatches(group[0]);
    }
   });
   b.setAttribute('aria-pressed',String(active));b.disabled=!group.length;modes.append(b);
  }
  if(result.checked>sets.length){
   const b=button('All '+result.checked+' Sets',()=>moreSets(result,manualMode));
   b.setAttribute('aria-pressed',String(browseAll));modes.append(b);
  }
  const rows=single?photos:browseAll?[...sets,...result[manualMode?'moreManual':'more']]:sets;
  const pos=rows.indexOf(choice),start=Math.floor(pos/6)*6;
  const back=button('←',()=>{if(!working)renderMatches(rows[start-6])});
  const forward=button('→',()=>{if(!working)renderMatches(rows[start+6])});
  back.disabled=start===0;forward.disabled=start+6>=rows.length;
  back.title='Previous six';forward.title='Next six';
  back.setAttribute('aria-label',back.title);forward.setAttribute('aria-label',forward.title);
  const pages=el('div',undefined,'vm-row');
  pages.append(back,el('small',(start+1)+'–'+Math.min(start+6,rows.length)+' of '+rows.length),forward);
  const select=el('select');select.setAttribute('aria-label',single?'Choose individual photo':'Choose Set');
  if(!single)select.title='Type the beginning of a Set name to jump to it';
  rows.forEach((g,i)=>select.append(new Option(g.photo?'Individual photo '+(i+1):g.name+' · #'+(i+1),String(i),false,g===choice)));
  select.onchange=()=>{if(!working)renderMatches(rows[Number(select.value)])};
  select.className='vm-fill';pages.append(select);
  const rail=el('div',undefined,'vm-results');
  for(const g of rows.slice(start,start+6)){
   const b=button('',()=>{if(!working)renderMatches(g)}),img=el('img');
   img.src=comparisonURL(g,g.evidence[0],g.evidence[0].photos[0],320);img.alt='';
   const label=g.photo?(selection().has(g.photo)?'✓ Selected':'Photo '+(rows.indexOf(g)+1)):g.name;
   b.append(img,el('span',label));b.title=label;b.setAttribute('aria-pressed',String(choice===g));rail.append(b);
  }
  main.append(photo);
  function viewPhoto(i){
   photo.src=comparisonURL(choice,frame,i,1500);photo.alt=single?'Individual photo':choice.name+' · Set photo';
   for(const b of strip.children)b.setAttribute('aria-pressed',String(b.dataset.photo===i));
  }
  for(const id of frame.photos){
   const img=el('img'),b=button('',()=>viewPhoto(id));img.src=comparisonURL(choice,frame,id,360);img.alt='Compare Set photo';
   b.dataset.photo=id;b.append(img);strip.append(b);
  }
  viewPhoto(frame.photos.includes(preferred)?preferred:frame.photos[0]);strip.hidden=frame.photos.length<2;
  const colors=(manualMode?result.manual_colors:result.colors)||[];
  const coverage=el('div',[result.sampled+' frames',result.checked+' Sets checked',result.singles+' individual photos',
    colors.length?'Possible colors: '+colors.map(x=>x[0]).join(', '):'',
    result.skipped?result.skipped+' Sets unavailable':'',result.missing?result.missing+' photos unavailable':''].filter(Boolean).join(' · '),
    result.skipped||result.missing?'vm-muted vm-error':'vm-muted');
  if(single){
   const pick=el('input'),label=el('label'),nameBox=el('input');
   pick.type='checkbox';pick.checked=selection().has(choice.photo);
   pick.onchange=()=>{if(pick.checked)selection().add(choice.photo);else selection().delete(choice.photo);showPhotos();controls()};
   label.append(pick,' Include photo ('+selection().size+' checked)');
   nameBox.type='text';nameBox.maxLength=250;nameBox.className='vm-fill';nameBox.placeholder='New Set name (optional)';
   nameBox.setAttribute('aria-label','New Set name');nameBox.value=draftNames.get(chosen.id)||'';
   nameBox.oninput=()=>draftNames.set(chosen.id,nameBox.value);
   tabs.append(label,nameBox);
   if(choice.color_clue)tabs.append(el('small',choice.color_clue,'vm-muted'));
  }else{
   const cue=reviewCue(choice,rows);
   const hint=cue==='Weak visual evidence'?'Check the outfit before adding':cue?'Compare the details before adding':'';
   // Similarity repeated across samples can also come from a recurring backdrop.
   const reason=choice.reason==='Outfit across the clip'?'Similar across sampled frames':choice.reason;
   tabs.append(el('div',[cue,hint,choice.name,choice.under_review?'Under review':choice.library_id?'Library Set':'Workbench draft',
    choice.visual||choice.source_photos?.length?reason:'',choice.color_clue].filter(Boolean).join(' · '),cue?'vm-muted vm-check':'vm-muted'));
  }
  right.replaceChildren(modes,switcher,coverage,pages,rail,main,strip,tabs);
  approve.textContent=single?'Create Set with video':choice.under_review?'Add to Set under review':'Add video to Set';
  hold.textContent=single?'Create and hold for review':'Add and hold for review';
 }
 function renderMatches(selected){
  const r=found.get(chosen?.id),saved=!selected&&r&&positions.get(chosen.id);
  if(saved){
   const key=saved.manual?'moreManual':'more';
   if(saved.remaining)r[key]=saved.remaining;
   const rows=saved.all?[...r.choices,...(r[key]||[])]:r.choices;
   selected=rows.find(g=>g.target===saved.target&&!!g.manual===saved.manual);
   browseAll=!!(selected&&saved.all&&r[key]);
  }
  choice=selected||r?.choices[0];frame=null;times.replaceChildren();marker.textContent='';
  showPlayer();video.pause();
  approve.textContent='Add video to Set';hold.textContent='Add and hold for review';
  if(!choice){
   right.replaceChildren(el('p',!chosen?'Choose a video from the list.':r?.error||r?.manual_error|| (r?'No close match. Pause at another scene and choose Match this frame.':scan?.running?'Comparing frames with Set photos…':'Scan this video or the full queue. Workbench picks the timestamps automatically. To check a specific moment, pause there and choose Match this frame.'),'vm-empty'));
   if(r?.checked)right.append(button('All '+r.checked+' Sets',()=>moreSets(r,false)));
  }else{
   for(const e of choice.evidence){
    const img=el('img'),b=button('',()=>{if(!working)chooseTime(e)});
    b.dataset.seconds=e.seconds;img.src=sampleURL(e);img.alt='';b.append(img,fmt(playerTime(choice,e)??e.seconds));times.append(b);
   }
   const restored=saved&&selected&&choice.evidence.find(e=>e.seconds===saved.seconds);
   chooseTime(restored||choice.evidence[0],restored?saved.photo:undefined);
  }
  controls();
 }
 async function loadList(preferred){
  const result=await api('videos');items=result.videos;queueRevision=result.revision;
  if(result.notice)say(result.notice,true);
  select(visible().find(i=>i.id===preferred)||visible()[0]);
 }
 async function save(held){
  const before=visible(),nextId=before[before.indexOf(chosen)+1]?.id;
  let dest=choice.name;
  const body={...suggest(),revision:data.state.revision,hold_for_review:held};
  if(choice.photo){
   body.photos=[...selection()];body.name=draftNames.get(chosen.id)||'';
   if(!selection().has(choice.photo)){
    const picked=found.get(chosen.id).choices.find(g=>g.photo===body.photos[0]);
    Object.assign(body,{target:picked.target,seconds:picked.evidence[0].seconds,manual:!!picked.manual});
   }
  }
  say('Verifying the video and saving the Set…');
  const saved=await api('approve-video',body);
  if(choice.photo){
   dest=saved.sets.find(g=>g.id===saved.state.undo?.id)?.name||'new Set';
   checked.delete(chosen.id);draftNames.delete(chosen.id);
  }
  await refresh(true);await loadList(nextId);
  say(held||data.sets.find(g=>g.name===dest)?.under_review?'Saved to '+dest+' under review.':'Saved to '+dest+' in Workbench. Use Import to library when ready.');
 }
 function receive(result,offset=0){
  if(!result.token)return;
  scan=result;
  const had=found.has(chosen?.id);
  for(const r of scan.rows)found.set(r.id,r);
  const hits=[...found.values()].filter(r=>r.choices.length).length;
  const errors=[...found.values()].filter(r=>r.error).length;
  meter.hidden=false;meter.max=scan.total;meter.value=scan.done;
  message.textContent=scan.phase+' · '+scan.done+' / '+scan.total+(scan.total===1?' video':' videos')+' · '+hits+' with suggestions · '+scan.samples+' frames'+
    (scan.resumed?' · '+scan.resumed+' kept from last scan':'')+
    (scan.reused>scan.resumed?' · '+(scan.reused-scan.resumed)+' from saved frames':'')+(errors?' · '+errors+' failed':'')+(scan.missing?' · '+scan.missing+' unavailable photos':'');
  if(scan.rows.length)renderList();
  if(only.checked&&!chosen&&visible().length)select(visible()[0]);
  else if(!had&&found.has(chosen?.id))renderMatches();
  controls();
  clearTimeout(timer);
  const n=offset+scan.rows.length, version=epoch;
  if(n<scan.done||scan.running)timer=setTimeout(async()=>{
   try{
    const res=await api('video-results',{...context,token:scan.token,offset:n});
    if(version===epoch&&dialog.open)receive(res,n);
   }catch(e){if(version===epoch)say(e.message,true)}
  },n<scan.done?10:950);
 }
 async function start(rows,at=null){
  if(!rows.length)return;
  const result=await api('video-scan',{...context,ids:rows.map(r=>r.id),at,step_key:at==null?undefined:stepPreview?.key,library_only:libraryOnly(),include_transferred:wider()});
  browseAll=false;checked.clear();positions.clear();
  epoch++;clearTimeout(timer);found.clear();only.checked=false;
  if(!rows.includes(chosen))select(rows[0]);else{renderList();renderMatches()}
  say(at==null?'Scan runs locally. You can close this window and return while it runs.':'Checking '+fmt(at)+'. Your automatic matches and saved reference frame are kept.');
  receive(result);
 }
 const step=d=>perform(async()=>{
  video.pause();
  const seconds=reviewTime();
  const r=await api('video-step',{...itemBody(),seconds,direction:d,preview:true});
  if(!r.preview_jpeg||!r.step_key)throw Error('Could not show this frame. Reopen Workbench and try again.');
  const bytes=Uint8Array.from(atob(r.preview_jpeg),c=>c.charCodeAt(0));
  const url=URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'}));
  const check=new Image();check.src=url;
  try{await check.decode()}catch(e){URL.revokeObjectURL(url);throw Error('Could not display this frame. Try another moment.')}
  if(!dialog.open){URL.revokeObjectURL(url);return}
  clearStep();stepPreview={seconds:r.seconds,key:r.step_key,url};
  still.src=url;still.alt='Paused video frame';still.hidden=false;video.hidden=true;
  play.textContent='Play from here';marker.textContent=fmt(r.seconds);
  for(const b of times.children)b.setAttribute('aria-pressed','false');
  say(r.seconds===seconds?'No closer frame found here. Try a different position.':'Choose Match this frame to update the suggestions before adding.');
 });
 const compare=button('Match this frame',()=>perform(async()=>{
  video.pause();
  await start([chosen],reviewTime());
 }));
 compare.title='Pause or step to any moment and compare it with the Set photos. This does not save a reference.';
 const use=button('Save as reference frame',()=>perform(async()=>{
  video.pause();
  const body={...itemBody(),revision:queueRevision,seconds:reviewTime(),step_key:stepPreview?.key};
  if(review)Object.assign(body,{review_id:review.id,revision:review.revision});
  const r=await api('video-frame',body);
  if(review){
   dialog.close();
   await review.saved();
   return;
  }
  dialog.close();await refresh(true);referenceImage=data.reference_image;
  if(referenceImage)images.set(referenceImage.id,referenceImage);
  const src=referenceImage?.sources.find(id=>data.posts.some(p=>p.id===id));
  if(src)await open('post',src,0,true,r.id);
  const p=await api('index',{job:data.job,scope:data.scope,ids:[r.id]});data.progress=p;progress(p);schedulePoll();await related();
  toast('Saved a matching frame. Saving a Set attaches the video.');
 }));
 manual.append(button('← Frame',()=>step(-1)),button('Frame →',()=>step(1)),compare,use);
  video.addEventListener('timeupdate',()=>{if(chosen&&!video.hidden)marker.textContent=fmt(video.currentTime)});
 all.onchange=only.onchange=()=>select(visible().find(i=>i===chosen)||visible()[0]);
 meter.hidden=true;meter.setAttribute('aria-label','Videos processed');video.controls=true;video.preload='metadata';
 still.alt='Matched video frame';still.hidden=true;
 screen.append(video,still);details.append(marker,play,one);
 scope.onchange=()=>{found.clear();checked.clear();scan=null;meter.hidden=true;message.textContent='Scan to compare photos in this source.';select(visible()[0])};
 include.onchange=controls;
 bar.append(el('h2','Video set matching','vm-fill'),scope,transfers,run,pause,close);
 stats.append(message,meter);message.textContent='Compare video frames with photos in this collection’s Sets.';
 left.append(count,el('div',undefined,'vm-row'),list);left.children[1].append(filter,matches);
 middle.append(name,source,screen,details,times,manual);
 layout.append(left,middle,right);
 actions.append(notice,undo,next,hold,approve);say('Approving adds the video to a Workbench draft. Your original video stays intact.');
 if(review){
  dialog.setAttribute('aria-label','Review video reference');
  bar.replaceChildren(el('h2','Review video reference','vm-fill'),close);
  message.textContent=review.message;
  compare.remove();
  details.replaceChildren(marker,play);
  layout.replaceChildren(middle);layout.style.gridTemplateColumns='minmax(0,1fr)';
  actions.replaceChildren(notice);
  say('Pause on the intended frame. Saving updates this Workbench reference and opens a new preview.');
 }
 dialog.append(style,bar,stats,layout,actions);document.body.append(dialog);
 dialog.addEventListener('cancel',e=>{if(working)e.preventDefault()});
 if(!review)window.addEventListener('pagehide',savePosition);
 dialog.addEventListener('close',()=>{
  window.removeEventListener('pagehide',savePosition);
  if(!review)savePosition();
  if(watchId!=null)video.cancelVideoFrameCallback(watchId);
  clearStep();epoch++;clearTimeout(timer);video.pause();video.removeAttribute('src');video.load();dialog.remove();
  if(scan?.running){data.progress=scan;progress(scan);schedulePoll()}
 },{once:true});
 dialog.showModal();
 await perform(async()=>{
  if(review){select(review.clip);return}
  await loadList();
  const last=await api('video-results',context);
  if(last.token&&!last.library_only){scope.value='both';select(visible()[0])}
  if(last.library_only===libraryOnly()){
   include.checked=!!last.include_transferred;
   await restorePosition(last);
   receive(last);
  }
 });
}
