// Review sampled timestamps without changing the saved reference or membership.
async function openVideoQueue(){
 await saveDraft();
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
 .video-match .vm-side .failed small,.video-match .vm-error{color:#ffba94}
 .video-match [aria-pressed=true],.video-match .vm-side [aria-pressed=true]{border-color:#e8c58a;background:#302a22;color:#ffdc9e}
 .video-match .vm-pane{display:flex;flex-direction:column;gap:12px;min-width:0}
 .video-match .vm-visual{flex:1;min-height:180px;position:relative;background:#090d12;border-radius:8px;overflow:hidden}
 .video-match .vm-visual>img,.video-match video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
 .video-match .vm-row{display:flex;gap:7px;align-items:center;flex-wrap:wrap}
 .video-match .vm-muted{color:#acb9c9;font-size:13px;overflow-wrap:anywhere}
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
 let items=[],chosen=null,choice=null,frame=null,scan=null,timer,working=false,epoch=0;
 const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0');
 const visible=()=>items.filter(i=>(all.checked||!i.assigned)&&(!only.checked||found.get(i.id)?.choices.length));
 const itemBody=()=>({...context,id:chosen.id});
 const suggest=()=>({...itemBody(),token:scan.token,target:choice.target,seconds:frame.seconds,manual:!!choice.manual});
 const say=(s,error=false)=>{notice.textContent=s;notice.className=error?'vm-fill vm-error':'vm-fill vm-muted'};
 async function perform(fn){
  if(working)return;
  working=true;controls();
  try{await fn()}catch(e){say(e.message,true)}finally{working=false;controls()}
 }
 const run=button('Scan unassigned videos',()=>perform(()=>start(items.filter(x=>!x.assigned))),'primary');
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
  run.disabled=working||!items.some(i=>!i.assigned);run.hidden=running;pause.hidden=!running;pause.disabled=working;
  one.disabled=working||running||!chosen;next.disabled=working||visible().length<2;
  approve.disabled=hold.disabled=working||running||!frame||!!chosen?.assigned;
  hold.hidden=!!choice?.under_review;undo.hidden=!data.state.undo?.video_match;undo.disabled=working||running;
  for(const b of manual.children)b.disabled=working||running||!chosen;
  all.disabled=only.disabled=working;
  close.disabled=working;
 }
 function renderList(){
  const scroll=left.scrollTop;list.replaceChildren();
  const rows=visible();count.textContent=rows.length+(rows.length===1?' video':' videos');
  for(const item of rows){
   const r=found.get(item.id),best=r?.choices[0];
   const b=button('',()=>{if(!working)select(item)});
   b.setAttribute('aria-pressed',String(item.id===chosen?.id));
   b.classList.toggle('matched',!!best);b.classList.toggle('failed',!!r?.error);
   b.append(el('strong',item.name),el('small',item.assigned?'Already assigned':best?best.name+' · '+fmt(best.evidence[0].seconds):r?.error?'Could not scan':r?'No close match':item.library?'Media Library':'Workbench'));
   list.append(b);
  }
  if(!rows.length)list.append(el('p',only.checked?'No matches in this view.':'No unassigned videos in this collection.','vm-muted'));
  left.scrollTop=scroll;controls();
 }
 function selectNext(){
  const rows=visible();select(rows[(rows.indexOf(chosen)+1)%rows.length]);
 }
 function select(item){
  chosen=item||null;video.pause();video.removeAttribute('src');video.onloadedmetadata=null;
  if(item){
   video.src='/api/organizer/video-file?'+new URLSearchParams({id:item.id,token:TOKEN});
   video.onloadedmetadata=()=>{video.currentTime=frame?.seconds??item.frame_seconds??0};
  }else video.load();
  name.textContent=name.title=item?.name||'Video';source.textContent=item?.source||'';
  renderList();renderMatches();
  list.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
 }
 function showPlayer(){
  still.hidden=true;video.hidden=false;play.textContent=frame?'Show matched frame':'Play video';
 }
 function chooseTime(e){
  frame=e;video.pause();if(video.readyState)video.currentTime=e.seconds;
  still.src=sampleURL(e);still.hidden=false;video.hidden=true;play.textContent='Play from here';
  marker.textContent=fmt(e.seconds);
  for(const b of times.children)b.setAttribute('aria-pressed',String(Number(b.dataset.seconds)===e.seconds));
  showPhotos();controls();
 }
 function sampleURL(e){
  return '/api/organizer/video-sample?'+new URLSearchParams({...itemBody(),scan:scan.token,target:choice.target,seconds:e.seconds,manual:choice.manual?1:0,token:TOKEN});
 }
 const play=button('Play video',()=>{
  if(!chosen)return;
  if(!video.hidden&&frame){chooseTime(frame);return}
  showPlayer();if(frame)video.currentTime=frame.seconds;
  video.play().catch(()=>say('This browser cannot play this format. You can still inspect its matched frames.',true));
 });
 function showPhotos(){
  const tabs=el('div',undefined,'vm-row'),main=el('div',undefined,'vm-visual'),photo=el('img'),strip=el('div',undefined,'vm-thumbs');
  const result=found.get(chosen.id),switcher=el('div',undefined,'vm-row');
  if(result.picked!=null){
   for(const mode of [true,false]){
    const first=result.choices.find(g=>!!g.manual===mode);
    const b=button(mode?'Your frame · '+fmt(result.picked):'Automatic',()=>{if(!working)renderMatches(first)});
    b.disabled=!first;b.setAttribute('aria-pressed',String(!!choice.manual===mode));switcher.append(b);
   }
   if(!result.choices.some(g=>g.manual))switcher.append(el('small','No close match at your time. Showing automatic matches.'));
  }else if(result.manual_error)switcher.append(el('small',result.manual_error,'vm-error'));
  else switcher.hidden=true;
  for(const g of result.choices.filter(g=>!!g.manual===!!choice.manual)){
   const b=button(g.name+(g.visual?'':' · Post only'),()=>{if(!working)renderMatches(g)});
   b.setAttribute('aria-pressed',String(choice===g));tabs.append(b);
  }
  main.append(photo);
  function viewPhoto(i){
   photo.src=imageURL(i,1500,context);photo.alt=choice.name+' · Set photo';
   for(const b of strip.children)b.setAttribute('aria-pressed',String(b.dataset.photo===i));
  }
  for(const id of frame.photos){
   const img=el('img'),b=button('',()=>viewPhoto(id));img.src=imageURL(id,360,context);img.alt='Compare Set photo';
   b.dataset.photo=id;b.append(img);strip.append(b);
  }
  viewPhoto(frame.photos[0]);
  right.replaceChildren(el('div','Suggested Sets','vm-title'),switcher,tabs,main,strip,
   el('div',choice.name+' · '+(choice.under_review?'Under review':choice.library_id?'Library Set':'Workbench draft')+
    (!choice.visual?' · Shared post, weak visual match':choice.source_photos.length?' · Shared post':'') ,'vm-muted'));
  approve.textContent=choice.under_review?'Add to Set under review':'Add video to Set';
 }
 function renderMatches(selected){
  const r=found.get(chosen?.id);choice=selected||r?.choices[0];frame=null;times.replaceChildren();marker.textContent='';
  showPlayer();video.pause();
  if(!choice){
   right.replaceChildren(el('p',!chosen?'Choose a video from the list.':r?.error||r?.manual_error|| (r?'No close match. Pause at another scene and choose Match this frame.':scan?.running?'Comparing frames with Set photos…':'Scan this video or the full queue. Workbench picks the timestamps automatically. To check a specific moment, pause there and choose Match this frame.'),'vm-empty'));
  }else{
   for(const e of choice.evidence){
    const img=el('img'),b=button('',()=>{if(!working)chooseTime(e)});
    b.dataset.seconds=e.seconds;img.src=sampleURL(e);img.alt='';b.append(img,fmt(e.seconds));times.append(b);
   }
   chooseTime(choice.evidence[0]);
  }
  controls();
 }
 async function loadList(preferred){
  const result=await api('videos');items=result.videos;
  if(result.notice)say(result.notice,true);
  select(visible().find(i=>i.id===preferred)||visible()[0]);
 }
 async function save(held){
  const before=visible(),nextId=before[before.indexOf(chosen)+1]?.id;
  const dest=choice.name;
  say('Verifying the video and saving the Set…');
  await api('approve-video',{...suggest(),revision:data.state.revision,hold_for_review:held});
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
  message.textContent=scan.phase+' · '+scan.done+' / '+scan.total+(scan.total===1?' video':' videos')+' · '+hits+' with matches · '+scan.samples+' frames'+
    (scan.reused?' · '+scan.reused+(scan.reused===1?' video reused':' videos reused'):'')+(errors?' · '+errors+' failed':'')+(scan.missing?' · '+scan.missing+' unavailable photos':'');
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
  const result=await api('video-scan',{...context,ids:rows.map(r=>r.id),at});
  epoch++;clearTimeout(timer);found.clear();only.checked=false;
  if(!rows.includes(chosen))select(rows[0]);else{renderList();renderMatches()}
  say(at==null?'Scan runs locally. You can close this window and return while it runs.':'Checking '+fmt(at)+'. Your automatic matches and saved reference frame are kept.');
  receive(result);
 }
 const step=d=>perform(async()=>{
  if(frame&&video.hidden)video.currentTime=frame.seconds;
  video.pause();showPlayer();
  const r=await api('video-step',{...itemBody(),seconds:video.currentTime,direction:d});
  video.currentTime=r.seconds;marker.textContent=fmt(r.seconds);
 });
 const compare=button('Match this frame',()=>perform(async()=>{
  video.pause();
  await start([chosen],video.hidden&&frame?frame.seconds:video.currentTime);
 }));
 compare.title='Pause or step to any moment and compare it with the Set photos. This does not save a reference.';
 const use=button('Save as reference frame',()=>perform(async()=>{
  video.pause();
  const r=await api('video-frame',{...itemBody(),seconds:video.hidden&&frame?frame.seconds:video.currentTime});
  dialog.close();await refresh(true);referenceImage=data.reference_image;
  if(referenceImage)images.set(referenceImage.id,referenceImage);
  const src=referenceImage?.sources.find(id=>data.posts.some(p=>p.id===id));
  if(src)await open('post',src,0,true,r.id);
  const p=await api('index',{ids:[r.id]});data.progress=p;progress(p);schedulePoll();await related();
  toast('Saved a matching frame. Saving a Set attaches the video.');
 }));
 manual.append(button('← Frame',()=>step(-1)),button('Frame →',()=>step(1)),compare,use);
 video.addEventListener('timeupdate',()=>{if(!video.hidden)marker.textContent=fmt(video.currentTime)});
 all.onchange=only.onchange=()=>select(visible().find(i=>i===chosen)||visible()[0]);
 meter.hidden=true;meter.setAttribute('aria-label','Videos processed');video.controls=true;video.preload='metadata';
 still.alt='Matched video frame';still.hidden=true;
 screen.append(video,still);details.append(marker,play,one);
 bar.append(el('h2','Video set matching','vm-fill'),run,pause,close);
 stats.append(message,meter);message.textContent='Compare video frames with photos in this collection’s Sets.';
 left.append(count,el('div',undefined,'vm-row'),list);left.children[1].append(filter,matches);
 middle.append(name,source,screen,details,times,manual);
 layout.append(left,middle,right);
 actions.append(notice,undo,next,hold,approve);say('Approving adds the video to a Workbench draft. Your original video stays intact.');
 dialog.append(style,bar,stats,layout,actions);document.body.append(dialog);
 dialog.addEventListener('cancel',e=>{if(working)e.preventDefault()});
 dialog.addEventListener('close',()=>{
  epoch++;clearTimeout(timer);video.pause();video.removeAttribute('src');video.load();dialog.remove();
  if(scan?.running){data.progress=scan;progress(scan);schedulePoll()}
 },{once:true});
 dialog.showModal();
 await perform(async()=>{await loadList();receive(await api('video-results',context))});
}
