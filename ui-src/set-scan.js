// On-demand, same-character Set assignment review. Never assigns from a score alone.
(() => {
  const root=document.getElementById('nai-media-host')?.shadowRoot;if(!root)return;
  const request=(...args)=>root.naiOutfitRequest(...args),sessions=new Map();
  const make=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)el.textContent=text;return el;};
  const style=make('style');style.textContent=`
    .naiScanReview{display:grid;grid-template-columns:minmax(150px,220px) minmax(0,1fr);gap:18px;margin-top:16px}
    .naiScanSource{min-width:0}.naiScanSource img{width:100%;height:330px;object-fit:contain;background:#090b18;cursor:zoom-in}
    .naiScanSource h3{overflow-wrap:anywhere}.naiScanSuggestions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:start}
    .naiScanSuggestions .naiMatchCard{height:auto}.naiScanTools{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}
    .naiScanTools select{width:auto;max-width:100%}.naiScanError{color:#ffd5aa;white-space:pre-wrap;margin:8px 0}
    @media(max-width:800px){.naiScanReview{grid-template-columns:1fr}.naiScanSource img{height:220px}.naiScanSuggestions{grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}}
  `;root.append(style);
  root.naiScanForSets=async (owner,targetSetId=null)=>{
    if(!owner){alert('Choose a character first.');return;}
    if(root.querySelector('.naiScanWrap'))return;
    let session;
    const wrap=make('div','naiMatchWrap naiScanWrap'),dialog=make('div','naiMatchDialog');dialog.setAttribute('role','dialog');dialog.setAttribute('aria-label','Scan for Sets');dialog.setAttribute('aria-modal','true');wrap.append(dialog);
    const head=make('div','naiMatchHead'),title=make('strong','',targetSetId?'Find missing Set images':'Scan for Sets'),close=make('button','','Close');head.append(title,close);
    const modeControl=root.naiMatchingModeControl(),mode=modeControl.select;mode.disabled=true;
    const info=make('p','naiMatchNote','Checks this character’s non-set images in Main, Review and Purgatory against existing Sets. Every assignment needs your approval. New images are indexed once; later scans reuse the cache. Close and reopen this window to return to the scan, or use Stop scan to end it.');
    const tools=make('div','naiScanTools'),start=make('button','','Start scan'),stop=make('button','','Stop scan'),filter=make('select'),prev=make('button','','Previous'),next=make('button','','Next');filter.setAttribute('aria-label','Scan result filter');stop.hidden=true;filter.hidden=true;prev.hidden=true;next.hidden=true;
    const undo=make('button','','Undo addition');undo.hidden=true;
    start.disabled=true;tools.append(start,stop,filter,prev,next,undo);
    const status=make('div','naiMatchStatus'),error=make('div','naiScanError'),progress=make('progress'),review=make('div','naiScanReview'),position=make('div','naiMatchNote');status.setAttribute('role','status');error.setAttribute('role','alert');progress.style.cssText='width:100%;min-height:12px;accent-color:#8e85ff';
    progress.setAttribute('aria-label','Set scan progress');
    status.textContent='Preparing Set scan…';
    const note=make('p','naiMatchNote','Stronger leads are a conservative similarity filter, not verified confidence. Other possibilities stay available. “No strong lead” does not prove an image has no matching Set.');
    if(targetSetId)info.textContent='Uses all searchable images in this Set to find missing members among this character’s non-set images in Main, Review and Purgatory. Select matches to add; nothing is assigned automatically.';
    dialog.append(head,modeControl.element,info,tools,status,error,progress,position,review,note);root.append(wrap);
    let closed=false,running=false,saving=false,ready=false,index=0,expanded=false,job=null,savedMode='outfit',previousFocus=root.activeElement;
    let views=null;
    function selectSession(value){
      savedMode=value;modeControl.update(value);
      const key=JSON.stringify([owner,targetSetId,value]);
      if(!sessions.has(key))sessions.set(key,{});
      session=sessions.get(key);job=views=null;
      destination.value=session.destination||'regular';destination.disabled=false;
      filter.replaceChildren();review.replaceChildren();delete review.dataset.mediaId;
      position.textContent='';filter.hidden=prev.hidden=next.hidden=undo.hidden=true;
    }
    mode.onchange=async()=>{if(running||saving||!ready)return;saving=true;mode.disabled=start.disabled=true;error.textContent='';try{const pref=await root.naiMatchingPreferences(owner,mode.value);selectSession(pref.mode);}catch(e){mode.value=savedMode;error.textContent=e.message;return;}finally{saving=false;mode.disabled=start.disabled=false;}if(!closed)await resume();};
    const finish=()=>{if(saving)return;closed=true;wrap.remove();document.removeEventListener('keydown',escape,true);if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true});};
    const escape=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();const zoom=dialog.querySelector('.naiMatchZoom');if(zoom)zoom.remove();else finish();}};
    document.addEventListener('keydown',escape,true);close.onclick=finish;wrap.onclick=e=>{if(e.target===wrap)finish();};
    function image(mid,alt,container){
      const img=make('img');img.alt=alt;container.append(img);root.naiLoadThumbnail(mid,img);
      img.onclick=()=>{if(!img.currentSrc)return;const zoom=make('div','naiMatchZoom'),large=make('img');large.src=img.src;large.alt=alt;zoom.append(large);dialog.append(zoom);zoom.onclick=()=>zoom.remove();root.naiOutfitOriginal(mid).then(blob=>{if(zoom.isConnected){const url=URL.createObjectURL(blob);large.onload=large.onerror=()=>URL.revokeObjectURL(url);large.src=url;}}).catch(()=>{});};return img;
    }
    // Rebuild once per server snapshot or successful assignment, never per click.
    function rebuild(restore){
      const assigned=new Set(job.assigned_ids);
      views={all:[],stronger:[],other:[]};
      for(const row of job.scan_results){
        if(assigned.has(row.media_id))continue;
        views.all.push(row);
        views[row.stronger?'stronger':'other'].push(row);
      }
      const saved=restore?session.cursor:null;
      const value=saved?.filter||filter.value||(job.matching_mode==='photoshoot'?'all':'stronger');
      filter.replaceChildren();
      for(const [id,label] of [['stronger','Stronger leads'],['other','Other possibilities'],['all','All remaining images']]){
        const option=make('option','',label+' ('+views[id].length+')');option.value=id;filter.append(option);
      }
      filter.value=value;
      if(saved){
        const found=views[value].findIndex(row=>row.media_id===saved.mediaId);
        const next=found<0&&saved.nextId?views[value].findIndex(row=>row.media_id===saved.nextId):-1;
        index=found>=0?found:next>=0?next:saved.index;
        expanded=found>=0&&saved.expanded;
      }
      paint();
    }
    const destination=root.naiSetDestination();destination.disabled=true;
    filter.after(destination);
    function pending(message){
      saving=true;error.textContent='';
      const controls=[...dialog.querySelectorAll('button,select')].filter(el=>!el.disabled);
      controls.forEach(el=>el.disabled=true);
      const previous=status.textContent,since=Date.now();
      progress.removeAttribute('value');progress.hidden=false;
      status.textContent=message;
      const timer=setInterval(()=>{status.textContent=message+' · '+Math.floor((Date.now()-since)/1000)+'s';},1000);
      return ()=>{
        clearInterval(timer);progress.hidden=true;status.textContent=previous;
        saving=false;controls.forEach(el=>el.disabled=false);
      };
    }
    async function applyScanChange(patch){
      if(!patch?.revision||!root.naiApplyLibraryPatch||patch.previous_revision!==job.scan_revision||
         root.naiGetLibrary()?.revision!==patch.previous_revision){
        await root.naiOutfitRefreshLibrary();
        return false;
      }
      const grid=root.getElementById('grid'),scroll=grid?.scrollTop;
      await root.naiApplyLibraryPatch(patch);
      if(root.naiGetLibrary()?.revision!==patch.revision)return false;
      if(grid)grid.scrollTop=scroll;
      job.scan_revision=patch.revision;
      return true;
    }
    function paint(){
      undo.hidden=!job.last_addition;
      undo.title=job.last_addition?'Undo the last addition · '+job.last_addition.filename:'';
      review.replaceChildren();delete review.dataset.mediaId;
      const list=views[filter.value];index=Math.max(0,Math.min(index,list.length-1));const row=list[index];
      session.cursor={filter:filter.value,index,mediaId:row?.media_id,nextId:list[index+1]?.media_id,expanded};
      filter.hidden=false;prev.hidden=next.hidden=!list.length;prev.disabled=index===0;next.disabled=index>=list.length-1;
      position.textContent=row?`${index+1} / ${list.length} · ${job.assigned_ids.length} grouped or held`:'';
      if(!row){review.style.display='block';review.append(make('p','','No images in this view. Choose All remaining images to inspect weaker or ambiguous suggestions.'));return;}
      review.style.display='';review.dataset.mediaId=row.media_id;
      const source=make('div','naiScanSource'),suggestions=make('div','naiScanSuggestions');review.append(source,suggestions);source.append(make('h3','',row.name));image(row.media_id,row.name,source);source.append(make('p','naiMatchNote',row.placement),make('p','naiMatchNote',row.stronger?(job.matching_mode==='photoshoot'?'Stronger lead — compare the setting and shoot details.':'Stronger lead — compare the outfit details.'):'No strong lead — these are only the closest possibilities.'));
      for(const result of row.results.slice(0,expanded?5:3)){
        const card=make('article','naiMatchCard naiScanSuggestion');card.dataset.setId=result.set_id;card.append(make('h3','',result.name));const previews=make('div','naiMatchImages');card.append(previews);suggestions.append(card);
        for(const mid of result.matches)image(mid,'Example from '+result.name,previews);
        const held=destination.value==='under_review';
        const accept=make('button','naiScanAssign',(held?'Hold addition to ':'Add to ')+result.name);card.append(accept);
        accept.onclick=async()=>{
          if(saving||running)return;
          const done=pending(held?'Holding addition…':'Adding photo…');
          let reconcile=false;
          try{
            const saved=await request(held?'/api/review-sets/scan-assign':'/api/sets/scan-assign',{job_id:job.id,media_id:row.media_id,set_id:result.set_id});
            job.last_addition=saved.last_addition;
            if(saved.last_addition){
              const cursors=session.additions??=new Map();
              cursors.set(saved.last_addition.id,session.cursor);
              // Only the most recent 20 actions can be undone.
              if(cursors.size>20)cursors.delete(cursors.keys().next().value);
            }
            job.assigned_ids.push(row.media_id);expanded=false;
            const applied=await applyScanChange(saved.patch);
            reconcile=!!saved.patch&&!applied;
          }catch(e){error.textContent=e.message;}finally{
            done();
            if(reconcile)await follow();
            else if(job.assigned_ids.includes(row.media_id))rebuild(false);
            else paint();
          }
        };
      }
      if(!row.results.length)suggestions.append(make('p','','No searchable Set examples are available.'));
      if(!expanded&&row.results.length>3){const more=make('button','','Show all five suggestions');more.onclick=()=>{expanded=true;paint();};source.append(more);}
    }
    destination.onchange=()=>{session.destination=destination.value;if(views)paint();};
    undo.onclick=async()=>{
      const addition=job?.last_addition;
      if(saving||running||!addition)return;
      const done=pending('Undoing addition…');
      let restored=false,local=false,warning='';
      try{
        const saved=await request('/api/undo',{entry_id:addition.id});
        restored=true;
        session.cursor=session.additions?.get(addition.id)||{filter:'all',mediaId:addition.media_id,index:0};
        session.additions?.delete(addition.id);
        local=await applyScanChange(saved.patch);
        if(local){
          job.last_addition=saved.last_addition;
          job.assigned_ids=job.assigned_ids.filter(mid=>mid!==addition.media_id);
        }
      }catch(e){warning=e.message;}
      finally{done();}
      // Only replay the local cursor when the Library and scan snapshots both matched.
      if(local)rebuild(true);
      else if(restored)await follow();
      else paint();
      if(warning)error.textContent=warning;
    };
    filter.onchange=()=>{index=0;expanded=false;paint();};prev.onclick=()=>{index--;expanded=false;error.textContent='';paint();};next.onclick=()=>{index++;expanded=false;error.textContent='';paint();};
    async function follow(fresh=false){
      if(closed||running||saving||!ready)return;
      running=true;stop.disabled=false;mode.disabled=start.disabled=true;error.textContent='';
      progress.hidden=false;progress.removeAttribute('value');
      status.textContent=fresh?'Starting Set scan…':'Checking Set scan…';
      filter.hidden=prev.hidden=next.hidden=undo.hidden=true;review.replaceChildren();delete review.dataset.mediaId;
      position.textContent='';views=job=null;
      const since=Date.now();
      const timer=setInterval(()=>{
        if(closed){clearInterval(timer);return;}
        position.textContent='Elapsed · '+Math.floor((Date.now()-since)/1000)+'s';
      },1000);
      const poll=()=>request('/api/sets/match-status?id='+encodeURIComponent(session.id));
      try{
        // A close during startup must not orphan the request or start it twice.
        if(fresh){
          session.starting=request('/api/sets/scan',{character_id:owner,matching_mode:mode.value,...(targetSetId?{target_set_id:targetSetId}:{})})
            .then(result=>{session.id=result.id;session.cursor=session.additions=null;return result;})
            .finally(()=>{delete session.starting;});
        }
        job=await (session.starting||poll());
        if(closed)return;
        index=0;expanded=false;filter.replaceChildren();
        while(!closed){
          if(job.id!==session.id||job.character_id!==owner||job.matching_mode!==savedMode)throw Error('Scan changed. Start a new scan.');
          stop.hidden=!job.running;
          status.textContent=(job.matching_mode==='photoshoot'?'Photoshoot · ':'Outfit · ')+job.phase+(job.running&&job.total?' · '+job.done+' / '+job.total:'');
          if(job.cached_images!==undefined)status.textContent+=' · '+job.cached_images+' cached, '+job.new_images+' newly indexed';
          if(job.total){progress.max=job.total;progress.value=job.done;}else progress.removeAttribute('value');
          if(!job.running){
            if(job.error)throw Error(job.error);
            status.textContent+=' · '+(job.elapsed_seconds||0).toFixed(1)+'s';
            if(job.issues?.length||job.unsearchable_sets){error.textContent='Some images could not be checked. These results are incomplete.';status.textContent+='\nIncomplete coverage: '+(job.issues?.length||0)+' image issues; '+(job.unsearchable_sets||0)+' Sets without searchable images.';}
            position.textContent='';
            if(!job.cancelled&&job.scan_results?.length)rebuild(true);
            break;
          }
          await new Promise(resolve=>setTimeout(resolve,800));if(!closed)job=await poll();
        }
      }catch(e){
        if(!closed){position.textContent=status.textContent='';error.textContent=e.message;}
      }finally{
        clearInterval(timer);running=false;
        if(!closed){mode.disabled=start.disabled=false;start.textContent=session.id?'Run new scan':'Start scan';stop.hidden=progress.hidden=true;}
      }
    }
    start.onclick=()=>follow(true);
    stop.onclick=async()=>{
      const id=job.id;
      const active=()=>!closed&&running&&job?.id===id;
      stop.disabled=true;
      try{
        await request('/api/sets/match-cancel',{id});
        if(active())status.textContent='Stopping after the current image…';
      }catch(e){if(active())error.textContent=e.message;}
      finally{if(active())stop.disabled=false;}
    };
    async function resume(){
      if(session.id||session.starting)await follow();
      else{start.textContent='Start scan';status.textContent=mode.value==='photoshoot'?'Ready. First use downloads a 331 MB scene model and builds the scene cache. All remaining images are shown by default; each assignment needs your approval.':'Ready. The scan changes nothing until you click Add to a Set.';}
    }
    try{const pref=await root.naiMatchingPreferences(owner);if(closed)return;selectSession(pref.mode);ready=true;mode.disabled=start.disabled=false;await resume();}catch(e){status.textContent='';error.textContent=e.message;}finally{if(!running)progress.hidden=true;}
    if(!closed)start.focus({preventScroll:true});
  };
})();
