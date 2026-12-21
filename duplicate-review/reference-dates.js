// Read-only date review. Keep the organizer's selection, gallery and scroll position intact.
(()=>{
 const launch=button('Reference dates',openDates);
 launch.id='referenceDates';
 launch.title='Browse this collection by date, including discarded photos';
 $('manualFind').before(launch);
 const css=el('style');
 css.textContent=`
 #dateReview,#dateDetail{box-sizing:border-box;width:97vw;height:95dvh;max-width:97vw;max-height:95dvh;padding:0;
    background:#161412;color:#f6f3ed;border:1px solid #534b40;border-radius:14px;overflow:hidden}
 #dateReview[open],#dateDetail[open]{display:flex;flex-direction:column}
 #dateReview::backdrop,#dateDetail::backdrop{background:#050402ce}
 #dateReview [hidden]{display:none!important}
 #dateReview .drLine,#dateDetail .drLine{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:10px 16px;border-bottom:1px solid #413a32}
 #dateReview h2{font-size:19px;margin:0 8px 0 0}
 #dateReview .drSub,#dateDetail .drSub{font-size:13px;color:#c8bfae;overflow-wrap:anywhere;flex:1;min-width:135px}
 #dateReview .drControls{background:#221f1c}
 #dateReview :is(select,input),#dateReview button,#dateDetail button{font-size:13px;min-height:32px;max-width:100%}
 #dateReview label{display:inline-flex;gap:6px;align-items:center;font-size:13px}
 #dateReview input[type=date]{width:146px;color-scheme:dark}
 #dateReview input[type=range]{width:90px;accent-color:#f0c574}
 #dateReview .drGrid{position:relative;flex:1;overflow-y:auto;min-height:0;scrollbar-gutter:stable;overflow-anchor:none}
 #dateReview .drStrip{position:absolute;display:grid;gap:10px;left:14px;right:14px;align-items:stretch}
 #dateReview .drCard{position:relative;border:1px solid #443d34;background:#221f1c;border-radius:8px;overflow:hidden;display:flex;flex-direction:column;min-width:0}
 #dateReview .drImage{flex:1;min-height:0;width:100%;padding:0;background:#0e0c0b;border:none;border-radius:0;position:relative;cursor:zoom-in;overflow:hidden}
 #dateReview .drImage img{display:block;width:100%;height:100%;object-fit:contain}
 #dateReview .drTag{position:absolute;left:6px;top:6px;background:#352321ee;color:#ffc5af;padding:3px 6px;border-radius:4px;font-size:11px}
 #dateReview .drDay{width:100%;height:34px;display:flex;gap:6px;justify-content:space-between;align-items:center;border:none;
    background:transparent;font-weight:600;border-radius:0;padding:4px 8px;white-space:nowrap;font-variant-numeric:tabular-nums}
 #dateReview .drDay:hover,#dateReview .drDay:focus-visible{background:#433522}
 #dateReview .drDay small{color:#c8bfae;text-overflow:ellipsis;overflow:hidden;font-weight:400}
 #dateReview .drCard.estimated .drDay,#dateReview .drHint{color:#efc878}
 #dateReview .drCard.boundary{border-color:#f2c777}
 #dateReview .drCard.boundary .drDay{background:#573f20}
 #dateReview .drCard.earlier .drDay{background:#452826}
 #dateReview .drEmpty{padding:42px 16px;text-align:center;color:#ccc5bb}
 #dateReview progress{accent-color:#efc878}
 #dateDetail .drFull{display:block;min-height:0;width:100%;flex:1;object-fit:contain;background:#090807}
 #dateReview button:focus-visible,#dateDetail button:focus-visible{outline:2px solid #ffda96;outline-offset:-2px}
 `;
 document.head.append(css);
 async function openDates(){
  if(!data?.job||!data.scope){toast('Open a saved collection first.');return}
  const context={job:data.job,scope:data.scope};
  const panel=el('dialog');panel.id='dateReview';panel.setAttribute('aria-labelledby','drTitle');
  panel.innerHTML=`
   <div class="drLine"><h2 id="drTitle">Reference dates</h2><span class="drSub" data-owner></span>
     <progress aria-label="Reading photo dates"></progress><span role="status" data-count></span>
     <button data-close>Close</button></div>
   <div class="drLine drControls" hidden>
     <select aria-label="Photo order"><option value="1">Oldest first</option><option value="-1">Newest first</option></select>
     <select aria-label="Photo status"><option value="all">All including discarded</option><option value="discard">Discarded only</option><option value="keep">Hide discarded</option><option value="available">Available photos</option><option value="missing">Unavailable only</option></select>
     <select aria-label="Date evidence"><option value="all">All dates</option><option value="record">Recorded posts</option><option value="estimate">Estimates only</option><option value="unknown">Undated only</option></select>
     <select aria-label="Jump to month"></select>
     <label>Size <input type="range" min="140" max="330" step="10" value="200"></label>
     <span style="flex:1"></span><label>First eligible day <input type="date" min="1990-01-01"></label>
     <button data-clear>Clear</button>
   </div>
   <div class="drLine"><span class="drSub" data-note></span><span class="drHint" data-range></span></div>
   <div class="drEmpty" hidden></div>
   <div class="drGrid" tabindex="0" aria-label="Photos by date"><div></div></div>`;
  const q=s=>panel.querySelector(s),grid=q('.drGrid'),spacer=grid.firstChild,count=q('[data-count]'),note=q('[data-note]');
  const [order,disposition,evidence,jump]=panel.querySelectorAll('select');
  const size=q('input[type=range]'),cut=q('input[type=date]'),empty=q('.drEmpty');
  const owner=$('collectionPicker').selectedOptions[0]?.textContent||'';
  q('[data-owner]').textContent=owner;
  q('[data-close]').onclick=()=>panel.close();
  note.textContent='Checking saved posts and image metadata, including discarded photos…';
  document.body.append(panel);panel.showModal();
  const start=Date.now(),timer=setInterval(()=>{count.textContent='Reading dates · '+Math.floor((Date.now()-start)/1000)+'s'},1000);
  let rows=[],shown=[],cols=1,height=1,raf=0,ready=false;
  const strips=new Map(),range=q('[data-range]');
  const observer=new ResizeObserver(()=>{if(ready)layout(true)});
  panel.onclose=()=>{clearInterval(timer);observer.disconnect();cancelAnimationFrame(raf);panel.remove()};
  const stamp=r=>r.date?(r.date.estimate?'~ ':'')+r.date.day:'Undated';
  const source=r=>r.date?[r.date.source,r.date.copy?'Confirmed copy':'',r.date.post&&r.date.day!==r.date.post?'Post '+r.date.post:''].filter(Boolean).join(' · '):'No usable date';
  const status=r=>[r.discarded?'Discarded':'',r.unresolved?'Unresolved':'',r.missing?'Unavailable':''].filter(Boolean).join(' · ');
  function preview(day){
   cut.value=day;
   if(!cut.value){
    note.textContent='Click a photo to enlarge it or a date to preview a cutoff. ~ means estimated. Undated photos appear last.';
   }else{
    const old=rows.filter(r=>r.date?.post&&r.date.post<day).length;
    const early=rows.filter(r=>r.date?.estimate&&r.date.day<day&&(!r.date.post||r.date.post>=day)).length;
    note.textContent='Preview only · '+old.toLocaleString()+' photos posted before '+day+' · '+early.toLocaleString()+' earlier estimates to review · includes discarded photos. No changes saved.';
   }
   q('[data-clear]').disabled=!cut.value;
   reset();draw();
  }
  function detail(index){
   const d=el('dialog'),pic=el('img'),line=el('div',undefined,'drLine'),caption=el('span',undefined,'drSub');
   d.id='dateDetail';d.setAttribute('aria-label','Photo detail');pic.className='drFull';
   const prev=button('← Previous',()=>show(index-1)),next=button('Next →',()=>show(index+1));
   const choose=button('Use this date',()=>{preview(shown[index].date.day);d.close()},'primary');
   line.append(caption,choose,prev,next,button('Close',()=>d.close()));
   function show(i){
    if(i<0||i>=shown.length)return;
    index=i;const row=shown[i];
    caption.textContent=[(i+1)+' / '+shown.length,stamp(row),source(row),status(row),row.name].filter(Boolean).join(' · ');
    prev.disabled=!i;next.disabled=i===shown.length-1;choose.disabled=!row.date;
    if(row.missing){pic.removeAttribute('src');pic.alt='Image unavailable';return}
    pic.alt=row.name;pic.src=imageURL(row.id,2000,context);
    pic.onerror=()=>{pic.alt='Preview unavailable. Reopen Reference dates if the inventory changed.'};
   }
   d.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();show(index+(e.key==='ArrowLeft'?-1:1))}};
   d.onclose=()=>{d.remove();const row=Math.floor(index/cols);
    if(row*height<grid.scrollTop||(row+1)*height>grid.scrollTop+grid.clientHeight)grid.scrollTop=row*height;
    draw();grid.focus({preventScroll:true})};
   d.append(line,pic);document.body.append(d);show(index);d.showModal();
  }
  function card(r,index){
   const box=el('div',undefined,'drCard'),img=el('img'),open=button('',()=>detail(index),'drImage');
   open.setAttribute('aria-label','Enlarge '+r.name);
   open.title=[r.name,source(r),status(r)].filter(Boolean).join(' · ');
   if(r.missing){open.textContent='Image unavailable';open.disabled=true}
   else{
    img.alt=r.name;img.loading='lazy';img.decoding='async';
    img.onerror=()=>{open.textContent='Preview unavailable'};
    img.src=imageURL(r.id,480,context);open.append(img);
   }
   if(status(r))open.append(el('span',status(r),'drTag'));
   const pick=button(stamp(r),()=>preview(r.date.day),'drDay');
   pick.title=r.date?'Preview this first eligible day · '+source(r):source(r);
   pick.disabled=!r.date;
   if(r.date){
    pick.append(el('small',r.date.copy?'Via copy':r.date.source));
    if(r.date.estimate)box.classList.add('estimated');
    if(cut.value===r.date.day)box.classList.add('boundary');
    else if(r.date.day<cut.value)box.classList.add('earlier');
   }
   box.append(open,pick);return box;
  }
  function reset(){strips.clear();spacer.replaceChildren()}
  function draw(){
   if(!panel.open||!ready)return;
   const at=Math.floor(grid.scrollTop/height),last=Math.ceil((grid.scrollTop+grid.clientHeight)/height);
   const first=Math.max(0,at-2),end=Math.min(Math.ceil(shown.length/cols),last+2);
   for(const [i,node] of strips)if(i<first||i>=end){node.remove();strips.delete(i)}
   for(let n=first;n<end;n++){
    if(strips.has(n))continue;
    const strip=el('div',undefined,'drStrip');
    strip.style.cssText='top:'+(n*height+6)+'px;height:'+(height-10)+'px;grid-template-columns:repeat('+cols+',minmax(0,1fr))';
    for(let i=n*cols;i<Math.min(shown.length,(n+1)*cols);i++)strip.append(card(shown[i],i));
    strips.set(n,strip);spacer.append(strip);
   }
   const row=shown[at*cols];
   range.textContent=row?stamp(row)+' · '+(at*cols+1).toLocaleString()+' / '+shown.length.toLocaleString():'';
  }
  function layout(preserve){
   const index=preserve?Math.floor(grid.scrollTop/height)*cols:0;
   cols=Math.max(1,Math.floor((grid.clientWidth-18)/(Number(size.value)+10)));
   height=Math.max(150,Math.floor((grid.clientWidth-18-cols*10)/cols*1.2))+46;
   spacer.style.height=Math.ceil(shown.length/cols)*height+'px';
   reset();grid.scrollTop=Math.floor(index/cols)*height;draw();
  }
  function filter(){
   shown=rows.filter(r=>(disposition.value==='all'||(disposition.value==='available'?!r.missing:disposition.value==='missing'?r.missing:(disposition.value==='discard')===r.discarded))&&
    (evidence.value==='all'||evidence.value===(!r.date?'unknown':r.date.estimate?'estimate':'record')));
   const direction=Number(order.value);
   shown.sort((a,b)=>!a.date||!b.date?Number(!!b.date)-Number(!!a.date):
    direction*a.date.day.localeCompare(b.date.day)||Number(a.date.estimate)-Number(b.date.estimate)||a.name.localeCompare(b.name));
   const months=new Map();
   jump.replaceChildren(new Option('Jump to month',''));
   shown.forEach((r,i)=>{const key=r.date?.day.slice(0,7)||'Undated';if(!months.has(key))months.set(key,i)});
   for(const [month,i] of months)jump.add(new Option(month,String(i)));
   empty.hidden=!!shown.length;
   empty.textContent=rows.length?'No photos match these filters.':'No inventoried photos. Check the collection folders or Downloads.';
   const missing=shown.filter(r=>r.missing).length;
   count.textContent=shown.length.toLocaleString()+' of '+rows.length.toLocaleString()+' photos · '+shown.filter(r=>r.discarded).length.toLocaleString()+' discarded · '+shown.filter(r=>!r.date).length.toLocaleString()+' undated'+(missing?' · '+missing.toLocaleString()+' unavailable':'');
   layout(false);
  }
  jump.onchange=()=>{if(jump.value!==''){grid.scrollTop=Math.floor(Number(jump.value)/cols)*height;jump.value='';draw()}};
  order.onchange=disposition.onchange=evidence.onchange=filter;
  cut.onchange=()=>preview(cut.value);q('[data-clear]').onclick=()=>preview('');
  size.oninput=()=>layout(true);
  grid.onscroll=()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(draw)};
  try{
   const result=await readWorkbenchJSON('/api/organizer/reference-dates',context);
   if(!panel.open)return;
   if(result.job!==data.job||result.scope!==data.scope)throw Error('Collection changed. Reopen Reference dates.');
   rows=result.rows;ready=true;q('.drControls').hidden=false;
   filter();preview('');observer.observe(grid);
  }catch(e){count.textContent='';note.textContent=e.message}
  finally{clearInterval(timer);q('progress').hidden=true}
 }
})();
