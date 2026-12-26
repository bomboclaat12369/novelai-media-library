function downloadVideoReview(currentJob, finished, legacy=false) {
  const dialog=el('dialog');
  const title=legacy?'Review older videos':'Review held videos';
  const endpoint=legacy?'legacy-video':'held-video';
  dialog.setAttribute('aria-label',title);
  dialog.style.cssText='width:min(920px,94vw);max-height:85vh;overflow:auto';
  const status=el('p','','muted');
  status.setAttribute('role','status');
  const rows=el('div'), controls=el('div',undefined,'row');
  controls.style.flexWrap='wrap';
  const prev=button('Previous videos',()=>load(offset-24));
  const next=button('Next videos',()=>load(offset+24));
  const save=button('Accept selected as silent',()=>load(offset,'accept'),'primary');
  const count=el('span',undefined,'muted');
  count.setAttribute('role','status');
  const clear=button('Clear all checks',()=>{
    picked.clear();
    rows.querySelectorAll('input:checked').forEach(check=>check.checked=false);
    updateSelection();
  });
  const scan=button('Scan collection folders',()=>load(0,'scan'));
  scan.hidden=!legacy;
  const close=button('Close',()=>dialog.close());
  controls.append(scan,prev,next,save,close,count,clear);
  dialog.append(el('h2',title),status,controls,rows);
  document.body.append(dialog);
  let job,offset=0,busy=false,timer,retryState;
  const picked=new Map();
  let pageKeys=[];
  const selectedHere=()=>pageKeys.filter(key=>picked.has(key)).map(key=>picked.get(key));
  function updateSelection(){
    const selected=selectedHere(),other=picked.size-selected.length;
    save.disabled=!selected.length;
    save.textContent=(selected.some(x=>x.hasAudio)?'Accept selected videos':'Accept selected as silent')+
      (other?' on this page':'');
    clear.hidden=count.hidden=!picked.size;
    count.textContent=selected.length+' checked here'+(other?' · '+other+' on other pages':'');
  }
  function render(result) {
    offset=result.offset;
    pageKeys=result.running?[]:result.items.map(item=>item.key);
    if(!result.running && offset===0 && result.items.length===result.total){
      for(const key of picked.keys())if(!pageKeys.includes(key))picked.delete(key);
    }
    rows.replaceChildren();
    status.textContent=result.total ? (offset+1)+'–'+(offset+result.items.length)+' of '+result.total+' videos' : 'All videos reviewed.';
    if(legacy) {
      if(result.running)status.textContent='Checking collection folders · '+result.checked+' videos checked';
      else if(result.message)status.textContent=result.message;
      else if(!result.scanned)status.textContent='Scan this collection’s folders to check existing videos for missing audio.';
      else status.textContent=result.files+' videos checked · '+result.total+' to review'+(result.skipped?' · '+result.skipped+' files or folders could not be checked':'');
      scan.disabled=!!result.running;
      if(result.running)timer=setTimeout(()=>load(offset),1500);
    }
    prev.disabled=offset===0;
    next.disabled=offset+result.items.length>=result.total;
    for (const item of result.items) {
      const row=el('section',undefined,'match');
      row.style.cssText='display:block;margin:8px 0';
      const label=el('label'), check=el('input');
      check.type='checkbox';
      check.disabled=!item.eligible || !!result.running;
      const entry=legacy?{key:item.key,stamp:item.stamp}:{key:item.key,digest:item.digest};
      if(!legacy && item.verifiedRetry)Object.assign(entry,{verifiedRetry:true,hasAudio:!!item.hasAudio});
      const previous=picked.get(item.key);
      if(previous && !result.running){
        if(item.eligible && previous.stamp===entry.stamp && previous.digest===entry.digest &&
           previous.verifiedRetry===entry.verifiedRetry && previous.hasAudio===entry.hasAudio)check.checked=true;
        else picked.delete(item.key);
      }
      check.onchange=()=>{
        if(check.checked)picked.set(item.key,entry);
        else picked.delete(item.key);
        updateSelection();
      };
      label.append(check,' '+item.name);
      row.append(label,el('p',item.reason,'muted'));
      if(!legacy && item.verifiedRetry)row.append(el('strong',item.hasAudio?'Verified copy · Audio track present':'Verified copy · Silent'));
      if(!legacy && item.retryable && item.retryToken) {
        const retry=button('Retry this video',()=>{
          if(busy)return;
          if(picked.size) {
            status.textContent='Accept or clear your selections before retrying a video.';
            status.scrollIntoView({block:'nearest'});
            return;
          }
          if(!confirm('Retry “'+item.name+'” from Instagram? Only this video will be requested. Your saved copy stays on hold for review.'))return;
          load(offset,'retry',item);
        });
        row.append(retry);
      }
      if(item.post) row.append(el('small',[item.post,item.position && 'Position '+item.position].filter(Boolean).join(' · ')));
      if(item.playable) {
        const video=el('video');
        video.preload='none';
        video.controls=true;
        video.style.cssText='display:block;max-width:100%;width:340px;max-height:260px';
        const identity=legacy?{stamp:item.stamp}:{digest:item.digest};
        video.src='/api/organizer/'+endpoint+'?'+new URLSearchParams({job,key:item.key,...identity,token:TOKEN});
        row.append(video);
      }
      rows.append(row);
    }
    updateSelection();
  }
  async function load(start,action='list',item) {
    if(busy)return;
    clearTimeout(timer);
    busy=true;
    rows.inert=controls.inert=true;
    try {
      const args={job,offset:start};
      if(action==='accept')args.selections=selectedHere();
      if(action==='retry'){
        args.selection={key:item.key,digest:item.digest,retryToken:item.retryToken};
        status.textContent='Starting one video retry…';
        status.scrollIntoView({block:'nearest'});
      }
      const result=await api(endpoint+'-'+action,args);
      if(job!==currentJob() || !dialog.open)return;
      if(action==='accept')for(const selection of args.selections)picked.delete(selection.key);
      if(action==='retry'){retryState=result;dialog.close();}
      else render(result);
    } catch(e) { status.textContent=e.message; }
    finally {busy=false;rows.inert=controls.inert=false;}
  }
  dialog.oncancel=e=>{if(busy)e.preventDefault();};
  dialog.onclose=()=>{clearTimeout(timer);rows.replaceChildren();picked.clear();finished(job===currentJob()?retryState:undefined);};
  return ()=>{
    job=currentJob();
    retryState=undefined;
    updateSelection();
    prev.disabled=next.disabled=save.disabled=true;
    status.textContent='Checking saved videos…';
    dialog.showModal();
    load(0);
  };
}
