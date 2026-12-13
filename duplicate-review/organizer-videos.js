const videosButton=button('▶ Videos',()=>openCollectionVideos(),'small primary');
videosButton.id='browseVideos';
videosButton.setAttribute('aria-label','Videos');
videoQueueButton.before(videosButton);

document.head.append(el('style',`
 #collectionVideos[open]{display:flex;flex-direction:column;width:min(1660px,97vw);height:94dvh;max-width:98vw;padding:0;overflow:hidden}
 #collectionVideos :is(h2,h3,p){margin:0}
 .clips-bar,.clips-actions,.clips-source{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:12px 16px}
 .clips-bar{border-bottom:1px solid var(--line)}
 .clips-bar h2{margin-right:8px!important}
 .clips-bar [aria-pressed=true],.clips-list [aria-current=true]{border-color:var(--accent);color:var(--accent);background:#302a22}
 .clips-bar input{flex:1;min-width:105px;max-width:360px}
 .clips-bar .clips-close{margin-left:auto}
 .clips-status{padding:9px 16px;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
 .clips-status:empty{display:none}
 #collectionVideos progress{width:calc(100% - 32px);margin:0 16px 10px;accent-color:var(--accent);height:9px;flex:none}
 .clips-body{display:flex;min-height:0;flex:1}
 .clips-list{overflow:auto;flex:0 0 clamp(235px,23vw,380px);padding:8px;border-right:1px solid var(--line)}
 .clips-list button{display:block;width:100%;text-align:left;overflow-wrap:anywhere;white-space:normal;background:transparent;border-color:transparent;margin:2px 0;padding:10px}
 .clips-list small,.clips-info small{display:block;color:var(--muted);margin-top:5px}
 .clips-stage{display:flex;flex-direction:column;flex:1;min-width:0;min-height:0;background:#0c1015}
 .clips-players{display:flex;gap:10px;flex:1;min-height:0;padding:0 14px}
 .clips-players article{min-width:0;display:flex;flex:1;flex-direction:column}
 .clips-players video{min-height:0;height:0;width:100%;flex:1;background:#050608;object-fit:contain}
 .clips-info{padding:10px 0;overflow-wrap:anywhere}
 .clips-source{padding:9px 0;font-size:13px;max-height:90px;overflow:auto}
 .clips-source a{color:var(--accent)}
 .clips-actions{border-top:1px solid var(--line)}
 .clips-actions strong{flex:1;min-width:140px}
 .clips-actions .recommended{color:var(--accent)}
 @media(max-width:780px){
  .clips-body{flex-direction:column}.clips-list{flex:0 0 112px;border:0}
  .clips-bar,.clips-actions{gap:5px;padding:8px}.clips-players{padding:0 6px;font-size:12px}
  .clips-info strong{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .clips-info small{font-size:11px}.clips-source{max-height:62px}
 }`));

async function openCollectionVideos(initial='',parent=null){
 if(!data?.job||$('collectionVideos'))return;
 const context={job:data.job,scope:data.scope};
 const dialog=el('dialog'),bar=el('div',undefined,'clips-bar'),status=el('p','','clips-status');
 dialog.id='collectionVideos';dialog.setAttribute('aria-label','Videos');status.setAttribute('role','status');
 const body=el('div',undefined,'clips-body'),list=el('div',undefined,'clips-list'),stage=el('div',undefined,'clips-stage');
 const all=button('Videos',()=>switchView(false)),pairs=button('Duplicates',()=>switchView(true));
 const search=el('input'),source=el('select');
 search.type='search';search.placeholder='Find a video or post';search.setAttribute('aria-label','Find a video or post');
 source.setAttribute('aria-label','Video source');
 for(const type of ['','Folders','Downloads','Library'])source.add(new Option(type||'All sources',type));
 source.value=initial;
 const scan=button('Check duplicates',()=>request('clip-scan'),'small primary');
 const stop=button('Stop scan',()=>request('clip-status',{cancel:true}));
 const undo=button('Undo quarantine',()=>request('clip-decision',{undo:state.undo}));
 const close=button('Close',()=>dialog.close(),'small quiet clips-close');
 bar.append(el('h2','Videos'),all,pairs,source,search,scan,stop,undo,close);
 const progress=el('progress');progress.dataset.job='videos';progress.setAttribute('aria-label','Video progress');
 body.append(list,stage);dialog.append(bar,status,progress,body);document.body.append(dialog);
 let state={videos:[],pairs:[]},review=false,at=0,rows=[],timer,working=false,byId=new Map(),drawn=0;
 const release=()=>stage.querySelectorAll('video').forEach(v=>{v.pause();v.removeAttribute('src');v.load()});
 dialog.onclose=()=>{clearTimeout(timer);release();dialog.remove()};
 dialog.showModal();status.textContent='Loading videos…';
 function switchView(compare){
  review=compare;at=0;render();
 }
 function navigation(){
  if(!rows.length)return;
  const current=list.querySelector('[aria-current=true]');
  current?.setAttribute('aria-current','false');
  while(at>=drawn&&drawn<rows.length)appendRows();
  const next=list.children[at];
  next.setAttribute('aria-current','true');
  next.scrollIntoView({block:'nearest'});
 }
 function appendRows(){
  const end=Math.min(rows.length,drawn+60);
  for(;drawn<end;drawn++){
   const index=drawn, item=rows[index], row=button('',()=>{at=index;show(true)});
   if(review){
    const [a,b]=item.ids.map(id=>byId.get(id));
    row.append(el('strong',a.name),el('small',b.name),el('small',item.exact?'Identical files':item.agreement+'% of sampled frames match'));
   }else row.append(el('strong',item.name),el('small',[item.kind,item.batch?'Batch '+item.batch:'',item.posts[0]?.label].filter(Boolean).join(' · ')));
   list.append(row);
  }
 }
 list.onscroll=()=>{if(list.scrollTop+list.clientHeight>=list.scrollHeight-300)appendRows()};
 function render(){
  byId=new Map(state.videos.map(v=>[v.id,v]));
  all.textContent='Videos ('+state.videos.length+')';pairs.textContent='Duplicates ('+state.pairs.length+')';
  all.setAttribute('aria-pressed',String(!review));pairs.setAttribute('aria-pressed',String(review));
  source.hidden=search.hidden=review;
  const query=search.value.trim().toLowerCase();
  rows=review?state.pairs:state.videos.filter(v=>(!source.value||source.value===v.kind)&&
   [v.name,...v.posts.map(p=>p.label)].some(t=>t.toLowerCase().includes(query)));
  at=Math.max(0,Math.min(at,rows.length-1));drawn=0;list.replaceChildren();appendRows();show();
 }
 function player(clip,index){
  const pane=el('article'), info=el('div',undefined,'clips-info'), video=el('video'), links=el('div',undefined,'clips-source');
  video.controls=true;video.playsInline=true;video.preload='metadata';video.muted=index===1;
  video.setAttribute('aria-label',clip.name);
  const q=clip.quality;
  info.append(el('strong',(review?(index?'B · ':'A · '):'')+clip.name),
   el('small',[clip.kind,(clip.size/1048576).toFixed(1)+' MB',clip.protected].filter(Boolean).join(' · ')));
  if(q)info.append(el('small',[q.width+' × '+q.height,q.seconds.toFixed(1)+' s',q.fps?q.fps+' fps':'',q.kbps+' kb/s',q.audio?'Audio':'No audio'].filter(Boolean).join(' · ')));
  video.src='/api/organizer/clip?'+new URLSearchParams({...context,id:clip.id,token:TOKEN});
  video.onerror=()=>{if(video.hasAttribute('src'))links.prepend(el('small','Browser playback unavailable. Open the original.'))};
  links.append(button('Open original',async()=>{
   try{await api('clip-open',{...context,id:clip.id})}catch(e){status.textContent=e.message}
  },'small quiet'));
  for(const post of clip.posts){
   if(post.key)links.append(button(post.label,()=>task(async()=>{
    await saveDraft();dialog.close();parent?.close();
    if(matchWorkspace.active)matchWorkspace.leave();
    $('postsTab').click();$('sourceFilter').value='all';$('order').value='original';
    await open('post',post.key,0);
   }),'small quiet'));
   else if(!post.url)links.append(el('span',post.label));
   if(post.url){
    const a=el('a',post.key?'Source ↗':post.label+' ↗');a.href=post.url;a.target='_blank';a.rel='noopener noreferrer';links.append(a);
   }
  }
  pane.append(info,video,links);return pane;
 }
 function show(play=false){
  release();stage.replaceChildren();
  if(!rows.length){
   stage.append(el('p',review?(state.running?'Checking videos…':state.progress?.total!=null?'No pending video pairs.':'Choose Check duplicates to compare this collection.'):'No videos in this view.','clips-status'));return;
  }
  navigation();
  const item=rows[at], clips=review?item.ids.map(id=>byId.get(id)):[item];
  const players=el('div',undefined,'clips-players'),actions=el('div',undefined,'clips-actions');
  players.append(...clips.map(player));stage.append(players,actions);
  const videos=[...players.querySelectorAll('video')];
  const prev=button('← Previous',()=>{at--;show(!review)}),next=button('Next →',()=>{at++;show(!review)});
  prev.disabled=!at;next.disabled=at===rows.length-1;
  actions.append(prev,el('span',(at+1)+' / '+rows.length),next);
  if(!review){
   if(play)videos[0].play().catch(()=>{});
   return;
  }
  const sync=button('Play aligned',()=>{
   videos.forEach((v,n)=>{v.currentTime=Math.max(0,n?item.offset:-item.offset);v.play().catch(()=>{})});
  });
  const reason=item.recommend==null?item.reason:'Suggested keeper '+(item.recommend?'B':'A')+' · '+item.reason;
  actions.append(sync,button('Pause both',()=>videos.forEach(v=>v.pause())),el('strong',reason,'recommended'));
  const decide=(decision,reject)=>request('clip-decision',{decision,pair:item.key,reject,approved:true});
  actions.append(button('Keep both',()=>decide('both')));
  for(const [n,clip] of clips.entries()){
   const reject=clips[1-n],label=n?'B':'A',other=n?'A':'B';
   const keep=button('Keep '+label+' · Quarantine '+other,()=>{
    videos.forEach(v=>v.pause());
    if(confirm('Keep '+label+' ('+clip.name+') and move '+other+' ('+reject.name+') to Quarantine? You can undo this move.'))decide('quarantine',reject.id);
   });
   keep.disabled=!!reject.protected;keep.title=reject.protected;actions.append(keep);
  }
 }
 async function request(route,params={}){
  if(working||!dialog.open)return;
  working=true;clearTimeout(timer);
  const writing=route==='clip-decision';
  if(route!=='clip-status'){
   progress.hidden=false;progress.removeAttribute('value');
   status.textContent=writing?(params.undo?'Restoring video…':'Verifying both originals…'):
    route==='clip-scan'?'Starting duplicate check…':'Loading videos…';
  }
  if(writing){release();body.inert=true;undo.disabled=true}
  try{
   const result=await api(route,{...context,...params});
   if(!dialog.open)return;
   state={...state,...result};
   if(state.running){
    const p=state.progress;
    progress.max=Math.max(1,p.total);progress.value=p.done;
    status.textContent='Checking '+p.done+' of '+p.total+' videos · '+state.pairs.length+' possible pairs';
    timer=setTimeout(()=>request('clip-status'),750);
   }else{
    const p=state.progress||{};
    status.textContent=[state.notice,p.error,p.total!=null?'Checked '+p.done+' of '+p.total+' videos.':'',p.failed?p.failed+' clips unavailable for visual comparison.':'',state.undo?'Can undo · '+state.undo_name:''].filter(Boolean).join(' ');
    if(route==='clip-status'||route==='clip-scan'){
     const refreshed=await api('clip-list',context);state={...state,...refreshed};review=true;at=0;
    }
   }
   scan.hidden=state.running;stop.hidden=!state.running;pairs.disabled=state.running;
   undo.hidden=!state.undo;undo.disabled=state.running;
   if(route!=='clip-status'||!state.running)render();
  }catch(error){
   status.textContent=error.message;status.append(button('Refresh',()=>request('clip-list')));
   if(writing)show();
  }finally{progress.hidden=!state.running;body.inert=false;working=false}
 }
 search.oninput=source.onchange=()=>{at=0;render()};
 await request('clip-list');
}
