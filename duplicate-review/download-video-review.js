function downloadVideoReview(currentJob, finished, legacy=false) {
  const dialog=el('dialog');
  const title=legacy?'Review older videos':'Review videos without audio';
  const endpoint=legacy?'legacy-video':'held-video';
  dialog.setAttribute('aria-label',title);
  dialog.style.cssText='width:min(920px,94vw);max-height:85vh;overflow:auto';
  const status=el('p','','muted');
  status.setAttribute('role','status');
  const rows=el('div'), controls=el('div',undefined,'row');
  const prev=button('Previous videos',()=>load(offset-24));
  const next=button('Next videos',()=>load(offset+24));
  const save=button('Accept selected as silent',()=>load(offset,'accept'),'primary');
  const scan=button('Scan collection folders',()=>load(0,'scan'));
  scan.hidden=!legacy;
  const close=button('Close',()=>dialog.close());
  controls.append(scan,prev,next,save,close);
  dialog.append(el('h2',title),status,controls,rows);
  document.body.append(dialog);
  let job,offset=0,busy=false,timer;
  const picked=new Map();
  function render(result) {
    offset=result.offset;
    picked.clear();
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
    save.disabled=true;
    for (const item of result.items) {
      const row=el('section',undefined,'match');
      row.style.cssText='display:block;margin:8px 0';
      const label=el('label'), check=el('input');
      check.type='checkbox';
      check.disabled=!item.eligible || !!result.running;
      check.onchange=()=>{
        if(check.checked) picked.set(item.key,legacy?{key:item.key,stamp:item.stamp}:{key:item.key,digest:item.digest});
        else picked.delete(item.key);
        save.disabled=!picked.size;
      };
      label.append(check,' '+item.name);
      row.append(label,el('p',item.reason,'muted'));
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
  }
  async function load(start,action='list') {
    if(busy)return;
    clearTimeout(timer);
    busy=true;
    rows.inert=controls.inert=true;
    try {
      const args={job,offset:start};
      if(action==='accept')args.selections=Array.from(picked.values());
      const result=await api(endpoint+'-'+action,args);
      if(job===currentJob() && dialog.open)render(result);
    } catch(e) { status.textContent=e.message; }
    finally {busy=false;rows.inert=controls.inert=false;}
  }
  dialog.oncancel=e=>{if(busy)e.preventDefault();};
  dialog.onclose=()=>{clearTimeout(timer);rows.replaceChildren();picked.clear();finished();};
  return ()=>{
    job=currentJob();
    prev.disabled=next.disabled=save.disabled=true;
    status.textContent='Checking saved videos…';
    dialog.showModal();
    load(0);
  };
}
