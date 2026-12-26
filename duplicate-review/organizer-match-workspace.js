// Auto-match lives beside Posts and Sets. The ordinary post and its saved basket
// keep their own state while a proposal is being reviewed.
const matchWorkspace = (() => {
 const workspace=$('workspace'), nav=workspace.querySelector('nav'), main=workspace.querySelector('main');
 const center=el('section'), menu=el('div'), queue=el('div'), tools=el('details');
 center.id='matchWorkspace';center.hidden=true;main.append(center);
 menu.id='matchNavigation';queue.id='matchQueue';tools.id='matchingTools';
 tools.append(el('summary','Matching tools'));
 menu.append(tools,queue);nav.querySelector('.tabs').after(menu);
 const right=el('section');right.id='matchRelated';right.setAttribute('aria-label','Find the rest');
 $('relatedSidebar').append(right);
 let priorMode, active=false, priorRelated=false, onLeave=null, cleanupTools=null, queueRows=[];
 const side=on=>workspace.classList.toggle('match-show-related',on);
 function closeDrawer(){workspace.classList.remove('shoot-nav-open');$('shootBrowsePosts')?.setAttribute('aria-expanded','false')}
 function browse(){
  if(matchMedia('(max-width:800px)').matches)workspace.classList.toggle('shoot-nav-open');
  queue.querySelector('[aria-current=true]')?.focus();
 }
 function enter(){
  if(active)return;
  active=true;priorMode=suggestionMode();priorRelated=workspace.classList.contains('show-related');workspace.classList.remove('show-related');
  workspace.classList.add('matching');center.hidden=false;queue.replaceChildren();queueRows=[];closeDrawer();side(false);
  $('autoSets').setAttribute('aria-pressed','true');
 }
 function leave(){
  if(!active)return;
  active=false;onLeave?.();onLeave=null;cleanupTools?.();cleanupTools=null;
  center.replaceChildren();center.hidden=true;right.replaceChildren();side(false);closeDrawer();
  workspace.classList.remove('matching');workspace.classList.toggle('show-related',priorRelated);
  $('autoSets').setAttribute('aria-pressed','false');
  if(priorMode!==suggestionMode())related().catch(e=>toast(e.message));
 }
 function setBusy(value){
  // The first-run panel contains only progress and Back/Stop. Review panes stay locked.
  center.inert=value&&!center.firstElementChild?.classList.contains('match-intake');
  center.setAttribute('aria-busy',String(center.inert));
  right.inert=queue.inert=value;
 }
 function mount(panel,cleanup){
  enter();onLeave?.();onLeave=cleanup;center.replaceChildren(panel);right.replaceChildren();side(false);
  setBusy(busy);
  queue.replaceChildren();
 }
 const sections=[
  ['matched','Matched Sets'],['shoots','Suggested shoots'],['pairs','Photo pairs'],
  ['batch','Batch review'],['started','Additions'],['filmstrip','Post filmstrip']
 ];
 const other=[['closest','Closest matches'],['broader','More from post order'],['partial','Finish partial Sets']];
 let counts={},stamp='',filter='';
 function navigation(current,change){
  const range=el('div',undefined,'match-range'),links=el('div',undefined,'review-links');
  const tier=el('select');tier.setAttribute('aria-label','Suggestion range');
  const secondary=el('optgroup');secondary.label='More reviews';tier.append(secondary);
  for(const [key,label] of other)secondary.append(new Option(label,key));
  const main=el('optgroup');main.label='Main reviews';tier.append(main);
  for(const [key,label] of sections)main.append(new Option(key==='started'?'Additions for my Sets':label,key));
  tier.value=current;
  function jump(value){
   if(busy||tier.disabled||value===range.dataset.list)return;
   closeDrawer();tools.open=false;
   task(()=>value==='matched'?openMatchReview():change(value));
  }
  tier.onchange=()=>jump(tier.value);
  for(const [key,label] of sections){
   const link=button(label,()=>jump(key),'review-link');
   link.dataset.key=key;link.setAttribute('aria-label',label);
   links.append(link);
  }
  const picker=el('label');
  picker.append(tier);range.append(links,picker);
  return {range,tier};
 }
 let draftTrip=null;
 function setQueue(rows,at,go,range,stats){
  const list=range.querySelector('select').value;
  const key=JSON.stringify([data.job,data.scope,data.state.revision,data.match_analyzed]);
  if(key!==stamp){counts={};stamp=key}
  const changed=queue.dataset.list!==list||!range.isConnected;
  if(changed)filter='';
  if(rows)queueRows=rows;
  // Return only within the very same queue. A decision can change every offset.
  const returning=!changed&&!rows&&draftTrip?.returning&&draftTrip.from===at?draftTrip:null;
  if(returning)filter=returning.filter;
  if(changed||rows||draftTrip?.to!==at||draftTrip?.from===at)draftTrip=null;
  const matched=list==='matched',batch=list==='batch'||list==='pairs';
  const size=queueRows.length,one=size===1;
  const unit=matched?(one?'matched Set':'matched Sets'):list==='filmstrip'?(one?'post':'posts'):batch?(one?'batch':'batches'):
   list==='started'?(one?'Set with suggestions':'Sets with suggestions'):(one?'group':'groups');
  const all=data.sets.filter(g=>g.auto_members?.length).length;
  if(stats)Object.assign(counts,stats);
  if(at>=0&&list!=='matched')counts[list]=batch?queueRows.reduce((n,g)=>n+g.groups,0):size;
  counts.matched=all;
  queue.dataset.list=range.dataset.list=list;
  const tier=range.querySelector('select');
  tier.querySelector('[value=matched]').disabled=!all;
  for(const node of range.querySelectorAll('.review-link')){
   const k=node.dataset.key;
   node.setAttribute('aria-pressed',String(k===list));
   node.disabled=k==='matched'&&!all;
   node.querySelector('small')?.remove();
   if(counts[k]!=null){
    node.append(el('small',String(counts[k])));
    node.title=counts[k]+' '+({matched:'matched Sets',batch:'groups ready for batch review',pairs:'pairs',started:'Sets with suggestions',filmstrip:'posts',shoots:'groups'}[k]);
   }else node.removeAttribute('title');
  }
  const title=el('div',size+' '+unit,'nav-label');
  const old=queue.querySelector('.review-rows');
  const scroll=changed?0:returning?.scroll??old?.scrollTop??0;
  const rail=el('div',undefined,'review-rows');
  const search=el('input');search.type='search';
  search.placeholder=matched?'Find matched Set':list==='shoots'?'Filter by post, group or #photo':'Filter this list';
  if(list==='shoots')search.title='Search by draft name, post or group. Try Draft, Post pair or 12345 #7.';
  search.setAttribute('aria-label',search.placeholder);
  search.value=filter;
  queue.replaceChildren(range);
  if(size>8)queue.append(search);
  else filter='';
  queue.append(title,rail);
  const shoots=list==='shoots',drafts=new Set(),saved=new Map();
  if(shoots)for(const d of reviewBookmark()?.shootDrafts||[])if(d?.key&&Array.isArray(d.picked))saved.set(d.key,d);
  function labelRow(i,draft){
   const item=rail.children[i],g=queueRows[i],words=item.lastElementChild;
   const name=g.name||'Group '+(i+1);
   const note=matched?g.reviewed+' / '+g.count+' reviewed'+(g.under_review?' · On hold':''):
    (g.post_pair?'Post pair':g.count+' photos')+(g.post?' · '+g.post:'');
   const edited=draft?.target?data.sets.find(s=>s.id===draft.target)?.name:draft?.name;
   const tag=draft?'Draft · '+draft.picked.length+' checked':'';
   words.replaceChildren(el('strong',draft?edited||'Group '+(i+1):name),el('small',tag||note));
   item.title=[tag,edited,name,note].filter(Boolean).join(' · ');
   item.classList.toggle('shoot-draft',!!draft);
   if(draft)drafts.add(i);else drafts.delete(i);
  }
  for(const [i,g] of queueRows.entries()){
   const item=button('',()=>{
    if(busy)return;
    closeDrawer();
    if(i!==at)task(()=>go(i));
   },'post match-queue-row');
   const im=el('img');im.alt='';im.loading='lazy';im.src=imageURL(g.cover,120);
   if(matched&&g.reviewed===g.count)item.classList.add('review-complete');
   item.append(im,el('span'));item.setAttribute('aria-current',String(i===at));item.classList.toggle('active',i===at);rail.append(item);
   labelRow(i,saved.get(g.key));
  }
  function applyFilter(){
   let shown=0;
   const query=filter.trim().toLowerCase();
   const photo=list==='shoots'&&query.match(/(?:^|\s)#(\d+)$/);
   const post=photo?query.slice(0,photo.index).trim():query;
   for(const [i,row] of [...rail.children].entries()){
    const locations=queueRows[i].locations||[];
    row.hidden=photo
     ?!locations.some(([label,n])=>n===Number(photo[1])&&label.toLowerCase().includes(post))
     :!row.title.toLowerCase().includes(query)&&!locations.some(([label])=>label.toLowerCase().includes(query));
    if(!row.hidden)shown++;
   }
   title.textContent=(shown===size?'':shown+' of ')+size+' '+unit;
  }
  search.oninput=()=>{filter=search.value;applyFilter()};
  applyFilter();
  if(rail.children[at]?.hidden){filter='';search.value='';applyFilter()}
  const activeRow=rail.children[at];
  function restorePosition(){
   rail.scrollTop=scroll;
   if(!activeRow)return;
   const box=activeRow.getBoundingClientRect(),bounds=rail.getBoundingClientRect();
   if(box.top<bounds.top||box.bottom>bounds.bottom)rail.scrollTop+=box.top-bounds.top-(bounds.height-box.height)/2;
  }
  if(!shoots||!activeRow){restorePosition();return}
  const bar=el('div',undefined,'shoot-draft-nav');
  const back=button('',()=>{
   draftTrip.returning=true;
   rail.children[draftTrip.from].click();
  });
  let next;
  const jump=button('',()=>{
   draftTrip={...(draftTrip||{from:at,filter,scroll:rail.scrollTop}),to:next};
   rail.children[next].click();
  });
  bar.append(back,jump);title.after(bar);
  function shortcuts(){
   const others=[...drafts].filter(i=>i!==at).sort((a,b)=>a-b);
   next=others.find(i=>i>at)??others[0];
   back.hidden=!draftTrip;
   if(draftTrip)back.textContent='Back to #'+(draftTrip.from+1);
   jump.hidden=next===undefined;
   if(!jump.hidden){
    jump.textContent=drafts.size===1?'Go to draft':'Next draft ('+drafts.size+')';
    jump.title='Group '+(next+1)+' · '+rail.children[next].title;
   }
   bar.hidden=back.hidden&&jump.hidden;
  }
  shortcuts();restorePosition();
  return key=>{
   if(queueRows[at]?.key!==key)return;
   const draft=shootDraft(key);
   if(!draft&&!drafts.has(at))return;
   labelRow(at,draft);shortcuts();
   if(filter)applyFilter();
  };
 }

 for(const id of ['postsTab','setsTab'])$(id).addEventListener('click',e=>{
  if(!active)return;
  if(busy){e.stopImmediatePropagation();return}
  leave();
 },true);
 return {center,menu,queue,tools,right,get active(){return active},enter,leave,mount,navigation,setQueue,side,browse,
  closeDrawer,setBusy,onToolsClose(fn){cleanupTools=fn}};
})();

// Posts and Auto-match share the ordering, controls and paging of related results.
function separateGroupButton(part,action){
 const b=button('Keep separate',()=>action(part),'small quiet');
 b.title='Hide this comparison in both directions while both groups stay unchanged. Keep both groups.';
 b.setAttribute('aria-description',b.title);
 return b;
}
function paintRelatedResults(area,r,actions){
 area.replaceChildren();
 const matches=el('div');
 if(r.sets.length){
  matches.append(el('div','Likely existing sets','section-title'));
  for(const g of r.sets){
   const row=el('div',undefined,'match'), use=button('Use',()=>actions.useSet(g.id),'small');
   use.dataset.useSet='1';use.disabled=actions.disableUse?.(g)||false;
   row.append(el('span',g.name+(g.in_purgatory?' · Set Purgatory':'')+' · '+g.count+' images'+(data.sets.find(s=>s.id===g.id)?.instagram?' · Instagram':'')),
    button('View',()=>actions.viewSet(g.id),'small quiet'),use);matches.append(row);
  }
 }
 if(r.posts.length){
  matches.append(el('div','Connected original posts','section-title'));
  for(const post of r.posts){
   const row=el('div',undefined,'match');
   row.append(el('span',post.label+' · '+post.count+' images'),button('Open',()=>actions.openPost(post)));matches.append(row);
  }
 }
 const additions=el('div');
 if(actions.inline){area.append(additions,matches)}else{additions.id='additionArea';area.append(matches,additions)}
 if(actions.preview)return actions.preview();
 const heading=el('div',undefined,'row');
 const label=actions.focused&&r.available_total&&!r.images.some(p=>p.check_outfit)?'Best matches':'Suggested additions';
 heading.append(el('div',label+' · '+r.total+(actions.only?' · unassigned only':''),'section-title'));
 if(actions.expand&&r.available_total>r.strong){
  heading.append(button(actions.focused?'Show all ('+r.available_total+')':'Show best',actions.expand,'small'));
 }
 additions.append(heading);
 const siblings=new Map();
 for(const part of r.browse_groups||[]){
  if(actions.compare&&actions.canJoin?.(part))for(const id of part.ids)siblings.set(id,part);
 }
 function grid(photos,parent=additions){
  const node=el('div',undefined,'suggest-grid related-photo-grid');
  for(const photo of photos){
   const tile=actions.tile(photo,photos),part=siblings.get(photo.id);
   if(part){
    const b=button('Group '+part.number,()=>actions.compare([part]),'small match-group-link');
    b.title='View all '+part.ids.length+' photos in Group '+part.number;
    b.setAttribute('aria-label',b.title);tile.append(b);
   }
   node.append(tile);
  }
  parent.append(node);
 }
 const grouped=new Set(), groups=[];
 if(actions.checkFragment)for(const fragment of r.fragments||[]){
  const photos=r.images.filter(p=>fragment.ids.includes(p.id)&&!p.unavailable_reason&&!grouped.has(p.id));
  if(photos.length!==fragment.ids.length)continue;
  const row=el('div',undefined,'row');
  const join=fragment.join_key&&actions.canJoin?.(fragment);
  if(actions.canJoin?.(fragment))groups.push({...fragment,photos,strong:fragment.ids});
  row.append(el('strong','Group '+fragment.number+(join?' · Two-way match':'')),
   button('Check all '+photos.length,()=>actions.checkFragment(photos),'small'));
  if(actions.separate&&actions.canJoin?.(fragment))row.append(separateGroupButton(fragment,actions.separate));
  const block=join?el('section',undefined,'mutual-group'):additions;
  block.append(row);grid(photos,block);
  if(join){
   block.setAttribute('aria-label','Two-way match with Group '+fragment.number);
   const approve=button('Approve both ('+fragment.combined+')',()=>actions.join(fragment),'small primary');
   approve.title='Save the open group and Group '+fragment.number+' as one new Set';
   approve.setAttribute('aria-description',approve.title);
   block.append(approve);additions.append(block);
  }
  for(const photo of photos)grouped.add(photo.id);
 }
 if(actions.checkFragment&&actions.compare){
  const comparisons=(r.comparisons||[]).filter(part=>actions.canJoin?.(part));
  groups.push(...comparisons);
  if(groups.length>1){
   const review=button('Review '+groups.length+' related groups',()=>actions.compare(groups),'small compare-group');
   review.title='Check photos from several groups without leaving this shoot';
   heading.after(review);
  }
  for(const part of comparisons){
   const label='Compare group '+part.number+' · '+(part.linked?part.linked.length+' matches in '+part.ids.length+' photos':
    part.individual?'Check individually':part.strong.length+' of '+part.ids.length+' strong');
   const compare=button(label,()=>actions.compare([part]),'small compare-group');
   compare.title='Review this group separately before adding any photos';
   additions.append(compare);
  }
 }
 const remaining=r.images.filter(p=>!grouped.has(p.id)&&!p.check_outfit);
 const checks=r.images.filter(p=>p.check_outfit);
 if(grouped.size&&remaining.length)additions.append(el('div','Other matches','section-title'));
 if(remaining.length)grid(remaining);
 if(checks.length){
  additions.append(el('div','Check outfit · '+checks.length,'section-title'),
   el('small','Clothing may differ. Check these photos individually.','muted'));
  grid(checks);
 }
 const pageSize=r.page_size||30;
 if(r.total>pageSize){
  const row=el('div',undefined,'row');
  for(const [label,delta] of [['Previous',-pageSize],['Next',pageSize]]){
   const to=(r.offset||0)+delta, b=button(label,()=>actions.goPage(to));b.disabled=to<0||to>=r.total;row.append(b);
  }
  additions.append(row);
 }
 if(!r.total&&r.available_total)additions.append(el('p','No strong matches. Show all to check weaker suggestions.','muted'));
 else if(!r.total)additions.append(el('p',actions.only?'No unassigned suggestions. Turn off '+(hideAssigned?'Hide photos already in Sets':'Unassigned only')+' to include Set members.':'No further suggestions with current source connections and saved visual analysis.','muted'));
}

const matchLayout=el('style');
matchLayout.textContent=`
 #matchNavigation,#matchRelated,#matchWorkspace[hidden]{display:none}
 #workspace.matching>nav>:not(.tabs):not(#matchNavigation):not(.shoot-mobile-close):not(.progressbox.analyzing),
 #workspace.matching>main>:not(#matchWorkspace),
 #workspace.matching>#relatedSidebar>:not(#sidebarResize):not(#matchRelated){display:none!important}
 #workspace.matching #matchNavigation{display:block}
 #workspace.matching #autoSets{background:#303640;color:var(--accent)}
 #workspace.matching .tabs #postsTab,#workspace.matching .tabs #setsTab{background:transparent;color:var(--text)}
 #workspace .tabs button{padding-inline:6px}
 .hide-assigned{display:inline-flex;align-items:center;gap:5px;font-size:12px;cursor:pointer}
 .hide-assigned[hidden]{display:none}
 .hide-assigned input{margin:0;accent-color:var(--accent)}
 #workspace.matching{height:calc(100dvh - var(--shoot-organizer-header,76px))}
 #matchWorkspace,#matchWorkspace>#likelyGroups{display:flex;flex-direction:column;min-height:0;min-width:0;flex:1}
#matchWorkspace[aria-busy=true]{cursor:progress}
 #matchWorkspace>#likelyGroups{padding:0;margin:0;width:100%;height:auto;max-height:100%;border:0;border-radius:0}
 #matchWorkspace>:is(#matchedDialog,#splitReview){width:100%!important;max-height:100%!important;overflow:auto;min-height:0}
 #matchWorkspace #matchedDialog .match-body{max-height:none}
 #matchWorkspace>#likelyGroups .match-body{display:flex;flex:1;flex-direction:column;min-height:0;overflow:hidden;padding:8px 12px}
 #matchWorkspace .likely-comparison{display:flex!important;flex-direction:column;min-height:0;flex:1;overflow:hidden}
 #matchWorkspace .likely-comparison>section,#matchWorkspace .likely-post-browser[open]{min-height:0;overflow:auto;overscroll-behavior:contain}
 #matchWorkspace .likely-comparison[data-pane]:not([data-pane=group])>.likely-suggestions,
 #matchWorkspace .likely-comparison:not([data-pane=posts])>.likely-post-browser,
 #matchWorkspace .likely-comparison:not([data-pane=checked])>.likely-checked{display:none}
 #matchWorkspace .likely-post-browser{border:none;padding:0;margin:0}
 #matchWorkspace .likely-post-browser>summary{display:none}
 #matchWorkspace .likely-post-controls{position:sticky;top:0;z-index:1;padding:6px 0;background:var(--bg)}
 #matchWorkspace .likely-header{display:flex;align-items:center;gap:6px;padding:10px 12px}
 #matchWorkspace .likely-header h2{font-size:1.12rem}
 #matchWorkspace .likely-photos:not(.fixed-columns),#matchWorkspace .likely-suggestions .likely-photos{
  display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,calc(var(--photo-size)*.71)),1fr));align-items:start}
 #matchWorkspace .likely-photos .match-photo,#matchRelated .match-photo{background:var(--panel);border-radius:9px;overflow:hidden}
 #matchWorkspace .likely-photos .match-photo img{width:100%;height:var(--photo-size);max-height:46dvh;object-fit:contain}
 #matchWorkspace .likely-review-nav{position:static}
 #matchWorkspace .likely-footer{padding:8px 12px;gap:6px;background:var(--panel)}
 #matchWorkspace .likely-footer .primary{margin-left:auto}
 .match-card-tools{display:flex;align-items:center;gap:4px;min-width:0}
 .match-card-tools label{flex:1;min-width:0}
 .match-reference{font-size:14px;padding:3px 6px}
 .match-reference[aria-pressed=true]{border-color:var(--accent);color:var(--accent)}
 #matchingTools{margin:10px 0}#matchingTools summary,.match-post-tools summary{cursor:pointer}
 #matchingTools section>label{display:flex;align-items:center;gap:6px;margin-top:8px}
 #matchingTools input{width:auto;margin:0}
 .match-range label{display:block;margin:8px 0;font-size:12px;color:var(--muted)}
 .match-range select{display:block;margin-top:4px}
 #matchQueue .match-queue-row{display:flex;gap:8px;align-items:center;padding:6px}
 #matchQueue .shoot-draft-nav:not([hidden]){display:flex;flex-wrap:wrap;gap:4px;margin:3px 0}
 #matchQueue .shoot-draft-nav button{flex:auto}
 #workspace #matchQueue .shoot-draft small{color:var(--accent);font-weight:600}
 .match-queue-row img{width:38px;height:46px;object-fit:cover;border-radius:4px}
 .match-queue-row span,.match-queue-row small{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .match-post-tools{position:relative}.match-post-tools summary{padding:5px 7px}
 .match-post-tools[open]>div{position:absolute;right:0;top:100%;z-index:3;padding:8px;display:grid;gap:5px;width:max-content;max-width:75vw;background:var(--panel);border:1px solid var(--line);border-radius:6px}
 #workspace.matching #matchRelated{display:flex;flex-direction:column;min-height:0;flex:1}
 #matchRelated .right-head{padding:12px}
 #matchRelated .right-head h2{margin:0 0 8px}
 #matchRelated .right-head label{display:flex;align-items:center;gap:5px;font-size:12px}
 #matchRelated .match-related-list{min-height:0;overflow:auto;padding:0 12px 16px}
 #matchRelated .match-photo{min-width:0;margin:0;padding:3px}
 #matchRelated .match-photo:has(.match-group-link){position:relative}
 #matchRelated .match-group-link{position:absolute;top:6px;left:6px;background:var(--panel);padding:3px 6px}
 #matchRelated .mutual-group{margin:8px 0 12px;padding:8px;border:1px solid var(--accent);border-radius:9px}
 #matchRelated .mutual-group>.row{flex-wrap:wrap;justify-content:space-between}
 #matchRelated .mutual-group>button{width:100%;margin-top:6px}
 #matchRelated .compare-group{display:block;width:100%;white-space:normal;margin:6px 0;text-align:left}
 #matchRelated .comparison-tools{position:sticky;top:0;z-index:2;background:var(--panel);padding:8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
 #matchRelated .match-photo img{width:100%;height:140px}
 #matchRelated .match-photo label{display:flex;align-items:center;overflow:hidden}
 .related-photo-grid .card .caption{display:none}
 #matchRelated .related-photo-grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,140px),1fr))}
 #matchRelated .related-photo-grid .match-photo img{height:auto;aspect-ratio:3/4;max-height:290px;object-fit:contain}
 #matchRelated .related-photo-grid .match-card-tools{display:flex;align-items:stretch;gap:3px;padding-top:3px}
 #matchRelated .related-photo-grid .match-card-tools label{flex:1;min-width:20px;min-height:28px;padding:0 5px;justify-content:flex-start;border:1px solid var(--line);border-radius:5px;cursor:pointer}
 #matchRelated .related-photo-grid label:has(input:enabled):hover{background:var(--panel)}
 #matchRelated .related-photo-grid label:has(input:disabled){cursor:default}
 #matchRelated .related-photo-grid .match-card-tools button{display:grid;place-items:center;flex:0 0 28px;padding:0;margin:0}
 #matchRelated .related-photo-grid input[type=checkbox]{width:16px;height:16px;margin:0;accent-color:var(--accent)}
 #matchRelated .match-photo:has(input:checked){border-color:var(--accent)}
 #matchRelated .likely-source{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .match-mobile-nav,.match-mobile-related{display:none}
 @media(max-width:1200px){
  .match-mobile-related{display:inline-block}
  #workspace.match-show-related{grid-template-columns:minmax(0,1fr)}
  #workspace.match-show-related>nav,#workspace.match-show-related>main{display:none}
  #workspace.match-show-related>#relatedSidebar{display:flex}
 }
 @media(max-width:800px){
  .match-mobile-nav{display:inline-block}
  #workspace.matching{height:calc(100dvh - var(--shoot-organizer-header,100px));min-height:0}
  #workspace.matching>main{overflow:hidden}
  #matchWorkspace .likely-header{padding:6px;flex-wrap:wrap}
  #matchWorkspace .likely-header h2{font-size:1rem}
  #matchWorkspace>#likelyGroups .match-body{padding:4px 6px}
  #matchWorkspace .likely-review-nav{display:flex;flex-wrap:wrap}
  #matchWorkspace .likely-review-nav button{flex:auto;min-height:32px}
  #workspace .hide-assigned{min-height:28px}
  #matchWorkspace .likely-photos:not(.fixed-columns){grid-template-columns:repeat(auto-fill,minmax(min(100%,135px),1fr))}
  #matchWorkspace .likely-photos .match-photo img{height:min(var(--photo-size),34dvh)}
  #matchWorkspace .likely-footer{padding:5px 7px}
 }
`;
document.head.append(matchLayout);

function groupRelatedPanel(context){
 const host=matchWorkspace.right, head=el('div',undefined,'right-head'), list=el('div',undefined,'match-related-list');
 const back=button('Back to group',()=>matchWorkspace.side(false),'small match-mobile-related');
 const title=el('h2','Find the rest'), filter=el('label'), only=el('input');
 only.type='checkbox';only.checked=unassignedOnly||hideAssigned;filter.append(only,document.createTextNode('Unassigned only'));
 const ref=el('div',undefined,'row'), status=el('small');status.setAttribute('role','status');
 head.append(back,title,filter,ref,status);host.replaceChildren(head,list);
 let seq=0,timer,previous='',offset=0,alive=true,restoreTop=0,comparison=null;
 function current(n){return alive&&n===seq&&context.current()}
 function reference(id){
  context.state.reference=context.state.reference===id?'':id;offset=0;schedule();
 }
 function schedule(force=false){
  if(!alive)return;
  only.checked=unassignedOnly||hideAssigned;only.disabled=hideAssigned;
  const params={ids:[...context.state.selected],target:context.state.target,focused:!context.state.showAll,
   suggestion_reference:context.state.reference||'',suggestion_mode:suggestionMode(),unassigned_only:only.checked};
  // Checking a photo should not replace the comparison before the next pick.
  if(comparison&&!force&&comparison.keep(params)){
   for(const [b,part] of comparison.buttons)b.disabled=!context.canJoin(part);
   return;
  }
  comparison=null;
  const signature=JSON.stringify(params);
  if(signature===previous&&!force)return;
  if(signature!==previous)offset=0;
  previous=signature;clearTimeout(timer);
  const n=++seq, photo=context.state.known.get(params.suggestion_reference)||images.get(params.suggestion_reference);
  ref.replaceChildren();
  if(photo){ref.append(el('small','Using '+(photo.display_name||photo.name)),button('Clear reference',()=>reference(photo.id),'small quiet'))}
  for(const b of document.querySelectorAll('.match-reference'))b.setAttribute('aria-pressed',String(b.dataset.photo===params.suggestion_reference));
  if(!params.ids.length&&!params.suggestion_reference&&!params.target){
   context.updatePosts([]);
   status.textContent='';list.replaceChildren(el('p','Check a photo or use its ◎ button to find similar images.','muted'));return;
  }
  status.textContent='Finding related photos…';
  timer=setTimeout(async()=>{
   try{
    const r=await api('likely-groups',{...context.request,...params,offset,related:true});
    if(!current(n))return;
    context.updatePosts(r.shoot_posts||[]);
    offset=r.offset||0;status.textContent='';
    paintRelatedResults(list,r,{inline:true,only:only.checked,focused:params.focused,checkFragment:context.checkFragment,
     compare:parts=>{if(current(n)&&parts.every(context.canJoin))compareGroups(parts,params)},
     canJoin:context.canJoin,join:fragment=>{if(current(n))context.join(fragment)},
     separate:context.separate&&((part)=>{if(current(n))context.separate(part)}),
     expand:()=>{context.state.showAll=params.focused;list.scrollTop=0;schedule()},
     disableUse:g=>g.in_purgatory||g.id===context.state.target,
     tile:(item,items)=>context.tile(item,items),goPage:at=>{offset=at;schedule(true);list.scrollTop=0},
     useSet:id=>task(()=>context.useSet(id)),openPost:p=>context.openPost(p.id,p.anchor_id,p.label),
     viewSet:id=>showSet(id,0)});
    if(restoreTop){list.scrollTop=restoreTop;restoreTop=0}
    context.onResults?.(r);
   }catch(error){if(current(n)){status.textContent=error.message;list.replaceChildren(button('Retry suggestions',()=>schedule(true)))}}
   finally{if(current(n))list.inert=false}
  },160);
 }
 function compareGroups(parts,params){
  const allowed=new Set([...params.ids,...parts.flatMap(part=>part.ids)]);
  comparison={top:list.scrollTop,buttons:new Map(),keep:next=>next.target===params.target&&next.focused===params.focused&&
   next.suggestion_mode===params.suggestion_mode&&next.unassigned_only===params.unassigned_only&&
   !next.suggestion_reference&&next.ids.every(i=>allowed.has(i))&&
   params.ids.every(i=>context.state.selected.has(i))};
  const tools=el('div',undefined,'comparison-tools');
  const back=button('Back to matches',()=>{restoreTop=comparison?.top||0;schedule(true)},'small quiet');
  tools.append(back);
  list.replaceChildren(tools,el('p','Your checks stay selected when you go back.','muted'));
  for(const part of parts){
   const strong=new Set(part.individual?[]:part.strong);
   const matches=part.photos.filter(p=>strong.has(p.id)), rest=part.photos.filter(p=>!strong.has(p.id));
   const row=el('div',undefined,'row');
   row.append(el('h3','Group '+part.number));
   if(context.separate){
    const b=separateGroupButton(part,context.separate);
    row.append(b);comparison.buttons.set(b,part);
   }
   if(matches.length){
    const check=button('Check '+matches.length+' strong',()=>context.checkFragment(matches),'small');
    if(parts.length>1)check.setAttribute('aria-label',check.textContent+' in group '+part.number);
    (parts.length===1?tools:row).append(check);
   }
   list.append(row);
   if(part.linked)list.append(el('p','These groups share several visual matches. Check only the photos that belong together.','muted'));
   else if(part.reverse_total)list.append(el('p',part.reverse_count+' of '+part.reverse_total+' photos in the open group also match.','muted'));
   for(const [label,photos] of [['Strong matches',matches],['Check individually',rest]]){
    if(!photos.length)continue;
    const grid=el('div',undefined,'suggest-grid related-photo-grid');
    for(const photo of photos)grid.append(context.tile(photo,part.individual?[photo]:photos));
    list.append(el('div',label+' · '+photos.length,'section-title'),grid);
   }
  }
  list.scrollTop=0;back.focus({preventScroll:true});
 }
 async function showSet(id,at){
  clearTimeout(timer);const n=++seq;
  try{
   const d=await api('page?'+new URLSearchParams({job:context.request.job,kind:'set',id,offset:at,order:'similar',peek:1}));
   if(!current(n))return;
   status.textContent='';list.inert=false;
   const nav=el('div',undefined,'row');nav.append(button('← Suggestions',()=>schedule(true),'small quiet'));
   const g=data.sets.find(s=>s.id===id);
   if(g&&!g.in_purgatory)nav.append(button('Use this Set',()=>task(()=>context.useSet(id))));
   list.replaceChildren(nav,el('h3',d.label));const grid=el('div',undefined,'suggest-grid');list.append(grid);
   for(const item of d.images)grid.append(context.preview(item,d.images));
   for(const [label,to] of [['Previous',at-60],['Next',at+60]])if(to>=0&&to<d.total)list.append(button(label,()=>showSet(id,to)));
  }catch(error){if(current(n)){status.textContent=error.message;list.inert=false;list.replaceChildren(button('Back to suggestions',()=>schedule(true)))}}
 }
 only.onchange=()=>{unassignedOnly=only.checked;$('unassignedOnly').checked=only.checked;scheduleSession();schedule()};
 return {reference,schedule,position:()=>({offset,top:comparison?.top??list.scrollTop}),
  restoreScroll(position){restoreTop=position.top;offset=position.offset;if(offset)schedule(true)},
  dispose(){alive=false;++seq;clearTimeout(timer)}};
}
