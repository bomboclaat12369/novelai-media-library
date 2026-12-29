// Saved loops and source-frame matching. No duplicate-removal actions.
(() => {
 'use strict';
 const root=document.getElementById('nai-media-host')?.shadowRoot;if(!root)return;
 const API='http://127.0.0.1:8765';
 const request=(path,body)=>new Promise((resolve,reject)=>GM_xmlhttpRequest({method:body?'POST':'GET',url:API+path,
  headers:{'Content-Type':'application/json',Origin:'https://novelai.net'},data:body?JSON.stringify(body):null,timeout:240000,
  onload:r=>{try{const v=JSON.parse(r.responseText);if(r.status<200||r.status>=300)throw Error(v.error||'Video action failed');resolve(v)}catch(e){reject(e)}},
  onerror:()=>reject(Error('Start the companion and retry.')),ontimeout:()=>reject(Error('Video preparation timed out. Retry to reuse installed tools.'))}));
 const make=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e};
 const btn=(text,fn)=>{const b=make('button',text);b.type='button';b.onclick=fn;return b};
 const states=new WeakMap();
 const style=make('style');style.textContent=`.naiWorkflowOverlay{position:fixed;inset:0;background:#070a15dd;z-index:2147483600;display:flex;align-items:center;justify-content:center;padding:18px}.naiWorkflowPanel{background:#151a2c;border:1px solid #505a79;border-radius:14px;padding:20px;width:min(780px,95vw);max-height:94vh;overflow:auto;color:#eef0ff;font:14px system-ui}.naiWorkflowPanel video{width:100%;max-height:45vh;background:#080a12}.naiWorkflowPanel button{width:auto;padding:8px 12px;margin:4px}.naiWorkflowPanel input{width:120px;background:#0b1120;color:inherit;border:1px solid #56607d;border-radius:6px;padding:8px}.naiWorkflowPanel .nwRow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:10px 0}.naiWorkflowPanel .nwEndpoints{display:grid;grid-template-columns:1fr 1fr;gap:14px}.naiWorkflowPanel .nwEndpoints img{display:block;max-width:100%;height:72px;object-fit:contain}.naiLoopRail{font-size:10px!important;min-height:28px!important}`;root.append(style);
 function stop(video){const old=states.get(video);if(old){old.active=false;if(old.callback&&video.cancelVideoFrameCallback)video.cancelVideoFrameCallback(old.callback);video.removeEventListener('timeupdate',old.check);video.removeEventListener('ended',old.check);states.delete(video)}}
 function playLoop(video,range){
  stop(video);const state={active:true,range,source:video.currentSrc||video.src};states.set(video,state);video.loop=false;
  state.check=()=>{if(!state.active)return;if(!video.isConnected||(video.currentSrc||video.src)!==state.source){stop(video);return}if(!video.seeking&&(video.currentTime>=range.end||video.currentTime<range.start-.025)){const ended=video.ended;video.currentTime=range.start;if(ended)video.play().catch(()=>{})}};
  const tick=()=>{if(!state.active)return;state.check();if(state.active)state.callback=video.requestVideoFrameCallback(tick)};
  video.addEventListener('timeupdate',state.check);video.addEventListener('ended',state.check);
  if(video.requestVideoFrameCallback)state.callback=video.requestVideoFrameCallback(tick);
  video.currentTime=range.start;return video.play();
 }
 function identity(video){
  const direct=(video.currentSrc||video.src||'').match(/\/api\/media\/([0-9a-f]+)\/original/);if(direct)return direct[1];
  const ids=root.naiSlotMediaIds?.()||[];
  const stage=video.closest('.stage');if(stage)return ids[stage.id==='stage2'?1:0];
  const pane=video.closest('.naiTriplePane');if(pane){const panes=[...pane.parentNode.children].filter(n=>n.classList.contains('naiTriplePane'));return ids[panes.indexOf(pane)]}
 }
 async function editor(original){
  const id=identity(original);if(!id)throw Error('Select a saved video first.');
  const library=root.naiGetLibrary?.()||await request('/api/library');let media=library.media.find(m=>m.id===id);if(!media)return;
  const overlay=make('div'),panel=make('section');overlay.className='naiWorkflowOverlay';panel.className='naiWorkflowPanel';overlay.append(panel);
  const title=make('h2','Video loop & matching frame'),note=make('p','Edit boundaries while paused. Play loop locks the range; Loop off returns to ordinary playback.'),status=make('p');status.setAttribute('role','status');
  const video=make('video');video.controls=true;video.playsInline=true;video.crossOrigin='anonymous';video.src=original.currentSrc||original.src;original.pause();
  let mode='edit',busy=false,range=media.video_loop?{...media.video_loop}:{start:original.currentTime||0,end:Math.min((original.currentTime||0)+1,original.duration||Infinity)};
  const row=make('div');row.className='nwRow';const endpoints=make('div');endpoints.className='nwEndpoints';const fields={},pictures={},buttons=[];
  function paint(){for(const key of ['start','end'])fields[key].value=Number(range[key]||0).toFixed(6);for(const b of buttons)b.disabled=busy||(mode==='play'&&b.dataset.edit==='1');status.textContent=busy?'Preparing local frame controls…':mode==='play'?'Playing locked loop':'Editing · use frame steps to choose exact source timestamps';}
  const progress=make('progress');progress.hidden=true;progress.setAttribute('aria-label','Video action in progress');
  async function run(fn){if(busy)return;busy=true;progress.hidden=false;paint();try{await fn()}catch(e){status.textContent=e.message}finally{busy=false;progress.hidden=true;for(const b of buttons)b.disabled=mode==='play'&&b.dataset.edit==='1'}}
  function seek(seconds){return new Promise((resolve,reject)=>{video.pause();if(Math.abs(video.currentTime-seconds)<1e-7){resolve();return}const done=()=>{clearTimeout(timer);video.removeEventListener('seeked',done);resolve()};const timer=setTimeout(()=>{video.removeEventListener('seeked',done);reject(Error('Video seek timed out.'))},15000);video.addEventListener('seeked',done);video.currentTime=seconds})}
  function picture(key){try{const c=make('canvas');c.width=240;c.height=Math.max(1,Math.round(240*video.videoHeight/video.videoWidth));c.getContext('2d').drawImage(video,0,0,c.width,c.height);pictures[key].src=c.toDataURL('image/jpeg',.85)}catch{}}
  for(const key of ['start','end']){
   const box=make('div'),label=make('label',key==='start'?'Start (seconds)':'End (seconds)'),input=make('input'),img=make('img');img.alt=key+' frame';input.type='number';input.min='0';input.step='0.000001';input.setAttribute('aria-label',label.textContent);fields[key]=input;pictures[key]=img;label.append(input);
   input.onchange=()=>{if(mode==='play'){paint();return}range[key]=Number(input.value)};
   const lock=btn('Set '+key,()=>run(async()=>{stop(video);video.pause();const result=await request('/api/media/'+id+'/video-step',{seconds:video.currentTime,direction:0});await seek(result.seconds);range[key]=result.seconds;picture(key);paint()}));lock.dataset.edit='1';buttons.push(lock);
   box.append(label,lock,img);endpoints.append(box);
  }
  for(const [label,direction] of [['← Frame',-1],['Frame →',1]]){const b=btn(label,()=>run(async()=>{stop(video);const r=await request('/api/media/'+id+'/video-step',{seconds:video.currentTime,direction});await seek(r.seconds);status.textContent='Source frame at '+r.seconds.toFixed(6)+' s'}));b.dataset.edit='1';buttons.push(b);row.append(b)}
  async function save(){range={start:Number(fields.start.value),end:Number(fields.end.value)};if(!Number.isFinite(range.start)||!Number.isFinite(range.end)||range.start<0||range.end<=range.start||range.end>video.duration+.001)throw Error('Choose an end after the start and within the clip.');media=await request('/api/media/'+id+'/video-loop',{loop:range});root.naiApplyMediaUpdate?.(media)}
  const saveButton=btn('Save loop',()=>run(async()=>{await save();status.textContent='Loop saved.'}));saveButton.dataset.edit='1';
  const play=btn('Play loop',()=>run(async()=>{await save();mode='play';for(const f of Object.values(fields))f.disabled=true;await playLoop(video,range);paint()}));
  const edit=btn('Edit loop',()=>{mode='edit';stop(video);video.pause();for(const f of Object.values(fields))f.disabled=false;paint()});
  const off=btn('Loop off',()=>{stop(video);stop(original);mode='edit';for(const f of Object.values(fields))f.disabled=false;paint();status.textContent='Loop off. Saved boundaries retained.'});
  const clear=btn('Clear saved loop',()=>run(async()=>{stop(video);stop(original);media=await request('/api/media/'+id+'/video-loop',{loop:null});root.naiApplyMediaUpdate?.(media);status.textContent='Saved loop cleared.'}));clear.dataset.edit='1';
  const refs=make('section'),cards=make('div'),tools=make('div');
  const bound={character_id:media.character_id,video_sha256:media.sha256};
  const key=f=>f?{seconds:f.seconds,sha256:f.sha256}:null;
  const sameFrame=(a,b)=>a?.seconds===b?.seconds&&a?.sha256===b?.sha256;
  const frameLabels={current:'Saved',previous:'Previous',history:'Undo history'};
  let saved,previous,preview,missing;
  function reference(action,choice,seconds){
   if(!overlay.isConnected||!original.isConnected||identity(original)!==id)throw Error('The viewer changed. Reopen the editor.');
   const expected=key(action==='rebuild'&&choice.role==='current'?choice:saved);
   return request('/api/media/'+id+'/video-reference',{...bound,action,expected,choice:key(choice),seconds,confirmed:action==='release'});
  }
  function picturesForMatch(){
   cards.replaceChildren();
   for(const [label,f] of [['Saved',saved],['Previous',previous],['Preview',preview]]){
    if(!f)continue;
    const box=make('div'),caption=label+' · '+f.seconds.toFixed(6)+' s',img=make('img');
    img.alt=caption;img.src='data:image/jpeg;base64,'+f.jpeg;
    box.append(img,make('span',caption));cards.append(box);
   }
   const currentMissing=missing?.role==='current';
   if(missing){
    const label=frameLabels[missing.role];
    cards.append(make('span',label+' frame at '+missing.seconds.toFixed(6)+' s is missing. Rebuild checks the original video for an exact match.'));
   }else if(!saved)cards.prepend(make('span','No matching frame selected.'));
   rebuild.hidden=!missing;show.hidden=currentMissing;
   release.hidden=!saved;
   jump.hidden=!saved;restore.hidden=currentMissing||!previous;saveFrame.hidden=!preview;match.hidden=!saved||typeof root.naiFindMatchingSets!=='function';
  }
  async function inspect(){
   const state=await reference('inspect');
   const hint=state.missing;
   if(hint&&(!Object.hasOwn(frameLabels,hint.role)||state[hint.role]!=null||
      !Number.isFinite(hint.seconds)||hint.seconds<0||!/^[0-9a-f]{64}$/.test(hint.sha256)))throw Error('Cannot verify the missing frame. Reopen the editor.');
   saved=state.current;previous=state.previous;preview=null;missing=hint;
   picturesForMatch();tools.hidden=false;status.textContent='';
   if(steps[0].parentElement===row)jump.after(...steps);
  }
  const rebuild=btn('Rebuild missing frame',()=>run(async()=>{
   const target=missing;
   if(!target)return;
   status.textContent='Checking the original video and rebuilding the exact frame…';
   const result=await reference('rebuild',target);
   if(result?.rebuilt!==true)throw Error('Rebuild could not be confirmed. Reopen the editor.');
   const pending=preview,prior=saved,priorPrevious=previous;
   await inspect();
   const history=target.role==='history';
   const confirmed=history
    ? sameFrame(saved,prior)&&sameFrame(previous,priorPrevious)&&!sameFrame(missing,target)
    : sameFrame(target.role==='current'?saved:previous,target);
   if(!confirmed)throw Error('The frame changed. Check the current selection.');
   if(pending&&sameFrame(saved,prior)){preview=pending;picturesForMatch()}
   status.textContent=frameLabels[target.role]+' frame rebuilt at '+target.seconds.toFixed(6)+' s.'+
    (history?' Use Preview restore to check the checkpoint.':'');
  }));
  const jump=btn('Go to saved frame',()=>run(async()=>{
   if(!saved)return;
   await seek(saved.seconds);
   status.textContent='Saved matching frame at '+saved.seconds.toFixed(6)+' s';
  }));
  const show=btn('Preview current frame',()=>run(async()=>{
   video.pause();
   preview=null;picturesForMatch();
   if(video.seeking||video.readyState<2)throw Error('Wait for the video to finish seeking.');
   preview=await reference('preview',null,video.currentTime);picturesForMatch();
   status.textContent='Preview only. Save to change the matching frame.';
  }));
  const change=action=>run(async()=>{
   const choice=action==='save'?preview:previous;
   if(!choice)return;
   media=await reference(action,choice,choice.seconds);root.naiApplyMediaUpdate?.(media);
   await inspect();
   status.textContent=action==='save'?'Matching frame saved.':'Previous matching frame restored.';
  });
  const saveFrame=btn('Save preview as matching frame',()=>change('save'));
  const restore=btn('Restore previous frame',()=>change('restore'));
  const release=btn('Release matching frame',()=>{
   if(!saved||!confirm('Release the saved matching frame at '+saved.seconds.toFixed(6)+' s? A new verified Workbench transfer can then set a different frame. The video, thumbnail and loop stay unchanged. To restore this choice, do so before transferring.'))return;
   run(async()=>{
    media=await reference('release');root.naiApplyMediaUpdate?.(media);
    await inspect();
    status.textContent='Matching frame released. Preview the transfer again in Workbench.';
   });
  });
  const match=btn('Use frame to find sets',()=>run(async()=>{
   mode='edit';stop(video);video.pause();
   if(bound.video_sha256){
    const latest=await reference('inspect');
    if(!saved||latest.current?.sha256!==saved.sha256||latest.current.seconds!==saved.seconds)throw Error('The saved frame changed. Reopen the editor.');
   }else{
    media=await request('/api/media/'+id+'/video-frame',{seconds:video.currentTime});root.naiApplyMediaUpdate?.(media);
   }
   const blob=await new Promise((resolve,reject)=>GM_xmlhttpRequest({method:'GET',url:API+'/api/media/'+id+'/matching-frame',responseType:'blob',onload:r=>r.status===200?resolve(r.response):reject(Error('Frame unavailable')),onerror:()=>reject(Error('Frame unavailable'))}));
   const url=URL.createObjectURL(blob);close(false);
   await root.naiFindMatchingSets({queries:[{...media,url,video_frame_id:id}],chooseLabel:'Add video to this set',onChoose:async(sid,query,choice)=>{
    if(choice?.held){
      await request('/api/review-sets/'+sid+'/add',{media_ids:[id]});await root.naiReloadLibrary?.();return;
    }
    const latest=await request('/api/library');const other=latest.sets.filter(s=>s.id!==sid&&s.media_ids.includes(id));
    if(other.length&&!confirm('Move this video out of '+other.map(s=>s.name).join(', ')+' into the selected set?'))throw Error('No change made.');
    await request('/api/sets/'+sid,{add_media_ids:[id],preserve_placement:true});await root.naiReloadLibrary?.();
   }});
   // The matching modal owns this URL while open. Revoke when it disappears.
   const watcher=new MutationObserver(()=>{if(!root.querySelector('.naiMatchWrap')){URL.revokeObjectURL(url);watcher.disconnect()}});watcher.observe(root,{childList:true,subtree:true});
  }));match.dataset.edit='1';match.hidden=typeof root.naiFindMatchingSets!=='function';
  buttons.push(saveButton,play,edit,off,clear,match);row.append(saveButton,play,edit,off,clear);
  function close(resume=true){stop(video);video.pause();if(resume&&mode==='play')playLoop(original,range).catch(()=>{});else original.currentTime=video.currentTime;video.removeAttribute('src');video.load();overlay.remove();document.removeEventListener('keydown',escape,true)}
  const escape=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();close()}};
  const steps=[...row.children].slice(0,2);
  if(bound.video_sha256){
   refs.className='nwReferences';tools.hidden=true;
   match.textContent='Find Sets with saved frame';
   for(const b of [jump,show,saveFrame,restore,release,rebuild]){b.dataset.edit='1';buttons.push(b)}
   tools.append(rebuild,jump,show,saveFrame,restore,match,release);
   refs.append(make('strong','Matching frame'),make('span',' · Set searches and Workbench transfers. Thumb changes only the cover.'),cards,tools);
  }else refs.append(match);
  panel.append(title,note,video,refs,progress,status,endpoints,row,btn('Close',()=>close()));
  (root.fullscreenElement||root).append(overlay);document.addEventListener('keydown',escape,true);
  video.addEventListener('loadedmetadata',()=>{video.currentTime=original.currentTime||0},{once:true});paint();
  if(bound.video_sha256)run(inspect);
 }
 style.textContent+=`
  .nwReferences{margin:10px 0}.nwReferences>div:first-of-type{display:flex;gap:10px;margin:6px 0;flex-wrap:wrap;font-size:12px}
  .nwReferences img{display:block;width:170px;height:98px;object-fit:contain;background:#070a15;margin-bottom:4px}
  .naiWorkflowPanel:has(.nwReferences) video{max-height:35vh}
  .naiWorkflowPanel .nwEndpoints img:not([src]){display:none}
  #videoTools button.naiLoopRail[data-nai-loop],.naiFullscreenMarkerRail button.naiLoopRail[data-nai-loop]{white-space:normal!important;line-height:11px!important;min-height:28px!important;height:auto!important;width:50px!important;padding:2px 4px!important}
 `;
 let queued=false;
 function mount(){queued=false;for(const rail of root.querySelectorAll('#videoTools,.naiFullscreenMarkerRail')){
  if(rail.querySelector('[data-nai-loop]'))continue;
  const button=btn('Loop & frame',()=>{const video=rail.closest('.stage,.naiTriplePane,.naiThirdMedia')?.querySelector('video');if(video)editor(video).catch(e=>alert(e.message))});button.className='naiLoopRail';button.dataset.naiLoop='1';button.title='Edit loop or select a matching frame';rail.append(button);
 }}
 const observer=new MutationObserver(()=>{if(!queued){queued=true;queueMicrotask(mount)}});observer.observe(root,{childList:true,subtree:true});mount();
 root.naiVideoWorkflow={editor,playLoop,stop,identity};

 // Only the video bound to this viewer can be changed. No date is inferred from the file.
 const postSites=new Map([['smg','SMG forum'],['famousboard','FamousBoard'],['instagram','Instagram'],['x','X']]);
 const sourcePanel=`
  <style>
    :host{display:flex;flex-direction:column;max-height:91dvh;color-scheme:dark;--muted:#bcb6ad;--gold:#efcb91;
      font:14px/1.45 "Segoe UI",sans-serif;color:#f6f1e8;background:#191815}
    *{box-sizing:border-box}
    [hidden]{display:none!important}
    header,section,footer{padding:16px 20px}
    header,footer,.row{display:flex;align-items:center;justify-content:space-between;gap:8px}
    section{overflow:auto;overscroll-behavior:contain;min-height:0;border-block:1px solid #403c34}
    h2,h3,p{margin:0;overflow-wrap:anywhere}
    h2{font-size:19px}h3{font-size:14px;font-weight:600}p,small{color:var(--muted);font-size:13px}
    header>div{min-width:0}
    #clip{margin-top:4px;font-size:13px;max-height:12dvh;overflow:auto}
    button,input,select{padding:8px 10px;color:inherit;background:#272520;border:1px solid #514d43;border-radius:7px;font:inherit}
    button,summary{cursor:pointer}
    button:enabled:hover{border-color:var(--gold)}
    button:disabled{opacity:.45;cursor:default}
    :focus-visible{outline:2px solid var(--gold);outline-offset:2px}
    button.primary{background:var(--gold);color:#291e0d;border-color:var(--gold);font-weight:600}
    #close{font:22px/1 sans-serif;background:none;border:0;color:var(--muted)}
    article{border:1px solid #413c34;border-radius:8px;padding:11px;margin-top:8px;background:#211f1b;overflow-wrap:anywhere}
    article button{padding:4px 9px;font-size:13px}
    article strong{font-variant-numeric:tabular-nums}
    .row{flex-wrap:wrap}
    .controls{display:flex;gap:6px;flex-wrap:wrap}
    #unknown{margin-top:6px}
    #form,#confirmation{margin-top:18px;display:grid;gap:12px}
    .fields{display:grid;grid-template-columns:minmax(0,1fr) minmax(155px,1fr);gap:10px}
    label{font-size:13px;color:#d7d1c7;min-width:0}
    select,input:not([type=checkbox]){width:100%;display:block;font-size:14px;background:#100f0e;color:white;min-height:40px;margin-top:4px}
    .check{display:flex;align-items:flex-start;gap:9px;color:inherit;font-size:14px;cursor:pointer}
    input[type=checkbox]{flex:none;margin:2px 0;width:17px;height:17px;accent-color:var(--gold)}
    .warn{color:#ffc0a6}
    #hint:empty,#message:empty{display:none}
    #history{margin-top:18px;border-top:1px solid #403c34;padding-top:12px}
    summary{color:var(--gold)}
    #events p{padding-top:9px}
    #events strong{display:block;color:#ede9e0;font-weight:500}
    footer{flex-wrap:wrap}footer span{flex:1;min-width:138px;font-size:13px;overflow-wrap:anywhere}
    progress{width:100%;height:6px;accent-color:var(--gold)}
    #done{margin-left:auto}
    @media(max-width:400px){.fields{grid-template-columns:1fr}header,section,footer{padding:12px 14px}}
  </style>
  <header>
    <div><h2>Record source post</h2><p id="clip"></p></div>
    <button id="close" aria-label="Close">×</button>
  </header>
  <section id="body" hidden>
    <h3>Recorded sources</h3>
    <p id="unknown">Publication date unknown</p>
    <div id="posts"></div>
    <div id="confirmation" hidden>
      <h3 id="withdrawTitle"></h3>
      <p>This removes your entry from the current sources. Its history will remain.</p>
      <div class="controls"><button id="keep">Keep entry</button><button class="warn" id="withdraw">Confirm withdrawal</button></div>
    </div>
    <form id="form" autocomplete="off">
      <div class="row"><h3 id="heading">Add a source</h3><button type="button" id="reset" hidden>Cancel edit</button></div>
      <label>Site<select id="site" required><option value="">Choose a site</option></select></label>
      <div class="fields">
        <label>Post ID<input id="post" type="text" required spellcheck="false" autocapitalize="off" placeholder="ID only"></label>
        <label>Published on<input id="day" type="date" required min="1990-01-01"></label>
      </div>
      <p>Use the publication date shown on the post. The recording date may be different.</p>
      <p id="hint" class="warn"></p>
      <label class="check"><input id="verified" type="checkbox" required>I checked the post, verified its publication date and confirmed it shows this exact recording.</label>
      <button class="primary" type="submit" id="save" disabled>Record post</button>
    </form>
    <details id="history"><summary>Source history</summary><div id="events"></div></details>
  </section>
  <footer>
    <progress id="progress" hidden aria-label="Source posts"></progress>
    <span role="status" id="message"></span>
    <button id="retry" hidden>Refresh</button><button id="done">Close</button>
  </footer>`;
 root.naiRecordVideoPost=(item,index)=>{
  if(item?.media_type!=='video'||root.getElementById('naiVideoPosts'))return;
  const {id,character_id:owner,sha256:sha}=item;
  const selected=()=>{
   const current=root.naiFindMedia(id);
   return root.naiSlotMediaIds()[index]===id&&root.host.dataset.activeSlot===String(index)&&
     (!index||root.host.dataset.dual==='true')&&
     current?.media_type==='video'&&current.character_id===owner&&current.sha256===sha;
  };
  if(!selected())return;
  const dialog=make('dialog'),host=make('div');
  dialog.id='naiVideoPosts';
  dialog.setAttribute('aria-label','Record source post');
  dialog.style.cssText='position:fixed;inset:0;padding:0;margin:auto 2vw auto auto;width:min(455px,96vw);max-width:96vw;max-height:94dvh;border:1px solid #544e40;border-radius:14px;background:#191815;box-shadow:0 12px 50px #0009;overflow:hidden';
  const panel=host.attachShadow({mode:'open'});
  panel.innerHTML=sourcePanel;
  const el=key=>panel.getElementById(key);
  const form=el('form'),site=el('site'),post=el('post'),day=el('day'),verified=el('verified');
  const profile=root.naiGetLibrary().characters.find(c=>c.id===owner);
  el('clip').textContent=['Viewer '+(index?'B':'A'),profile?.name,item.original_name].filter(Boolean).join(' · ');
  for(const [value,name] of postSites)site.append(new Option(name,value));
  const now=new Date();
  day.max=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
  let state,editing,withdrawing,busy=false,writing=false,timer;
  const describe=r=>[postSites.get(r.site)||r.site||'Other source',r.post_id?'Post '+r.post_id:'ID unknown'].join(' · ');
  const samePost=r=>r.site===site.value&&r.post_id===post.value.trim();
  function ready(){
   const seen=state?.posts.find(r=>r!==editing&&r.post_date&&samePost(r));
   const instagram=site.value==='instagram';
   const validId=(instagram?/^[a-zA-Z0-9_-]{5,32}$/:/^[1-9][0-9]{0,18}$/).test(post.value.trim());
   const unchanged=editing&&samePost(editing)&&editing.post_date===day.value;
   const message=seen?'This post is already dated. Check it under Recorded sources.':
     site.value&&post.value&&!validId?(instagram?'Use the Instagram post code (5–32 letters, digits, _ or -).':'Use the numeric post ID only, up to 19 digits.'):
     day.value&&!day.validity.valid?'Use a real publication date from 1990 through today.':'';
   el('hint').textContent=message;
   el('save').disabled=busy||!state||!!message||unchanged||!verified.checked||!site.value||
     !validId||!day.value;
  }
  function update(){
   verified.checked=false;
   el('message').textContent='';
   ready();
  }
  for(const input of [site,post,day])input.oninput=input.onchange=update;
  verified.onchange=ready;
  function edit(row=null){
   editing=row;withdrawing=null;
   form.hidden=false;el('confirmation').hidden=true;
   el('heading').textContent=row?'Correct source':'Add a source';
   el('save').textContent=row?'Save correction':'Record post';
   el('reset').hidden=!row;
   site.value=row?.site||'';post.value=row?.post_id||'';day.value=row?.post_date||'';
   update();
   if(row)post.focus();
  }
  el('reset').onclick=el('keep').onclick=()=>edit();
  function confirmWithdrawal(row){
   edit();withdrawing=row;form.hidden=true;el('confirmation').hidden=false;
   el('withdrawTitle').textContent='Withdraw '+describe(row)+' · '+row.post_date+'?';
   el('keep').focus();
  }
  function paint(){
   el('body').hidden=false;
   el('posts').replaceChildren();el('events').replaceChildren();
   el('unknown').hidden=!!state.posts.length;
   el('done').textContent=state.posts.length?'Close':'Leave unknown';
   for(const row of state.posts){
    const article=make('article'),title=make('div');
    title.className='row';
    title.append(make('strong',describe(row)),make('span',row.post_date||'Date unknown'));
    const line=make('div'),actions=make('div');
    line.className='row';actions.className='controls';
    const canEdit=row.editable===true&&row.id&&postSites.has(row.site);
    line.append(make('small',canEdit?'Checked by you':'Read-only source'),actions);
    if(canEdit)actions.append(btn('Edit',()=>edit(row)),btn('Withdraw',()=>confirmWithdrawal(row)));
    article.append(title,line);
    if(row.conflict){
     const issue=make('p','Conflicting dates for this post. Check the original source.');
     issue.className='warn';article.append(issue);
    }
    el('posts').append(article);
   }
   el('history').hidden=!state.history.length;
   for(const h of state.history){
    const action={record:'Recorded',correct:'Corrected',withdraw:'Withdrawn'}[h.action]||'Source';
    const line=make('p');
    line.append(make('strong',[action,describe(h),h.post_date].filter(Boolean).join(' · ')));
    if(h.at)line.append(h.at.replace('T',' ').slice(0,16));
    el('events').append(line);
   }
   edit();
  }
  async function load(change){
   if(busy||!dialog.open)return;
   busy=true;writing=!!change;
   const start=Date.now(),message=el('message');
   const tick=()=>message.textContent=(writing?'Saving source':'Checking sources')+' · '+Math.floor((Date.now()-start)/1000)+'s';
   el('body').inert=el('retry').hidden=true;
   el('close').disabled=el('done').disabled=writing;
   el('progress').hidden=false;
   message.classList.remove('warn');
   tick();timer=setInterval(tick,1000);
   try{
    const invalid='The selected video changed. Close this panel and open it again.';
    if(!selected()||!sha||!owner)throw Error(invalid);
    const body=change?{character_id:owner,sha256:sha,revision:state.revision,...change}:undefined;
    const data=await request('/api/media/'+encodeURIComponent(id)+'/video-posts',body);
    if(!dialog.open)return;
    if(data.media_id!==id||data.character_id!==owner||data.sha256!==sha)throw Error(invalid);
    if(data.revision==null||!Array.isArray(data.posts)||!Array.isArray(data.history))throw Error('Could not verify the source history.');
    // Refresh the Library snapshot without reloading the two playing videos.
    if(change&&selected()){
     try{await root.naiOutfitRefreshLibrary()}
     catch{throw Error('Source saved. Refresh the Library to see the latest details.')}
    }
    if(!selected())throw Error(change?'Source saved for the previous video. Close this panel.':invalid);
    state=data;paint();
    el('body').inert=false;
    message.textContent=change?{record:'Source recorded.',correct:'Source corrected.',withdraw:'Source withdrawn.'}[change.action]:'';
   }catch(error){
    state=null;verified.checked=false;
    message.classList.add('warn');
    message.textContent=error.message;
    el('retry').hidden=!selected();
   }finally{
    clearInterval(timer);
    busy=writing=el('close').disabled=el('done').disabled=false;
    el('progress').hidden=true;
    ready();
   }
  }
  form.onsubmit=e=>{
   e.preventDefault();ready();
   if(el('save').disabled||withdrawing)return;
   const fields={site:site.value,post_id:post.value.trim(),post_date:day.value,verified:true};
   load(editing?{action:'correct',entry_id:editing.id,...fields}:{action:'record',...fields});
  };
  el('withdraw').onclick=()=>{if(state&&withdrawing)load({action:'withdraw',entry_id:withdrawing.id})};
  el('retry').onclick=()=>load();
  function close(){
   if(writing)return;
   clearInterval(timer);dialog.close();dialog.remove();
  }
  el('close').onclick=el('done').onclick=close;
  dialog.oncancel=e=>{e.preventDefault();close()};
  dialog.addEventListener('keydown',e=>e.stopPropagation());
  dialog.append(host);
  root.getElementById('modalRoot').append(dialog);
  dialog.showModal();load();
 };
})();
