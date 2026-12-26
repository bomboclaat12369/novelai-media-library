// Read-only native crops. The parent dialog and all keeper decisions stay intact.
const copyComparison=(()=>{
  const dialog=$('detailDialog'), status=$('detailStatus');
  const choices=[...$('detailRegions').querySelectorAll('[data-region]')];
  const roles={download:'Download',library:'Media Library',workbench:'Workbench',reference:'Reference',quarantine:'Quarantine'};
  const flags={manual:'Flagged for replacement',automatic:'Below resolution limit',cleared:'Flag cleared manually'};
  const buttons={}, sides=['Left','Right'];
  let active=null, request=null, region='center';
  const targets={
    pair:     ['compare','pairDetail'],
    compare:  ['zoom','compareDetail'],
    verified: ['verifiedZoom','verifiedDetail'],
    upgrade:  ['upgradeCount','upgradeDetail']
  };

  function pair(context){
    let left,right,body,reverse=false,labels=sides;
    if(context==='upgrade'){
      const state=upgradeReview,u=state?.plan.upgrades[state.index];
      if(!u)return;
      left=u.source;right=u.current;
      // The API binds the source first. Match the current photo on the left in the parent.
      reverse=true;labels=['Current','Incoming'];
      body=autoJob?autoDetailPair(left,right,u.pair,true):{
        mode:'upgrade',token:state.plan.token,revision:state.revision,group:u.group,left:left.id,right:right.id};
    }else if(context==='verified'){
      const move=verifiedPreview?.moves[verifiedIndex];
      if(!move)return;
      left=move.keeper;right=move.target;
      labels=['Keeper','Other copy'];
      body=autoJob?autoDetailPair(left,right,null,true):{
        mode:'move',token:verifiedPreview.token,revision:verifiedPreview.revision,left:left.id,right:right.id};
    }else{
      if(context==='pair'){
        if(members.length!==2)return;
        [left,right]=members;
      }else{
        [left,right]=['leftChoice','rightChoice'].map(id=>members.find(r=>r.id===Number($(id).value)));
      }
      if(!left||!right||left.id===right.id||left.unavailable||right.unavailable)return;
      if(autoJob)body=autoDetailPair(left,right);
      else if(historyModeActive()){
        const survivor=left.quarantined?right:left;
        if(historyData?.review_status!=='pending'||!!left.quarantined===!!right.quarantined||
           !survivor.match||survivor.reference)return;
        body={mode:'history',job:historyData.job,left:left.origin_id,right:right.origin_id};
      }else if(groups[groupIndex]&&seenRevision>=0&&!libraryScan()&&!(left.reference&&right.reference)){
        body={mode:'review',group:groups[groupIndex].id,revision:seenRevision,left:left.id,right:right.id};
      }
    }
    if(body&&body.left!=null&&body.right!=null&&body.left!==body.right){
      return {body,reverse,labels,files:[left,right],key:JSON.stringify([body,left.sha,right.sha,seenRevision,loadSerial])};
    }
  }

  function sameTarget(){
    return active&&dialog.open&&(!active.parent||active.parent.open)&&
      active.key===pair(active.context)?.key;
  }

  function refresh(context){
    const b=buttons[context];
    b.hidden=!pair(context);
    b.disabled=context==='pair'&&(busy||!!snapshot?.status.running||(historyModeActive()&&!!historyState?.running));
    if(active&&!sameTarget())close();
  }

  function clear(){
    if(request){
      request.controller.abort();
      clearTimeout(request.timeout);
      for(const url of request.urls)URL.revokeObjectURL(url);
      request=null;
    }
    for(const side of sides){
      $('detail'+side).replaceChildren();
      $('detail'+side+'Role').textContent=side;
      $('detail'+side+'Size').textContent='';
      $('detail'+side+'Crop').textContent='';
    }
    $('detailRetry').hidden=$('detailWait').hidden=true;
    status.textContent='';
    delete status.dataset.error;
  }

  function close(){
    const origin=active?.button;
    active=null;clear();
    if(dialog.open)dialog.close();
    if(origin?.isConnected&&!origin.hidden)origin.focus({preventScroll:true});
  }

  function check(test){
    if(!test)throw Error('Unavailable comparison');
  }
  async function decode(tile,file,position,current){
    const {width,height,role,x,y,w,h,png}=tile;
    check(Object.hasOwn(roles,role)&&[width,height,x,y,w,h].every(Number.isSafeInteger));
    check(width>0&&height>0&&w===Math.min(360,width)&&h===Math.min(360,height));
    check((!file.w||width===file.w)&&(!file.h||height===file.h));
    check(x===(position==='center'?Math.floor((width-w)/2):position.endsWith('right')?width-w:0));
    check(y===(position==='center'?Math.floor((height-h)/2):position.startsWith('bottom')?height-h:0));
    check(typeof png==='string'&&png.length<=1024*1024);
    const data=Uint8Array.from(atob(png),c=>c.charCodeAt(0));
    const header=new DataView(data.buffer);
    check(header.getUint32(0)===0x89504e47&&header.getUint32(4)===0x0d0a1a0a&&
          header.getUint32(12)===0x49484452&&header.getUint32(16)===w&&header.getUint32(20)===h);
    const img=new Image();
    img.src=URL.createObjectURL(new Blob([data],{type:'image/png'}));
    current.urls.push(img.src);
    await img.decode();
    check(img.naturalWidth===w&&img.naturalHeight===h);
    return {tile,img};
  }

  function present({tile,img},i){
    const side=sides[i],box=$('detail'+side),label=active.labels[i]+' · '+roles[tile.role];
    $('detail'+side+'Role').textContent=label;
    $('detail'+side+'Size').textContent=tile.width+' × '+tile.height+' px';
    const crop=$('detail'+side+'Crop');
    crop.textContent=tile.w+' × '+tile.h+' px at ('+tile.x+', '+tile.y+')';
    if(tile.role==='library'&&Object.hasOwn(flags,tile.replacement_status)){
      const badge=document.createElement('span');
      badge.className='detail-flag';badge.textContent=flags[tile.replacement_status];
      crop.append(badge);
    }
    img.alt=label+', '+region.replace('-',' ')+' detail';
    box.replaceChildren(img);
    // Keep the chosen corner in sight even in a narrow side-by-side view.
    box.scrollLeft=(box.scrollWidth-box.clientWidth)*(region==='center'?0.5:region.endsWith('right')?1:0);
    box.scrollTop=(box.scrollHeight-box.clientHeight)*(region==='center'?0.5:region.startsWith('bottom')?1:0);
  }

  async function load(position){
    if(!sameTarget())return close();
    clear();
    region=position;
    for(const b of choices)b.setAttribute('aria-pressed',String(b.dataset.region===region));
    status.textContent='Checking both originals…';
    $('detailWait').hidden=false;
    const current=request={controller:new AbortController(),urls:[]};
    current.timeout=setTimeout(()=>current.controller.abort(),20000);
    try{
      const payload=await reviewRequest('/api/compare-copies',{...active.body,region},current.controller.signal);
      if(current!==request)return;
      if(!sameTarget())return close();
      check(payload.region===position);
      const images=await Promise.all([payload.left,payload.right].map((tile,i)=>decode(tile,active.files[i],position,current)));
      if(current!==request)return;
      if(!sameTarget())return close();
      clearTimeout(current.timeout);
      $('detailWait').hidden=true;
      if(active.reverse)images.reverse();
      images.forEach(present);
      status.textContent='Original files checked. Look for lost detail, added marks or a different crop.';
    }catch{
      if(current!==request)return;
      if(!sameTarget())return close();
      clear();status.dataset.error='';
      status.textContent='Unable to verify both originals. Refresh the review or choose two directly matched photos.';
      $('detailRetry').hidden=false;
    }
  }

  function open(context){
    const button=buttons[context],target=pair(context);
    if(!target||active||busy||snapshot?.status.running||upgradeReview?.saving)return;
    active={context,button,parent:button.closest('dialog'),...target};
    dialog.showModal();
    load('center');
  }

  for(const [context,[anchor,id]] of Object.entries(targets)){
    const b=document.createElement('button');
    b.type='button';b.id=id;b.textContent='Compare detail';b.hidden=true;b.className='detail-trigger';
    b.setAttribute('aria-haspopup','dialog');b.onclick=()=>open(context);
    $(anchor).after(b);
    buttons[context]=b;
    const parent=b.closest('dialog');
    if(parent)parent.addEventListener('close',()=>{if(active?.parent===parent&&!parent.open)close()});
  }
  $('detailClose').onclick=close;
  $('detailRetry').onclick=()=>load(region);
  for(const b of choices)b.onclick=()=>load(b.dataset.region);
  dialog.addEventListener('cancel',e=>{e.preventDefault();close()});
  dialog.addEventListener('close',()=>{if(!dialog.open&&active)close()});
  window.addEventListener('pagehide',close);
  document.addEventListener('keydown',e=>{
    if(!dialog.open)return;
    e.stopImmediatePropagation();
    if(e.key==='Escape'){e.preventDefault();close();return}
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
    e.preventDefault();
    const i=choices.findIndex(b=>b.dataset.region===region);
    const index=e.key==='Home'?0:e.key==='End'?choices.length-1:
      (i+(e.key==='ArrowLeft'?-1:1)+choices.length)%choices.length;
    choices[index].focus();choices[index].click();
  },true);
  return {refresh};
})();
