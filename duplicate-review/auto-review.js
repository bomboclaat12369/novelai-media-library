// Same controls, cards, split dialog, keyboard shortcuts and comparison as a folder scan.
// All file operations are scoped to the current collection's intake journal.
let autoUndo=null;
const autoRequest=data=>api('/api/organizer/auto-pairs',{job:autoJob,...data});
function startAutoReview(){
  snapshot={status:{running:false},stats:{}};
  document.querySelector('body > div:first-child').classList.add('hidden');
  document.querySelector('aside').classList.add('hidden');
  document.querySelector('.layout').style.display='block';
  for(const id of ['status','reviewQueue'])$(id).closest('main > div').classList.add('hidden');
  document.querySelector('header .eyebrow').textContent='AUTO-DOWNLOAD';
  $('quit').textContent='Back to Downloads';
  $('quit').onclick=()=>autoExit();
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!document.querySelector('dialog[open]')&&!busy)autoExit()
  });
  $('sort').options[2].textContent='Newest post first';
  $('sort').onchange=()=>task(async()=>{sortAutoGroups();groupIndex=0;await showGroup()});
  $('undo').onclick=()=>autoResolve({choice:'undo'});
  $('applyReplace').onclick=()=>{
    const source=knownFiles.get(replaceContext.source),target=knownFiles.get(replaceContext.target);
    const edge=autoLink(source,target);
    $('replaceDialog').close();
    if(!edge)return toast('Choose a directly matching Library copy.',true);
    autoResolve({choice:'replace',pair:edge.id,sha:source.sha});
  };
  $('finishGroup').onclick=()=>autoGroupAction('finish');
  $('quarantineGroup').onclick=()=>autoGroupAction('quarantine');
  $('keepGroup').onclick=()=>autoGroupAction('both');
  $('moveSelected').onclick=()=>autoMove([...selected.values()].map(m=>({target:knownFiles.get(m.target),keeper:knownFiles.get(m.keeper)})));
  const different=button('Different photos',()=>autoGroupAction('different'));
  different.id='autoDifferent';$('keepGroup').before(different);
  $('applySplit').onclick=()=>{
    const hashes=new Set(members.filter(r=>splitContext.ids.has(r.id)).map(r=>r.sha));
    const pairs=groups[groupIndex].edges.filter(e=>hashes.has(e.a)!==hashes.has(e.b)).map(e=>e.id);
    $('splitDialog').close();autoResolve({choice:'different',pairs});
  };
  $('empty').querySelector('.eyebrow').textContent='AUTO-DOWNLOAD';
  const retry=button('Refresh',()=>task(()=>loadAutoGroups()));
  retry.id='autoRefresh';
  $('history').classList.remove('full');
  $('reset').classList.remove('full');
  $('reset').style.marginTop='';
  $('reset').onclick=()=>dialog('Show dismissed matches again?','Reopen eligible Keep and Different image decisions in this collection. Imported and quarantined files stay in place.',()=>autoResolve({choice:'reset'}));
  $('undo').before($('history'),$('reset'),retry);
  $('history').onclick=()=>task(async()=>{
    const rows=await autoRequest({view:'history'});
    dialog('Move history',rows.length?rows.map(r=>new Date(r.created*1000).toLocaleString()+' · '+r.label+' · '+r.state+
      (r.files.length?'\n'+r.files.join('\n'):'')).join('\n\n'):'No review decisions yet.')
  });
  $('autoPixels').onclick=()=>autoPlan('pixels');
  $('exactBulk').onclick=()=>autoPlan('bytes');
  $('previewVerified').onclick=()=>{reviewedUpgrades.clear();return autoPlan('visual',true)};
  $('autoVerified').onclick=()=>{reviewedUpgrades.clear();return autoPlan('visual')};
  $('viewVerified').onclick=()=>task(()=>openVerifiedPreview(verifiedPreview));
  for(const role of ['Keeper','Target'])$('verifiedOpen'+role).onclick=()=>task(()=>openReviewFile(verifiedPreview.moves[verifiedIndex][role.toLowerCase()]));
  $('applyVerified').onclick=()=>{
    const moves=verifiedPreview.moves.filter(m=>!verifiedExcluded.has(m.target.id));
    const afterMoves=verifiedPreview.afterMoves;
    $('verifiedDialog').close();
    dialog('Apply approved moves?',moves.length+' copies will move to Quarantine. Undo restores this batch.',()=>autoMove(moves,false,afterMoves));
  };
  parent.postMessage('auto-review-ready',window.origin);
  task(()=>loadAutoGroups())
}

function autoExit(){
  if(window.parent!==window)parent.postMessage(groups.length||!autoUndo?'auto-review-close':'auto-review-complete',window.origin);
  else location.assign('/organizer')
}

function autoReviewControls(){
  $('autoDifferent').classList.toggle('hidden',members.length!==2);
  for(const id of ['autoDifferent','autoRefresh','history','quit'])$(id).disabled=busy;
  $('undo').disabled=busy||!autoUndo;
  $('reviewHelp').textContent='Keep only this confirms the same photo and replaces the protected original if you choose an incoming copy. Undo restores it. Use Different image for a separate photo.';
  $('movedLabel').textContent='in Quarantine';
  $('files').textContent=knownFiles.size.toLocaleString();
  $('files').nextElementSibling.textContent='images in review';
  $('moved').textContent=(snapshot.stats.moved||0).toLocaleString();
  $('viewVerified').classList.toggle('hidden',!verifiedPreview);
  if(!groups.length&&!busy){
    $('empty').querySelector('h2').textContent='No pending groups';
    $('empty').querySelector('p').textContent='Cleared photos are in Groups. Choose an Auto-download batch under Posts.'+(autoUndo?' You can still undo the last action.':'');
  }
}

function autoCard(r,row,badge){
  badge.textContent=r.source==='Media Library'?'In library · protected':r.reference?'Protected reference':'Incoming copy';
  if(r.retained)badge.textContent='Kept by an earlier decision';
  if(!r.protected&&members.some(f=>f.protected&&!f.retained)){
    const original=members.find(f=>f.protected&&!f.retained);
    row.querySelector('button').title=original.library_info?'Replace the Library photo and preserve its Sets and ratings':'Replace the protected photo and keep its post history. Undo restores the original.';
  }
}

function sortAutoGroups(){
  const order=$('sort').value;
  groups.sort((a,b)=>order==='folder'?b.date.localeCompare(a.date):
    (order==='fewest'?a.count-b.count:b.count-a.count)||a.order-b.order)
}

function autoSummary(result){
  autoUndo=result.undo;
  snapshot.stats.moved=result.moved;
  verifiedPreview=null;
}

async function loadAutoGroups(focus=null){
  const result=await autoRequest({view:'groups'});
  autoSummary(result);
  groups=result.groups;
  groups.forEach((g,i)=>{
    g.order=i;
    g.date=g.files.map(r=>r.date||'').sort().at(-1)||'';
  });
  selected.clear();seenRevision++;upcomingPair=null;
  sortAutoGroups();
  const index=groups.findIndex(g=>g.edges.some(e=>e.id===focus));
  if(index>=0)groupIndex=index;
  await showAutoGroup()
}

async function showAutoGroup(prepared){
  closeCompare();knownFiles.clear();
  for(const g of groups)for(const r of g.files)knownFiles.set(r.id,r);
  snapshot.stats.total=knownFiles.size;
  groupIndex=Math.max(0,Math.min(groupIndex,groups.length-1));
  await showGroup(prepared);
  $('groupList').querySelector('.active')?.scrollIntoView({block:'nearest'})
}

function autoLink(a,b,g=groups[groupIndex]){
  return g?.edges.find(e=>(e.a===a.sha&&e.b===b.sha)||(e.a===b.sha&&e.b===a.sha))
}

// Preview and upgrade lists can point to a different group from the grid.
function autoDetailPair(left,right,pair,preview){
  const group=preview?groups.find(g=>autoLink(left,right,g)):groups[groupIndex];
  const link=autoLink(left,right,group);
  if(!link||left.sha===right.sha||(pair!=null&&link.id!==pair))return null;
  return {mode:'auto',job:autoJob,pair:link.id,left:left.sha,right:right.sha,expected:autoUndo}
}

function autoGroupAction(choice,extra={}){
  return autoResolve({choice,pairs:groups[groupIndex].edges.map(e=>e.id),...extra})
}

function autoMark(r){
  if(r.protected)return;
  return task(async()=>{
    autoSummary(await autoRequest({view:'result',expected:autoUndo,choice:'mark',pair:r.pair,sha:r.sha,keep:!r.keep}));
    r.keep=!r.keep;
    selected.delete(r.id);renderCards();
    if($('compareDialog').open)updateCompare();
  })
}

function autoMove(moves,withinTask=false,afterMoves=[]){
  const selection={},pairs=[];
  for(const {target,keeper} of moves){
    const edge=groups.find(g=>autoLink(target,keeper,g));
    if(!edge)return toast('Select a directly matching keeper.',true);
    pairs.push(autoLink(target,keeper,edge).id);
    selection[target.sha]=keeper.sha;
  }
  const apply=async()=>{
    await applyAutoAction({choice:'move',selection,pairs});
    // A replacement requires an isolated pair. Check the refreshed queue
    // after approved moves, since the user may have excluded some copies.
    const upgrades=[];
    for(const offer of afterMoves){
      const group=groups.find(g=>g.edges.some(e=>e.id===offer.pair));
      if(!group)continue;
      const source=group.files.find(r=>r.sha===offer.source.sha);
      const current=group.files.find(r=>r.sha===offer.current.sha);
      if(source&&current)upgrades.push({pair:offer.pair,source,current,blocked:group.files.length>2})
    }
    if(upgrades.length)await openVerifiedPreview({moves:[],upgrades,token:String(Date.now())})
  };
  return withinTask?apply():task(apply)
}

function autoPlan(plan,preview=false){
  return task(async()=>{
    $('autoInfo').textContent='Checking copies…';
    const result=await autoRequest({plan,scope:$('exactScope').value});
    const files=new Map([...knownFiles.values()].map(r=>[r.sha,r]));
    const moves=result.moves.map(m=>({target:files.get(m.target),keeper:files.get(m.keeper)}));
    if(moves.some(m=>!m.target||!m.keeper))throw Error('The queue changed. Refresh before continuing.');
    $('autoInfo').textContent=moves.length+' matching copies. Identical bytes are already reused. Other removals go to Quarantine.';
    if(plan==='visual'){
      const upgrades=[],afterMoves=[];
      const targets=new Set(moves.map(m=>m.target.sha));
      for(const u of result.upgrades||[]){
        const group=groups.find(g=>g.edges.some(e=>e.id===u.pair));
        const source=files.get(u.source),current=files.get(u.current);
        if(!source||!current||!group)throw Error('The queue changed. Refresh before continuing.');
        const others=group.files.filter(f=>f!==current&&f!==source);
        const offer={pair:u.pair,source,current,blocked:others.length>0};
        if(others.length&&others.every(f=>targets.has(f.sha)))afterMoves.push(offer);
        else upgrades.push(offer)
      }
      if(!moves.length&&!upgrades.length)return;
      if(preview||upgrades.length)return openVerifiedPreview({moves,upgrades,afterMoves,automatic:!preview,token:String(Date.now())});
      return autoMove(moves,true,afterMoves);
    }
    selected.clear();
    for(const {target,keeper} of moves)selected.set(target.id,{target:target.id,keeper:keeper.id,proof:plan});
    updateCards()
  })
}

function autoResolve(action){return task(()=>applyAutoAction(action))}

async function applyAutoAction(action){
  const group=groups[groupIndex];
  const total=groups.reduce((n,g)=>n+g.edges.length,0);
  const result=await autoRequest({view:'result',expected:autoUndo,...action});
  autoSummary(result);
  if(group?.count===2&&!['move','undo','reset'].includes(action.choice)&&result.count===total-1){
    for(const r of group.files)selected.delete(r.id);
    const warm=upcomingPair;
    groups.splice(groupIndex,1);
    await showAutoGroup(warm)
  }else await loadAutoGroups(result.focus)
}
