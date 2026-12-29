// On-demand, same-character Set assignment review. Never assigns from a score alone.
(() => {
  const root=document.getElementById('nai-media-host')?.shadowRoot;if(!root)return;
  const request=(...args)=>root.naiOutfitRequest(...args),sessions=new Map();
  // A same-tab handoff, consumed at boot. No job IDs, owner IDs, photos or paths.
  // A new tab can copy sessionStorage, so leave it empty during normal use.
  const returns=new Map(),storageKey='nai.scan.return.1';
  let entry;
  try{
    if(location.hostname==='127.0.0.1'&&crypto.subtle){
      if(window===top)entry=window.navigation?.currentEntry?.key;
      else if(window.name==='suite-Library'&&!top.opener)entry='suite-Library';
    }
    if(entry){
      const raw=sessionStorage.getItem(storageKey);
      sessionStorage.removeItem(storageKey);
      const list=raw&&raw.length<8192?JSON.parse(raw):[];
      if(Array.isArray(list))for(const item of list.slice(-8)){
        if(!Array.isArray(item)||![6,7].includes(item.length))continue;
        const [tag,number,filter,index,expanded,held,undo]=item;
        if(typeof tag!=='string'||!/^[a-f0-9]{64}$/.test(tag)||!Number.isSafeInteger(number)||number<=0)continue;
        if(filter!==null&&(!['all','stronger','other'].includes(filter)||!Number.isSafeInteger(index)||index<0))continue;
        const cursor=filter?{filter,index,expanded:expanded===true}:null;
        if(cursor&&Array.isArray(undo)&&undo.length===4&&Number.isSafeInteger(undo[0])&&undo[0]>=0&&
           ['all','stronger','other'].includes(undo[1])&&Number.isSafeInteger(undo[2])&&undo[2]>=0&&typeof undo[3]==='boolean')
          cursor.undo=undo;
        returns.set(tag,{number,cursor,held:held===true});
      }
      window.addEventListener('pagehide',event=>{
        if(event.persisted)return;
        const saved=[];
        const add=(tag,n,c,held)=>{
          const item=[tag,n,c?.filter,c?.index,!!c?.expanded,held];
          if(c?.undo)item.push(c.undo);
          saved.push(item);
        };
        for(const [tag,s] of returns)add(tag,s.number,s.cursor,s.held);
        for(const s of sessions.values())if(s.tag&&s.number)
          add(s.tag,s.number,s.launching?null:s.cursor,s.destination==='under_review');
        if(saved.length)try{sessionStorage.setItem(storageKey,JSON.stringify(saved.slice(-8)))}catch{}
      });
    }
  }catch{entry=null;}
  const make=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)el.textContent=text;return el;};
  const style=make('style');style.textContent=`
    .naiScanReview{display:grid;grid-template-columns:minmax(150px,220px) minmax(0,1fr);gap:18px;margin-top:16px}
    .naiScanSource{min-width:0}.naiScanSource img{width:100%;height:330px;object-fit:contain;background:#090b18;cursor:zoom-in}
    .naiScanSource h3{overflow-wrap:anywhere}.naiScanSuggestions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:start}
    .naiScanSuggestions .naiMatchCard{height:auto}.naiScanTools{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}
    .naiScanTools select{width:auto;max-width:100%}.naiScanError{color:#ffd5aa;white-space:pre-wrap;margin:8px 0}
    .naiScanReview :is(img,button):focus-visible{outline:2px solid #ffd781;outline-offset:2px;scroll-margin-block:12px}
    .naiScanSuggestion:focus-within{border-color:#ffd781}
    .naiCheckImages{display:flex;gap:5px}.naiCheckImages img{flex:1;min-width:0;height:clamp(160px,26vw,330px);object-fit:contain;cursor:zoom-in}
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
    if(targetSetId){
      info.textContent='Compare photos from Main, Review and Purgatory with this Set. You choose which photos to add.';
      note.textContent='High similarity measures this Set alone. Other Sets can be similar too.';
    }
    dialog.append(head,modeControl.element,info,tools,status,error,progress,position,review,note);root.append(wrap);
    let closed=false,running=false,saving=false,ready=false,index=0,expanded=false,job=null,savedMode='outfit',previousFocus=root.activeElement;
    // The second opinion is temporary. Keep both scans' own review cursors and Undo.
    let views=null,check=null,canCheck=false,canReview=false,canRecheck=false,visit=null;
    const back=make('button','','Back to Photoshoot');
    back.hidden=true;tools.prepend(back);
    const currentOwner=()=>root.getElementById('characterSelect')?.value===owner;
    async function switchCheck(row){
      if(closed||running||saving||!ready)return;
      if(!currentOwner()){finish();return;}
      if(row&&(check||targetSetId||review.dataset.mediaId!==row.media_id))return;
      const instance=session.instance;
      const done=pending(row?'Checking Outfit scan…':'Returning to Photoshoot…');
      check=row?{row,number:session.number,revision:job.scan_revision,destination:destination.value}:null;
      visit=null;
      try{
        await selectSession({mode:check?'outfit':'photoshoot',scan_return_v1:instance,outfit_check_v1:true,outfit_review_v1:canReview,scan_recheck_v1:canRecheck});
      }finally{done();}
      if(closed||!currentOwner()){finish();return;}
      modeControl.element.hidden=info.hidden=destination.hidden=note.hidden=!!check;
      back.hidden=!check;start.hidden=false;error.textContent='';
      title.textContent=check?'Outfit · second opinion':'Scan for Sets';
      await resume();
      if(!closed&&check&&!review.firstChild)back.focus();
    }
    back.onclick=()=>switchCheck(null);
    async function selectSession({mode:value,scan_return_v1:instance,outfit_check_v1,outfit_review_v1,scan_recheck_v1}){
      canRecheck=scan_recheck_v1===true;
      canCheck=outfit_check_v1===true;
      canReview=outfit_review_v1===true;
      savedMode=value;modeControl.update(value);
      const key=JSON.stringify([owner,targetSetId,value,instance]);
      if(!sessions.has(key))sessions.set(key,{});
      session=sessions.get(key);job=views=null;
      if(entry&&instance&&!session.tag){
        try{
          const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify([entry,key])));
          session.tag=Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
          session.instance=instance;
          const saved=returns.get(session.tag);
          if(saved){
            returns.delete(session.tag);
            session.number=saved.number;
            session.cursor=saved.cursor;
            if(saved.held)session.destination='under_review';
          }
        }catch{}
      }
      destination.value=session.destination||'regular';destination.disabled=false;
      filter.replaceChildren();review.replaceChildren();delete review.dataset.mediaId;
      position.textContent='';filter.hidden=prev.hidden=next.hidden=undo.hidden=true;
    }
    mode.onchange=async()=>{if(running||saving||!ready)return;saving=true;mode.disabled=start.disabled=true;error.textContent='';try{await selectSession(await root.naiMatchingPreferences(owner,mode.value));}catch(e){mode.value=savedMode;error.textContent=e.message;return;}finally{saving=false;mode.disabled=start.disabled=false;}if(!closed)await resume();};
    const finish=()=>{if(saving)return;closed=true;wrap.remove();document.removeEventListener('keydown',escape,true);if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true});};
    const escape=e=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();if(e.repeat)return;const zoom=dialog.querySelector('.naiMatchZoom');if(zoom)zoom.remove();else if((check||visit)&&!running)switchCheck(null);else finish();}};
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
      if(e.shiftKey||(!views&&!check)||saving||running||!review.dataset.mediaId)return;
      const number=!check&&/^[1-5]$/.test(e.key)?Number(e.key):0;
      const direction=check?null:e.key==='ArrowRight'?next:e.key==='ArrowLeft'?prev:null;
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
    function checkedRow(result){
      const row=result.scan_results?.find(r=>r.media_id===check.row.media_id);
      const lead=row?.results[0];
      if(!currentOwner()||result.id!==session.id||result.character_id!==owner||result.matching_mode!=='outfit'||
         !result.scan||result.running||result.cancelled||result.error||result.scan_revision!==check.revision||
         result.assigned_ids.includes(check.row.media_id)||!lead||lead.in_purgatory||row.placement!==check.row.placement||
         result.issues?.length||result.unsearchable_sets||check.row.results.some(r=>r.set_id===lead.set_id))return null;
      return row;
    }
    function showCheck(){
      const row=checkedRow(job);
      if(!row){
        error.textContent='No current Outfit comparison for this photo. Return to Photoshoot to check the scan.';
        return;
      }
      const lead=row.results[0];
      start.hidden=true;
      review.dataset.mediaId=row.media_id;review.style.display='';
      const source=make('div','naiScanSource'),card=make('div','naiMatchCard');
      review.append(source,card);source.append(make('h3','',row.name));
      const photo=image(row.media_id,row.name,source);
      card.append(make('h3','','Closest in Outfit · '+lead.name),make('p','naiMatchNote','Compare the clothing details. This preview does not assign the photo.'));
      const previews=make('div','naiCheckImages');card.append(previews);
      for(const mid of lead.matches)image(mid,'Example from '+lead.name,previews);
      if(canReview){
        const open=make('button','','Review in Outfit');
        open.onclick=async e=>{
          if(running||saving||!open.isConnected||!check||!currentOwner())return;
          if(e.detail)lastClick={id:null,at:e.timeStamp,x:e.clientX,y:e.clientY};
          const done=pending('Checking the Outfit result…');
          const body=scanBody(session.number);
          try{
            const result=await request('/api/sets/scan-resume',body);
            if(checkedRow(result)?.results[0].set_id!==lead.set_id)throw Error('The Outfit result changed. Return to Photoshoot.');
            job=result;
          }catch(e){error.textContent=e.message;return;}
          finally{done();}
          // Borrow this one row. Never replace either ordinary scan's saved position.
          visit=body;
          destination.value=check.destination;
          session={...session,cursor:{filter:'all',index:0,mediaId:row.media_id},additions:new Map()};
          check=null;
          modeControl.element.hidden=destination.hidden=false;mode.disabled=true;
          modeControl.element.querySelector('p').textContent='This photo only. Check the destination before confirming. Your default mode stays unchanged.';
          title.textContent='Review in Outfit';
          rebuild(true);
        };
        card.append(open);
      }
      photo.focus();
    }
    // Rebuild once per server snapshot or successful assignment, never per click.
    function rebuild(restore){
      const assigned=new Set(job.assigned_ids);
      views={all:[],stronger:[],other:[]};
      for(const row of job.scan_results){
        if(assigned.has(row.media_id)||(visit&&row.media_id!==visit.compare_photo))continue;
        views.all.push(row);
        views[row.stronger?'stronger':'other'].push(row);
      }
      let saved=restore?session.cursor:null;
      // A reload can lose the Undo reply. Trust only the resumed job's membership count.
      if(saved?.undo){
        const [remaining,filter,index,expanded]=saved.undo;
        if(assigned.size===remaining&&index<views[filter].length)saved={filter,index,expanded};
      }
      const value=saved?.filter||filter.value||(job.matching_mode==='photoshoot'?'all':'stronger');
      filter.replaceChildren();
      for(const [id,label] of [['stronger',targetSetId?'High similarity to this Set':'Stronger leads'],['other','Other possibilities'],['all','All remaining images']]){
        const option=make('option','',label+' ('+views[id].length+')');option.value=id;filter.append(option);
      }
      filter.value=value;
      if(saved){
        const found=views[value].findIndex(row=>row.media_id===saved.mediaId);
        const next=found<0&&saved.nextId?views[value].findIndex(row=>row.media_id===saved.nextId):-1;
        index=found>=0?found:next>=0?next:saved.index;
        expanded=(found>=0||!saved.mediaId)&&saved.expanded;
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
      job.hintsStale=true; // A local change invalidates this snapshot, not the next scan.
      if(grid)grid.scrollTop=scroll;
      job.scan_revision=patch.revision;
      return true;
    }
    function paint(){
      if(error.querySelector('.naiScanRetry'))error.replaceChildren();
      undo.hidden=!job.last_addition||!!visit;
      undo.title=job.last_addition?'Undo the last addition · '+job.last_addition.filename:'';
      review.replaceChildren();delete review.dataset.mediaId;
      const list=views[filter.value];index=Math.max(0,Math.min(index,list.length-1));const row=list[index];
      session.cursor={filter:filter.value,index,mediaId:row?.media_id,nextId:list[index+1]?.media_id,expanded};
      filter.hidden=false;prev.hidden=next.hidden=!list.length;prev.disabled=index===0;next.disabled=index>=list.length-1;
      if(visit)filter.hidden=prev.hidden=next.hidden=true;
      position.textContent=row?`${index+1} / ${list.length} · ${job.assigned_ids.length} grouped or held`:'';
      if(row){
        const keys=row.results.length>1?'1–'+row.results.length:'1';
        position.append((visit?'   |   Z Enlarge':'   |   ← → Browse · Z Enlarge')+(row.results.length?' · '+keys+' Highlight Set · Enter Confirm':''));
      }
      if(!row){
        review.style.display='block';
        const remaining=views.all.length;
        if(remaining){
          const show=make('button','','Show all remaining photos ('+remaining+')');
          show.onclick=()=>{filter.value='all';filter.onchange();};
          const none=targetSetId?'No high-similarity photos remaining.':'No stronger leads remaining.';
          review.append(make('p','',filter.value==='stronger'?none:'No other possibilities remaining.'),show);
        }else{
          const incomplete=job.issues?.length||job.unsearchable_sets;
          review.append(make('p','',incomplete?'No more photos in these results.':'Scan complete. All photos in this scan are grouped or held.'));
        }
        review.tabIndex=-1;review.focus({preventScroll:true});return;
      }
      review.removeAttribute('tabindex');
      review.style.display='';review.dataset.mediaId=row.media_id;
      const source=make('div','naiScanSource'),suggestions=make('div','naiScanSuggestions');review.append(source,suggestions);
      source.append(make('h3','',row.name));image(row.media_id,row.name,source);
      const outside=canCheck&&!targetSetId&&session.number&&job.matching_mode==='photoshoot'&&
        row.outfit_choice==='outside'&&row.placement!=='Purgatory';
      let guidance=row.stronger?(job.matching_mode==='photoshoot'?'Stronger lead — compare the setting and shoot details.':'Stronger lead — compare the outfit details.'):'No strong lead — these are only the closest possibilities.';
      if(targetSetId){
        guidance=row.stronger?'High similarity to this Set.':'Lower similarity to this Set.';
        if(row.higher_elsewhere)guidance+=' Another Set scored higher in this scan.';
      }else if(outside&&job.hintsStale&&canRecheck){
        guidance='The Library changed. Rescan all eligible photos to return here. Outfit may need a separate scan.';
      }else if(job.matching_mode==='photoshoot'&&row.outfit_choice&&canReview&&job.hintsStale){
        guidance='The Library changed. Run a new Photoshoot scan to compare Outfit again.';
      }else if(job.matching_mode==='photoshoot'&&row.outfit_choice){
        const choice=row.outfit_choice;
        guidance=(row.stronger?'Stronger lead. ':'No strong lead. ')+(choice==='outside'?
          'Outfit’s closest Set is outside these five.':
          'Outfit ranked choice '+choice+' first.'+(choice>3&&!expanded?' Show all five to compare.':''));
      }
      source.append(make('p','naiMatchNote',row.placement),make('p','naiMatchNote',guidance));
      if(outside&&(!job.hintsStale||canRecheck)){
        const compare=make('button','',job.hintsStale?'Rescan and return here':'Check this photo in Outfit');
        compare.onclick=()=>{
          if(!compare.isConnected||!currentOwner()||review.dataset.mediaId!==row.media_id)return;
          if(job.hintsStale)follow(true,{mid:row.media_id,number:session.number,filter:filter.value,placement:row.placement});
          else switchCheck(row);
        };
        source.append(compare);
      }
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
          if(visit&&(!currentOwner()||row.media_id!==visit.compare_photo||job.id!==session.id))return;
          const done=pending(held?'Holding addition…':'Adding photo…');
          let reconcile=false;
          try{
            const saved=await request(held?'/api/review-sets/scan-assign':'/api/sets/scan-assign',{...visit,job_id:job.id,media_id:row.media_id,set_id:result.set_id});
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
            if(visit)finishVisit(held);
            else if(reconcile)await follow();
            else if(job.assigned_ids.includes(row.media_id))rebuild(false);
            else paint();
          }
        };
      }
      if(!row.results.length)suggestions.append(make('p','','No searchable Set examples are available.'));
      if(!expanded&&row.results.length>3){const more=make('button','','Show all five suggestions');more.onclick=()=>{expanded=true;paint();};source.append(more);}
      if(!root.activeElement?.matches('select'))source.querySelector('img').focus();
    }
    function finishVisit(held){
      const saved=job.last_addition?.media_id===visit.compare_photo&&session.additions.has(job.last_addition.id);
      review.replaceChildren();delete review.dataset.mediaId;views=null;destination.hidden=true;
      undo.hidden=!saved;
      position.textContent=saved?(held?'Addition held for review.':'Photo added to the Set.'):'Save unconfirmed. Check Tools → Undo history before trying again.';
      back.focus();
    }
    destination.onchange=()=>{session.destination=destination.value;if(views)paint();};
    undo.onclick=async()=>{
      const addition=job?.last_addition;
      if(saving||running||!addition)return;
      let back=session.additions?.get(addition.id);
      if(!back){
        // A previous reload dropped the in-memory cursor. Count visible rows before the addition.
        const row=job.scan_results.find(r=>r.media_id===addition.media_id);
        const current=filter.value===(row?.stronger?'stronger':'other')?filter.value:'all';
        let index=0;
        for(const candidate of job.scan_results){
          if(candidate===row)break;
          if(candidate===views[current][index])index++;
        }
        back={filter:current,mediaId:addition.media_id,index};
      }
      if(session.cursor)session.cursor.undo=[job.assigned_ids.length-1,back.filter,back.index,!!back.expanded];
      const done=pending('Undoing addition…');
      let restored=false,local=false,warning='';
      try{
        const saved=await request('/api/undo',{entry_id:addition.id});
        restored=true;
        session.cursor=back;
        session.additions?.delete(addition.id);
        local=await applyScanChange(saved.patch);
        if(local){
          job.last_addition=saved.last_addition;
          job.assigned_ids=job.assigned_ids.filter(mid=>mid!==addition.media_id);
        }
      }catch(e){warning=e.message;}
      finally{done();}
      // Only replay the local cursor when the Library and scan snapshots both matched.
      if(visit){await switchCheck(null);}
      else if(local)rebuild(true);
      else if(restored)await follow();
      else paint();
      if(warning)error.textContent=warning;
    };
    filter.onchange=()=>{index=0;expanded=false;paint();};prev.onclick=()=>{index--;expanded=false;error.textContent='';paint();};next.onclick=()=>{index++;expanded=false;error.textContent='';paint();};
    const scanBody=number=>({character_id:owner,matching_mode:mode.value,...(targetSetId?{target_set_id:targetSetId}:{}),
      ...(number?{scan_instance:session.instance,scan_number:number}:{}),
      ...(check?{photoshoot_number:check.number,compare_photo:check.row.media_id}:{})});
    async function follow(fresh=false,recheck=null){
      if(closed||running||saving||!ready)return;
      if((check||recheck)&&!currentOwner()){finish();return;}
      back.disabled=true;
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
      const bodyFor=number=>recheck?{...scanBody(number),recheck_photo:recheck.mid,recheck_number:recheck.number}:scanBody(number);
      const poll=()=>check||recheck?request('/api/sets/scan-resume',bodyFor(session.number)):
        request('/api/sets/match-status?id='+encodeURIComponent(session.id));
      try{
        // A close during startup must not orphan the request or start it twice.
        const joining=!!session.starting;
        if(fresh||(!session.id&&!session.starting&&session.number)){
          let number=session.number;
          if(fresh&&session.tag){
            const [hi,lo]=crypto.getRandomValues(new Uint32Array(2));
            number=(hi>>>12)*2**32+lo+1;
          }
          const body=bodyFor(number);
          const previous=session.number;
          session.number=number;
          session.launching=fresh;
          session.starting=request(fresh?'/api/sets/scan':'/api/sets/scan-resume',body)
            .then(result=>{
              if(!fresh&&(!result.scan||!result.id||result.character_id!==owner||result.matching_mode!==savedMode))
                throw Error('This scan is no longer available. Start a new scan.');
              session.id=result.id;
              if(fresh)session.cursor=session.additions=null;
              return result;
            })
            .catch(e=>{session.number=fresh||check?previous:null;throw e;})
            .finally(()=>{delete session.starting;delete session.launching;});
        }
        job=await (session.starting||poll());
        if((check||recheck)&&(fresh||joining)&&!closed&&!job.running)job=await poll();
        if(closed)return;
        index=0;expanded=false;filter.replaceChildren();
        while(!closed){
          if((check||recheck)&&!currentOwner()){finish();return;}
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
            if(recheck&&!job.cancelled){
              const row=job.scan_results?.find(r=>r.media_id===recheck.mid);
              if(!job.scan||!row||row.placement!==recheck.placement||job.assigned_ids.includes(recheck.mid))
                throw Error('This photo is no longer available in the new scan.');
              const sameFilter=recheck.filter===(row.stronger?'stronger':'other');
              session.cursor={mediaId:row.media_id,filter:sameFilter?recheck.filter:'all',index:0};
            }
            if(!job.cancelled&&check)showCheck();
            else if(!job.cancelled&&job.scan_results?.length)rebuild(true);
            else if(!job.cancelled&&!incomplete)position.textContent=empty?'Scan complete.':'No suggestions available.';
            break;
          }
          await new Promise(resolve=>setTimeout(resolve,800));if(!closed)job=await poll();
        }
      }catch(e){
        if(!closed){
          position.textContent=status.textContent='';
          error.textContent=e.message;
          if(check&&!fresh)status.textContent='A new Outfit scan checks all eligible photos again.';
        }
      }finally{
        clearInterval(timer);running=false;
        if(!closed){back.disabled=mode.disabled=start.disabled=false;start.textContent=check?'Run new Outfit scan':session.id?'Run new scan':'Start scan';stop.hidden=progress.hidden=true;}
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
      if(session.id||session.starting||session.number)await follow();
      else if(check){start.textContent='Start Outfit scan';status.textContent='A full Outfit scan is needed to compare this photo. No assignments will be made.';filter.hidden=prev.hidden=next.hidden=undo.hidden=true;}
      else{start.textContent='Start scan';status.textContent=mode.value==='photoshoot'?'Ready. First use downloads a 331 MB scene model and builds the scene cache. All remaining images are shown by default; each assignment needs your approval.':'Ready. The scan changes nothing until you click Add to a Set.';}
    }
    try{const pref=await root.naiMatchingPreferences(owner);if(closed)return;await selectSession(pref);if(closed)return;ready=true;mode.disabled=start.disabled=false;await resume();}catch(e){status.textContent='';error.textContent=e.message;}finally{if(!running)progress.hidden=true;}
    if(!closed&&!views)start.focus({preventScroll:true});
  };
})();
