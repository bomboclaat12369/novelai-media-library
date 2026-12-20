// The filmstrip stages only new draft Sets. It never changes the normal selection basket.
const filmstripStyles=el('style');
filmstripStyles.textContent=`
 #matchWorkspace .filmstrip-mode .likely-footer{padding-right:max(12px,5.5rem)}
 .filmstrip-mode input[type=checkbox],.filmstrip-side input{width:auto;margin:0;accent-color:var(--accent)}
 .filmstrip-mode .likely-status{margin:0;flex:1 1 170px;min-width:0;overflow-wrap:anywhere}
 .filmstrip-mode .likely-status progress{width:76px;margin-right:8px;accent-color:var(--accent)}
 .filmstrip-label{font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
 .filmstrip-toolbar,.filmstrip-row,.filmstrip-page,.filmstrip-side .row{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
 .filmstrip-toolbar{padding:0 0 7px;border-bottom:1px solid var(--line)}
 .filmstrip-toolbar .filmstrip-label{flex:1 1 160px}
 .filmstrip-toolbar input[type=range]{width:92px;padding:0;accent-color:var(--accent)}
 .filmstrip-toolbar label{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted)}
 .filmstrip-page{gap:5px;color:var(--muted);font-size:12px}
 .filmstrip-page input{width:5.2em;padding:6px}
 .filmstrip-scroll{overflow:auto;overscroll-behavior:contain;min-height:0;flex:1;padding:0 6px 12px 0;scrollbar-gutter:stable}
 .filmstrip-run{margin:10px 0 0;border:1px solid var(--line);border-radius:9px;background:var(--panel);min-width:0;scroll-margin-top:5px}
 .filmstrip-run.staged{border-color:var(--accent);box-shadow:inset 3px 0 0 var(--accent)}
 .filmstrip-run:has(.filmstrip-row input[type=checkbox]:focus-visible){outline:2px solid #ffe8b1;outline-offset:-2px}
 .filmstrip-row{padding:7px 9px;min-width:0}
 .filmstrip-row label{cursor:pointer;display:flex;gap:8px;align-items:center;font-weight:650;min-height:30px}
 .filmstrip-row label input{width:17px!important;height:17px}
 .filmstrip-row input[type=text]{min-width:120px;max-width:100%;flex:1 1 140px;padding:6px 8px;font-size:13px}
 .filmstrip-row .filmstrip-count,.filmstrip-gap{font-size:12px;color:var(--muted)}
 .filmstrip-gap{padding:12px 0 1px}
 .filmstrip-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,var(--strip-width,114px)),1fr));gap:6px;padding:0 9px 9px}
 .filmstrip-photo{min-width:0;max-width:calc(var(--strip-width,114px) * 1.6);border-radius:5px;overflow:hidden;background:#0c0f13;position:relative}
 .filmstrip-photo button{border:0;border-radius:0;min-width:0;padding:0}
 .filmstrip-photo .strip-zoom{display:block;width:100%;background:transparent;position:relative}
 .filmstrip-photo img{display:block;object-fit:contain;width:100%;height:calc(var(--strip-width,114px) * 1.27)}
 .filmstrip-photo .strip-zoom span{position:absolute;bottom:3px;left:3px;line-height:1.5;padding:0 4px;border-radius:3px;color:white;font:12px/1.5 system-ui;background:#080b10d9}
 .filmstrip-photo.omitted img{opacity:.28}
 .filmstrip-photo.omitted .strip-use{color:var(--accent)}
 .filmstrip-photo .actions{display:flex;gap:1px}
 .filmstrip-photo .actions button{flex:1;padding:6px 2px;font-size:12px;color:var(--muted);background:#252c35}
 .filmstrip-photo .actions button:hover,.filmstrip-photo .strip-zoom:hover{background:#394550;color:#fff}
 .filmstrip-photo .actions .check-cut{color:#ffd69b;background:#503923}
 .filmstrip-photo button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
 .filmstrip-side{display:flex;flex-direction:column;min-height:0;overflow:auto;gap:10px;padding:14px}
 .filmstrip-side h2,.filmstrip-side p{margin:0}
 .filmstrip-side h2{font-size:17px;flex:1}
 .filmstrip-side p{line-height:1.45;font-size:13px;color:var(--muted)}
 .filmstrip-side label{display:flex;align-items:center;gap:6px}
 .filmstrip-side .chosen{display:flex;align-items:center;gap:7px;width:100%;text-align:left;margin-top:5px}
 .filmstrip-side .chosen img{width:36px;height:44px;object-fit:contain;background:var(--bg)}
 .filmstrip-side .chosen strong{display:block;overflow-wrap:anywhere}
 .filmstrip-preview{background:#111419;border:1px solid var(--line);border-radius:10px;color:var(--text);max-width:96vw;width:1000px;height:auto;max-height:95dvh;padding:10px}
 .filmstrip-preview::backdrop{background:#05070bf0}
 .filmstrip-preview img{display:block;width:100%;height:calc(90dvh - 86px);object-fit:contain}
 .filmstrip-preview div{display:flex;gap:8px;align-items:center;justify-content:center;flex-wrap:wrap;padding-top:8px}
 .filmstrip-preview span{min-width:64px;text-align:center}
 .filmstrip-preview .strip-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .filmstrip-preview figure{margin:0;text-align:center}
 .filmstrip-preview .strip-pair img{height:clamp(140px,65dvh,720px);background:#0b0e12}
 .filmstrip-preview .strip-pair figcaption{padding:5px}
 .filmstrip-preview .strip-pair+div button{min-height:36px}
 .filmstrip-preview h3{margin:3px 0 5px;text-align:center;font-size:16px}
 @media(max-width:640px){
  #matchWorkspace .filmstrip-mode .likely-footer{padding:5px 7px 5px 9px}
  #matchWorkspace .filmstrip-mode .likely-header{display:flex}
  #matchWorkspace .filmstrip-mode .likely-header h2{flex:1 1 45%}
  .filmstrip-mode .likely-status{flex-basis:100%}
  .filmstrip-row{gap:5px}
  .filmstrip-toolbar .filmstrip-label{flex-basis:100%}
  .filmstrip-grid{padding:0 5px 6px;gap:4px}
 }
`;
document.head.append(filmstripStyles);

function previewFilmstrip(sequence,at,context,omitted,toggle){
 const dialog=el('dialog',undefined,'filmstrip-preview');
 dialog.setAttribute('aria-label','Review shoot photos');
 const photo=el('img'), tools=el('div'), position=el('span');
 const before=button('Previous',()=>show(at-1)),after=button('Next',()=>show(at+1));
 const remove=button('',()=>{toggle(sequence[at].id);update()});
 remove.hidden=!toggle;
 function update(){remove.textContent=omitted.has(sequence[at].id)?'Restore photo':'Leave out'}
 function show(n){
  if(n<0||n>=sequence.length)return;
  at=n;
  const item=sequence[n];
  photo.src=imageURL(item.id,2000,context);
  photo.alt='Photo '+item.number;
  position.textContent=item.label||'#'+item.number;
  before.disabled=!n;after.disabled=n===sequence.length-1;
  update();
 }
 tools.append(before,position,after,remove,button('Close',()=>dialog.close()));
 dialog.append(photo,tools);
 dialog.onkeydown=e=>{
  e.stopPropagation();
  if(['ArrowLeft','ArrowRight'].includes(e.key)){
   e.preventDefault();show(at+(e.key==='ArrowLeft'?-1:1));
  }
 };
 dialog.onclose=()=>dialog.remove();
 document.body.append(dialog);show(at);dialog.showModal();
}

function renderPostFilmstrip({body,footer,status,page,index,choices,job,scope,missing,analyze,leave,reload,lock,current,pairs}){
 const right=matchWorkspace.right,context={job,scope};
 const batch=page.batch,unit=batch?'Batch':'Post';
 const hasUndo=data.state.undo?.action==='filmstrip'&&data.state.undo.breadth===(batch?'batch':'filmstrip');
 const undo=button('Undo batch',()=>task(()=>undoBatch()));
 const repeat=button('Refresh',()=>task(()=>reload(page.post)));
 if(missing>0)footer.append(button('Analyze remaining ('+missing+')',()=>task(analyze)));
 if(hasUndo)footer.append(undo);
 if(page.no_pairs){
  status.textContent='No separate visual pairs available for that post.';
  body.append(el('p','Check Suggested shoots for larger groups or pick a different batch.'),button('Suggested shoots',()=>task(leave)));
  return;
 }
 if(page.unavailablePost){
  status.textContent='This post has no runs ready for review.';
  body.append(el('p','A run needs adjacent unassigned photos with saved analysis. Choose a different post in the list or try Suggested shoots.'),
    button('Suggested shoots',()=>task(leave)));
  return;
 }
 if(!page.total){
  status.textContent=batch?'No whole groups ready for batch review.':'No adjacent unassigned photos with saved analysis.';
  body.append(el('p',batch?'Check Suggested shoots for remaining or flagged groups.':'Check Suggested shoots for photos spread across posts. Assigned, held and mixed sources stay out of this list.'),
    button('Suggested shoots',()=>task(leave)));
  return;
 }
 if(page.order_check){
  const notice=el('div',undefined,'filmstrip-toolbar');
  notice.append(el('span','Photos from different shoots may be interleaved. Check each group before saving.'),
   button('Review visual pairs',()=>task(()=>pairs(page.post))));
  body.append(notice);
  if(!page.runs.length){
   status.textContent='No adjacent photos ready for review in this post.';
   return;
  }
 }
 const signature=JSON.stringify(page.runs);
 let state=choices.get(page.post);
 const resume=state?.resume;
 if(!state||state.signature!==signature){
  if(state&&!resume)toast('The available photos changed. Check the new filmstrip before saving.');
  state={signature,rows:page.runs.map(row=>({...row,name:'',checked:false})),omitted:new Set(),
    history:[],first:page.runs[0].start,hold:!!resume?.hold,size:resume?.size};
  // Keep unsaved edits only if every remaining photo is still at the same post position.
  if(resume&&!batch){
   const positions=rows=>rows.flatMap(row=>row.ids.map((id,i)=>[row.start+i,id]));
   if(JSON.stringify(positions(resume.rows))===JSON.stringify(positions(page.runs))){
    state.rows=resume.rows;
    state.omitted=resume.omitted;
   }
  }
  choices.set(page.post,state);
 }
 const sequence=page.runs.flatMap(run=>run.ids.map((id,i)=>({id,number:run.start+i,
  label:batch?'Shoot '+run.number+' · '+(i+1)+' of '+run.ids.length:''})));
 const numberOf=new Map(sequence.map(p=>[p.id,p.number]));
 const inOrder=new Map(sequence.map((p,i)=>[p.id,i]));
 const included=row=>row.ids.filter(id=>!state.omitted.has(id));
 const end=row=>row.start+row.ids.length-1;
 const rangeName=row=>batch?'Group '+row.number:'#'+row.start+(row.ids.length>1?'–'+end(row):'');
 const rowsAt=pos=>state.rows.find(row=>pos>=row.start&&pos<=end(row));
 const adjacent=(a,b)=>a&&b&&end(a)+1===b.start;
 const toolbar=el('div',undefined,'filmstrip-toolbar'),scroll=el('div',undefined,'filmstrip-scroll');
 const title=el('div',page.post_label+' · '+sequence.length.toLocaleString()+' available','filmstrip-label');
 title.title=batch?'Whole suggestions, in review order':page.post_label+' · '+page.post_size.toLocaleString()+' positions in original order';
 const size=el('label','Size '),slider=el('input');
 slider.type='range';slider.min=94;slider.max=220;slider.step=6;
 slider.value=state.size||118;slider.oninput=()=>{state.size=slider.value;scroll.style.setProperty('--strip-width',slider.value+'px')};
 slider.oninput();size.append(slider);
 const stepBack=button('Undo edit',()=>{
  const last=state.history.pop();if(!last)return;
  state.rows=last.rows;state.omitted=last.omitted;draw(last.pos);
 });
 const pager=el('div',undefined,'filmstrip-page');
 const compare=button('',()=>compareJoins());
 toolbar.append(title,compare,size,stepBack,pager);body.append(toolbar,scroll);
 const side=el('section',undefined,'filmstrip-side'),heading=el('div',undefined,'row'),staged=el('div');
 const tip=el('p','Tick a shoot to create a draft. Split before a photo or join adjacent rows. Leave out keeps the photo unassigned.');
 if(batch){
  tip.textContent='Check complete groups to save together. Open a group to edit its photos. Flagged groups stay in Suggested shoots.';
  if(page.runs[0].pair)tip.textContent='Each checked pair creates a separate draft. Use Edit group to add photos to an existing Set.';
  stepBack.hidden=true;
 }
 const hold=el('input'),holdLabel=el('label');
 hold.type='checkbox';hold.checked=state.hold;hold.onchange=()=>{state.hold=hold.checked};
 holdLabel.append(hold,document.createTextNode('Keep new Sets under review'));
 heading.append(el('h2','Selected shoots'),button('Back',()=>matchWorkspace.side(false),'small match-mobile-related'));
 side.append(heading,tip,el('small','On a checkbox, ↑ and ↓ move between shoots. Space selects or clears it.','muted'),holdLabel,staged);
 right.replaceChildren(side);
 const submit=button('',()=>task(()=>save()),'primary');
 const clear=button('Clear checks',()=>{
  for(const row of state.rows)row.checked=false;
  update();
 });
 footer.append(clear,submit);
 const mounted=new Map();
 function pendingJoins(){
  return state.rows.flatMap(row=>row.checks.filter(pos=>!state.omitted.has(row.ids[pos-row.start])&&
    !state.omitted.has(row.ids[pos-row.start-1])));
 }
 function update(){
  const joins=pendingJoins().length;
  compare.hidden=!joins;
  compare.textContent='Compare joins ('+joins+')';
  for(const [row,controls] of mounted){
   const count=included(row).length;
   if(count<2)row.checked=false;
   controls.check.disabled=count<2;
   controls.check.checked=!!row.checked;
   controls.block.classList.toggle('staged',!!row.checked);
   controls.count.textContent=batch?count+' photos':count+' of '+row.ids.length+(count<2?' · Need two':'');
  }
  const selected=state.rows.filter(row=>row.checked);
  const photos=selected.reduce((n,row)=>n+included(row).length,0);
  submit.disabled=clear.disabled=!selected.length;
  submit.textContent='Save '+selected.length+' draft Set'+(selected.length===1?'':'s');
  stepBack.disabled=!state.history.length;
  status.textContent=photos.toLocaleString()+' photos selected · '+unit+' '+(index+1)+' of '+page.total;
  status.classList.remove('likely-error');
  staged.replaceChildren(el('strong',selected.length+(selected.length===1?' draft':' drafts')+' · '+photos+' photos'));
  if(!selected.length)staged.append(el('p','Only checked groups in this '+unit.toLowerCase()+' are saved. Blank names will be numbered automatically.'));
  for(const row of selected){
   const go=button('',()=>{matchWorkspace.side(false);draw(row.start)},'small chosen');
   const thumb=el('img');thumb.alt='';thumb.loading='lazy';thumb.src=imageURL(included(row)[0],180,context);
   const word=el('span');
   word.append(el('strong',row.name.trim()||'New Set'),document.createTextNode(rangeName(row)+' · '+included(row).length+' photos'));
   go.append(thumb,word);staged.append(go);
  }
 }
 function snapshot(pos){
  state.history.push({pos,rows:state.rows.map(r=>({...r})),omitted:new Set(state.omitted)});
  if(state.history.length>12)state.history.shift();
 }
 function toggle(id){
  const pos=numberOf.get(id),row=rowsAt(pos);
  snapshot(pos);
  if(state.omitted.has(id))state.omitted.delete(id);else state.omitted.add(id);
  if(included(row).length<2)row.checked=false;
  const tile=scroll.querySelector('[data-strip-photo="'+pos+'"]');
  if(tile)paintOmission(tile,id);
  update();
 }
 function paintOmission(tile,id){
  const omitted=state.omitted.has(id),control=tile.querySelector('.strip-use');
  tile.classList.toggle('omitted',omitted);
  control.textContent=omitted?'Restore':'Leave out';
  control.setAttribute('aria-label',control.textContent+' photo '+numberOf.get(id));
 }
 function cut(row,n){
  const position=row.start+n;
  snapshot(position);
  state.rows.splice(state.rows.indexOf(row),1,
   {...row,ids:row.ids.slice(0,n),checks:row.checks.filter(x=>x<position),checked:false},
   {start:position,ids:row.ids.slice(n),checks:row.checks.filter(x=>x>position),name:'',checked:false});
  draw(position);
 }
 function join(a,b){
  snapshot(b.start);
  state.rows.splice(state.rows.indexOf(a),2,{start:a.start,ids:[...a.ids,...b.ids],name:a.name||b.name,
   checks:[...a.checks,b.start,...b.checks],checked:false});
  draw(b.start);
 }
 function compareJoins(first){
  const pending=pendingJoins();
  if(!pending.length)return;
  let at=Math.max(0,pending.indexOf(first)),position;
  const dialog=el('dialog',undefined,'filmstrip-preview');
  dialog.setAttribute('aria-label','Compare adjacent photos');
  const title=el('h3'),pair=el('div',undefined,'strip-pair'),tools=el('div');
  const left=button('Previous',()=>show(at-1)),right=button('Next',()=>show(at+1));
  const keep=button('Keep together',()=>resolve(false),'primary'),split=button('Split here',()=>resolve(true));
  tools.append(left,keep,split,right,button('Close',()=>dialog.close()));
  dialog.append(title,pair,tools);
  function show(n){
   if(n<0||n>=pending.length)return;
   at=n;position=pending[at];
   title.textContent='Same shoot? · '+(at+1)+' of '+pending.length;
   left.disabled=!at;right.disabled=at===pending.length-1;
   keep.disabled=split.disabled=true;
   let loaded=0;
   pair.replaceChildren();
   for(const p of [position-1,position]){
    const row=rowsAt(p),fig=el('figure'),im=el('img');
    im.alt='Photo '+p;
    im.onload=()=>{if(pair.contains(im)&&++loaded===2)keep.disabled=split.disabled=false};
    im.onerror=()=>{im.alt='Photo '+p+' unavailable'};
    im.src=imageURL(row.ids[p-row.start],1600,context);
    fig.append(im,el('figcaption','#'+p));pair.append(fig);
   }
  }
  function resolve(separate){
   const row=rowsAt(position);
   if(separate)cut(row,position-row.start);
   else{
    snapshot(position);
    row.checks=row.checks.filter(p=>p!==position);
    draw(position);
   }
   pending.splice(at,1);
   if(!pending.length)dialog.close();else show(Math.min(at,pending.length-1));
  }
  dialog.onkeydown=e=>{
   e.stopPropagation();
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
    e.preventDefault();show(at+(e.key==='ArrowLeft'?-1:1));
   }
  };
  dialog.onclose=()=>{dialog.remove();if(!compare.hidden)compare.focus();else stepBack.focus()};
  document.body.append(dialog);show(at);dialog.showModal();
 }
 function tileFor(row,id,n){
  const pos=row.start+n;
  const tile=el('div',undefined,'filmstrip-photo'),actions=el('div',undefined,'actions');
  tile.dataset.stripPhoto=pos;
  const zoom=button('',()=>previewFilmstrip(sequence,inOrder.get(id),context,state.omitted,batch?null:toggle),'strip-zoom');
  zoom.setAttribute('aria-label','Enlarge photo '+pos);
  const im=el('img');im.loading='lazy';im.decoding='async';im.alt='';im.src=imageURL(id,420,context);
  zoom.append(im,el('span','#'+pos));
  if(batch){tile.append(zoom);return tile}
  if(n){
   const split=button('Split',()=>cut(row,n),row.checks.includes(pos)?'check-cut':'');
   split.setAttribute('aria-label','Split before photo '+pos);
   split.title='Start a new shoot here';
   actions.append(split);
  }
  actions.append(button('',()=>toggle(id),'strip-use'));
  tile.append(zoom,actions);paintOmission(tile,id);return tile;
 }
 function rowFor(row){
  const block=el('section',undefined,'filmstrip-run'),tools=el('div',undefined,'filmstrip-row');
  block.dataset.start=row.start;
  const label=el('label'),check=el('input'),count=el('span','','filmstrip-count');
  check.type='checkbox';check.setAttribute('aria-label','Select shoot '+rangeName(row));
  check.onchange=()=>{row.checked=check.checked;update()};
  check.title='Space checks this shoot. Use the up and down arrows to move between shoots.';
  check.onkeydown=event=>{
   if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey||!['ArrowUp','ArrowDown'].includes(event.key))return;
   event.preventDefault();
   const step=event.key==='ArrowUp'?-1:1;
   let i=state.rows.indexOf(row)+step;
   while(state.rows[i]&&included(state.rows[i]).length<2)i+=step;
   const next=state.rows[i];
   if(!next)return;
   if(!mounted.has(next))draw(next.start);
   const focus=mounted.get(next);
   focus.check.focus({preventScroll:true});
   const bounds=focus.block.getBoundingClientRect(),area=scroll.getBoundingClientRect();
   if(bounds.bottom>area.bottom||bounds.top<area.top)scroll.scrollTop+=bounds.top-area.top-5;
  };
  label.append(check,document.createTextNode(rangeName(row)));
  tools.append(label,count);
  const name=el('input');name.type='text';name.value=row.name;name.maxLength=250;name.placeholder='Set name (optional)';
  name.setAttribute('aria-label','Set name for '+rangeName(row));
  name.oninput=()=>{row.name=name.value;if(row.checked)update()};
  tools.append(name);
  const previous=state.rows[state.rows.indexOf(row)-1];
  if(batch){
   if(row.pair)tools.append(el('small',row.label+' · #'+row.positions.join(' and #'),'muted'));
   const detail=button('Edit group',()=>task(()=>leave(row.key)));
   detail.title=row.label;
   tools.append(detail);
  }else if(adjacent(previous,row)){
   const merge=button('Join above',()=>join(previous,row));
   merge.title='Join '+rangeName(previous)+' and '+rangeName(row)+'. Keep the first name.';
   tools.append(merge);
  }
  const grid=el('div',undefined,'filmstrip-grid');
  for(const [n,id] of row.ids.entries())grid.append(tileFor(row,id,n));
  block.append(tools,grid);mounted.set(row,{block,check,count});return block;
 }
 function draw(pos){
  // Page between runs so a checkbox always corresponds to an entire visible group.
  const pages=[];let units=0;
  for(const row of state.rows){
   if(!pages.length||units+row.ids.length>96){pages.push([]);units=0}
   pages.at(-1).push(row);units+=row.ids.length;
  }
  const at=Math.max(0,pages.findIndex(rows=>end(rows.at(-1))>=(pos||state.first)));
  const part=pages[at];state.first=part[0].start;
  pager.replaceChildren();
  if(pages.length>1){
   const left=button('‹',()=>draw(pages[at-1][0].start)),right=button('›',()=>draw(pages[at+1][0].start));
   left.setAttribute('aria-label','Previous filmstrip page');right.setAttribute('aria-label','Next filmstrip page');
   left.disabled=!at;right.disabled=at===pages.length-1;
   const jump=el('input');jump.type='number';jump.min=1;jump.max=pages.length;jump.value=at+1;jump.setAttribute('aria-label','Filmstrip page');
   jump.onchange=()=>{const n=Math.min(pages.length,Math.max(1,Math.round(Number(jump.value)||1)));draw(pages[n-1][0].start)};
   pager.append(left,jump,el('span','of '+pages.length),right);
  }
  mounted.clear();scroll.replaceChildren();scroll.scrollTop=0;
  for(const [n,row] of part.entries()){
   if(n&&!adjacent(part[n-1],row))scroll.append(el('div','Gap in available photos','filmstrip-gap'));
   scroll.append(rowFor(row));
  }
  update();
  if(pos){
   const tile=scroll.querySelector('[data-strip-photo="'+pos+'"]');
   const anchor=tile||mounted.get(rowsAt(pos))?.block;
   if(anchor)scroll.scrollTop=Math.max(0,anchor.getBoundingClientRect().top-scroll.getBoundingClientRect().top-58);
  }
 }
 function progress(message){
  const meter=el('progress'),text=el('span'),start=performance.now();
  meter.setAttribute('aria-label',message);status.replaceChildren(meter,text);
  const tick=()=>{text.textContent=message+' · '+Math.floor((performance.now()-start)/1000)+'s'};
  tick();const timer=setInterval(tick,1000);
  lock(true);right.inert=footer.inert=true;
  return ()=>{clearInterval(timer);lock(false);right.inert=footer.inert=false};
 }
 function problem(message){
  status.classList.add('likely-error');status.textContent=message;
  if(!repeat.isConnected)footer.prepend(repeat);
 }
 async function undoBatch(){
  const stop=progress('Undoing draft Sets');
  try{
   const post=data.state.undo.post;
   await mutate('undo');
   await reload(post);
   toast('Undid the last filmstrip batch.');
  }catch(e){problem('Check the batch before retrying. '+e.message)}
  finally{stop()}
 }
 async function save(){
  if(!current())return;
  const drafts=state.rows.filter(row=>row.checked).map(row=>({ids:included(row),name:row.name}));
  if(!drafts.length)return;
  const stop=progress('Saving '+drafts.length+' draft Sets');
  let receipt;
  try{
   if(!state.pending){
    await saveDraft();
    state.pending={job,scope,revision:data.state.revision,session:page.session,post:page.post,drafts,
      request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join(''),
      hold_for_review:state.hold};
   }
   const result=await api('save_filmstrip',state.pending);
   receipt=result.save_receipt;
   if(!receipt)throw Object.assign(new Error('Missing save receipt.'),{uncertain:true});
   state.pending=null;
   const message='Saved '+receipt.sets.length+' draft Set'+(receipt.sets.length===1?'':'s')+' · '+receipt.saved+' photos';
   status.textContent=message;
   submit.disabled=true;
   const top=scroll.getBoundingClientRect().top;
   const visible=[...mounted].find(([,c])=>c.block.getBoundingClientRect().bottom>top);
   const rows=state.rows.filter(row=>!row.checked);
   const resume={rows,first:visible?.[0].start||state.first,size:state.size,hold:state.hold,
     omitted:new Set(rows.flatMap(row=>row.ids.filter(i=>state.omitted.has(i))))};
   await reload(page.post,resume);toast(message);
  }catch(e){
   if(receipt){
    problem('Saved '+receipt.sets.length+' draft Sets. Refresh to show them. '+e.message);
   }else if(e.uncertain&&state.pending){
    problem('Save unconfirmed. Retry the same batch or refresh to check. '+e.message);
   }else{
    state.pending=null;problem('Could not save these Sets. '+e.message);
   }
  }finally{
   stop();
   if(submit.isConnected&&(state.pending||receipt)){
    body.inert=side.inert=true;clear.disabled=undo.disabled=true;
    if(state.pending)submit.textContent='Retry same batch';
   }
  }
 }
 const first=resume&&!batch&&(state.rows.find(row=>end(row)>=resume.first)||state.rows.at(-1));
 draw(first?.start);
 if(state.pending){
  body.inert=side.inert=true;clear.disabled=undo.disabled=true;submit.textContent='Retry same batch';
  problem('Save unconfirmed. Retry the same batch or refresh to check.');
 }
}
