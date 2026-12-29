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
    .naiScanReview :is(img,button):focus-visible{outline:2px solid #ffd781;outline-offset:2px;scroll-margin-block:12px}
    .naiScanSuggestion:focus-within{border-color:#ffd781}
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
    const escape=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();if(e.repeat)return;const zoom=dialog.querySelector('.naiMatchZoom');if(zoom)zoom.remove();else finish();}};
    document.addEventListener('keydown',escape,true);close.onclick=finish;wrap.onclick=e=>{if(e.target===wrap)finish();};
    dialog.tabIndex=-1;
    let lastClick;
    dialog.addEventListener('keydown',e=>{
      if(e.altKey||e.ctrlKey||e.metaKey||e.isComposing)return;
      const zoom=dialog.querySelector('.naiMatchZoom'),activate=e.key==='Enter'||e.key===' ';
      if(zoom){
        e.preventDefault();e.stopPropagation();
        if(!e.repeat&&(activate||e.key==='z'))zoom.remove();
        return;
      }
      if(e.key==='Tab'){
        const buttons=dialog.querySelectorAll('button:enabled:not([hidden]),select:enabled:not([hidden]),img[tabindex]');
        const first=buttons[0],last=buttons[buttons.length-1];
        if(saving||e.target===(e.shiftKey?first:last)){
          e.preventDefault();
          if(!saving)(e.shiftKey?last:first)?.focus();
        }
        return;
      }
      if(e.target.matches('select,input,textarea'))return;
      if(activate&&e.repeat){e.preventDefault();e.stopPropagation();return;}
      if(e.shiftKey||!views||saving||running||!review.dataset.mediaId)return;
      const number=/^[1-5]$/.test(e.key)?Number(e.key):0;
      const direction=e.key==='ArrowRight'?next:e.key==='ArrowLeft'?prev:null;
      const photo=e.target.closest('.naiScanSuggestion')?.querySelector('img')||review.querySelector('img');
      if(!number&&!direction&&e.key!=='z'&&!(activate&&e.target.matches('img')))return;
      e.preventDefault();e.stopPropagation();
      if(e.repeat)return;
      if(number){
        if(number>views[filter.value][index].results.length)return;
        if(number>3&&!expanded){expanded=true;paint();}
        review.querySelectorAll('.naiScanAssign')[number-1]?.focus();
      }else if(direction)direction.click();
      else (e.target.matches('img')?e.target:photo)?.click();
    },true);
    function image(mid,alt,container){
      const img=make('img');img.alt=alt;container.append(img);root.naiLoadThumbnail(mid,img);
      img.tabIndex=0;img.setAttribute('role','button');img.setAttribute('aria-label','Enlarge '+alt);
      img.onclick=()=>{
        if(saving||running||!img.currentSrc||dialog.querySelector('.naiMatchZoom'))return;
        const zoom=make('div','naiMatchZoom'),large=make('img');
        large.src=img.src;large.alt=alt;zoom.append(large);dialog.append(zoom);zoom.onclick=()=>zoom.remove();
        root.naiOutfitOriginal(mid).then(blob=>{if(zoom.isConnected){const url=URL.createObjectURL(blob);large.onload=large.onerror=()=>URL.revokeObjectURL(url);large.src=url;}}).catch(()=>{});
      };
      return img;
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
      dialog.focus({preventScroll:true});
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
      if(error.querySelector('.naiScanRetry'))error.replaceChildren();
      undo.hidden=!job.last_addition;
      undo.title=job.last_addition?'Undo the last addition · '+job.last_addition.filename:'';
      review.replaceChildren();delete review.dataset.mediaId;
      const list=views[filter.value];index=Math.max(0,Math.min(index,list.length-1));const row=list[index];
      session.cursor={filter:filter.value,index,mediaId:row?.media_id,nextId:list[index+1]?.media_id,expanded};
      filter.hidden=false;prev.hidden=next.hidden=!list.length;prev.disabled=index===0;next.disabled=index>=list.length-1;
      position.textContent=row?`${index+1} / ${list.length} · ${job.assigned_ids.length} grouped or held`:'';
      if(row){
        const keys=row.results.length>1?'1–'+row.results.length:'1';
        position.append('   |   ← → Browse · Z Enlarge'+(row.results.length?' · '+keys+' Highlight Set · Enter Confirm':''));
      }
      if(!row){
        review.style.display='block';
        const remaining=views.all.length;
        if(remaining){
          const show=make('button','','Show all remaining photos ('+remaining+')');
          show.onclick=()=>{filter.value='all';filter.onchange();};
          review.append(make('p','',filter.value==='stronger'?'No stronger leads remaining.':'No other possibilities remaining.'),show);
        }else{
          const incomplete=job.issues?.length||job.unsearchable_sets;
          review.append(make('p','',incomplete?'No more photos in these results.':'Scan complete. All photos in this scan are grouped or held.'));
        }
        review.tabIndex=-1;review.focus({preventScroll:true});return;
      }
      review.removeAttribute('tabindex');
      review.style.display='';review.dataset.mediaId=row.media_id;
      const source=make('div','naiScanSource'),suggestions=make('div','naiScanSuggestions');review.append(source,suggestions);source.append(make('h3','',row.name));image(row.media_id,row.name,source);source.append(make('p','naiMatchNote',row.placement),make('p','naiMatchNote',row.stronger?(job.matching_mode==='photoshoot'?'Stronger lead — compare the setting and shoot details.':'Stronger lead — compare the outfit details.'):'No strong lead — these are only the closest possibilities.'));
      for(const result of row.results.slice(0,expanded?5:3)){
        const card=make('article','naiMatchCard naiScanSuggestion');card.dataset.setId=result.set_id;card.append(make('h3','',result.name));const previews=make('div','naiMatchImages');card.append(previews);suggestions.append(card);
        for(const mid of result.matches)image(mid,'Example from '+result.name,previews);
        const held=destination.value==='under_review';
        const accept=make('button','naiScanAssign',(held?'Hold addition to ':'Add to ')+result.name);card.append(accept);
        const number=suggestions.childElementCount;
        accept.setAttribute('aria-keyshortcuts',String(number));
        card.querySelector('h3').prepend(number+' · ');
        accept.onclick=async e=>{
          if(saving||running||!accept.isConnected||dialog.querySelector('.naiMatchZoom'))return;
          // The next row can replace this button between clicks of one double-click.
          const subject=source.querySelector('img');
          const loaded=img=>img.complete&&img.naturalWidth>0;
          const examples=[...previews.querySelectorAll('img')];
          if(!loaded(subject)||!examples.some(loaded)){
            error.textContent='Wait for the photo and a Set example to load, then confirm again. You can also skip this photo. ';
            const retry=make('button','naiScanRetry','Retry previews');
            error.append(retry);
            retry.onclick=()=>{
              if(saving||running||!accept.isConnected)return;
              for(const img of [subject,...examples]){
                if(loaded(img)||!img.dataset.mid)continue;
                if(img.src&&img.complete)root.naiInvalidateThumbnail?.(img.dataset.mid);
                root.naiLoadThumbnail(img.dataset.mid,img);
              }
              subject.focus({preventScroll:true});
              error.replaceChildren();
            };
            return;
          }
          if(e.detail){
            if(e.detail>1||(lastClick&&lastClick.id!==row.media_id&&e.timeStamp-lastClick.at<400&&
               Math.hypot(e.clientX-lastClick.x,e.clientY-lastClick.y)<8)){
              subject.focus({preventScroll:true});return;
            }
            lastClick={id:row.media_id,at:e.timeStamp,x:e.clientX,y:e.clientY};
          }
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
      if(!root.activeElement?.matches('select'))source.querySelector('img').focus();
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
            // The companion counts every untested Set as unsearchable on this early exit.
            const empty=!job.scan_results?.length&&job.phase==='No ungrouped images to scan';
            const incomplete=job.issues?.length||(!empty&&job.unsearchable_sets);
            if(incomplete){error.textContent='Some images could not be checked. These results are incomplete.';status.textContent+='\nIncomplete coverage: '+(job.issues?.length||0)+' image issues; '+(job.unsearchable_sets||0)+' Sets without searchable images.';}
            position.textContent='';
            if(!job.cancelled&&job.scan_results?.length)rebuild(true);
            else if(!job.cancelled&&!incomplete)position.textContent=empty?'Scan complete.':'No suggestions available.';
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
    if(!closed&&!views)start.focus({preventScroll:true});
  };
})();
