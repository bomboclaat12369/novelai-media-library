// Use the standard group list, cards and comparison viewer with the intake journal.
function startAutoReview(){
  snapshot={status:{running:false},stats:{},download_review:true};
  document.querySelector('body > div:first-child').classList.add('hidden');
  document.querySelector('aside').classList.add('hidden');
  document.querySelector('.layout').style.display='block';
  for(const id of ['autoToolbar','undo','fileActions','finishGroup','quarantineGroup','moveSelected','clearSelection','help'])$(id).classList.add('hidden');
  for(const id of ['files','status','reviewQueue','autoInfo'])$(id).closest('main > div').classList.add('hidden');
  document.querySelector('header .eyebrow').textContent='AUTO-DOWNLOAD';
  const back=$('quit');
  back.textContent='Back to Downloads';
  back.onclick=()=>autoExit(false);
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!document.querySelector('dialog[open]')&&!busy)autoExit(false)
  });
  $('undo').disabled=true;
  $('sort').options[2].textContent='Newest post first';
  $('sort').onchange=()=>task(async()=>{sortAutoGroups();groupIndex=0;await showGroup()});
  $('keepGroup').onclick=()=>autoResolve({choice:'both',pairs:groups[groupIndex].edges.map(e=>e.id)});
  const different=button('Different photos',()=>autoResolve({choice:'different',pairs:groups[groupIndex].edges.map(e=>e.id)}));
  different.id='autoDifferent';$('keepGroup').before(different);
  $('selectionCount').classList.remove('selected-info');
  $('selectionCount').textContent='Loading comparisons…';
  $('empty').querySelector('h2').textContent='Loading comparisons…';
  $('empty').querySelector('p').textContent='';
  $('empty').querySelector('.eyebrow').textContent='AUTO-DOWNLOAD';
  const retry=button('Refresh',()=>task(()=>loadAutoGroups()));
  retry.id='autoRefresh';$('selectionCount').after(retry);
  parent.postMessage('auto-review-ready',window.origin);
  task(()=>loadAutoGroups())
}

function autoExit(complete){
  if(window.parent!==window)parent.postMessage(complete?'auto-review-complete':'auto-review-close',window.origin);
  else location.assign('/organizer')
}

function autoReviewControls(){
  const count=groups[groupIndex]?.count||0;
  $('prev').disabled=busy||groupIndex<=0;
  $('next').disabled=busy||groupIndex+1>=groups.length;
  $('autoDifferent').classList.toggle('hidden',count!==2);
  $('keepGroup').textContent=count===2?'Keep both':'Keep all / dismiss group';
  $('reviewHelp').textContent='Choose the version you prefer. Other downloads in that comparison go to Skipped. Existing files and Media Library stay unchanged.';
  for(const id of ['sort','compare','autoDifferent','keepGroup','autoRefresh','quit'])$(id).disabled=busy;
  for(const el of document.querySelectorAll('#grid button,#groupList button'))el.disabled=busy;
  for(const side of ['Left','Right']){
    const b=$('keep'+side);
    b.disabled=busy||b.dataset.unmatched==='yes'
  }
}

function sortAutoGroups(){
  const order=$('sort').value;
  groups.sort((a,b)=>order==='folder'?b.date.localeCompare(a.date):
    (order==='fewest'?a.count-b.count:b.count-a.count)||a.order-b.order)
}

async function loadAutoGroups(){
  let result;
  try{result=await api('/api/organizer/auto-pairs',{job:autoJob,view:'groups'})}
  catch(e){$('selectionCount').textContent='Could not load comparisons. Refresh to retry.';throw e}
  groups=result.groups;
  groups.forEach((g,i)=>{
    g.order=i;
    g.date=g.files.map(r=>r.date||'').sort().at(-1);
  });
  seenRevision++;upcomingPair=null;
  sortAutoGroups();
  await showAutoGroup()
}

async function showAutoGroup(prepared){
  closeCompare();knownFiles.clear();
  if(!groups.length){autoExit(true);return}
  const comparisons=groups.reduce((n,g)=>n+g.edges.length,0);
  $('selectionCount').textContent=groups.length+' group'+(groups.length===1?'':'s')+' to review'+
    (comparisons>groups.length?' · '+comparisons+' comparisons':'');
  groupIndex=Math.min(groupIndex,groups.length-1);
  await showGroup(prepared);
  $('groupList').querySelector('.active')?.scrollIntoView({block:'nearest'})
}

function autoLink(a,b){
  return groups[groupIndex]?.edges.find(e=>(e.a===a.sha&&e.b===b.sha)||(e.a===b.sha&&e.b===a.sha))
}

function autoCompareChoice(side,a,b){
  const pick=$(side==='left'?'keepLeft':'keepRight');
  const matched=!!autoLink(a,b);
  pick.dataset.unmatched=matched?'no':'yes';
  pick.disabled=busy||!matched;
  pick.title=matched?'':'These two files only share a match with another copy.';
  if(!matched)pick.textContent='No direct match'
}

function autoChooseVersion(a,b){
  const edge=autoLink(a,b);
  if(edge)autoResolve({pair:edge.id,choice:edge.a===a.sha?'first':'second'})
}

function autoSeparate(record){
  const pairs=groups[groupIndex].edges.filter(e=>e.a===record.sha||e.b===record.sha).map(e=>e.id);
  autoResolve({choice:'different',pairs})
}

function autoResolve(action){
  return task(async()=>{
    const group=groups[groupIndex];
    const total=groups.reduce((n,g)=>n+g.edges.length,0);
    const result=await api('/api/organizer/auto-pairs',{job:autoJob,view:'count',...action});
    if(group.count===2&&result.count===total-1){
      const warm=upcomingPair;
      groups.splice(groupIndex,1);
      await showAutoGroup(warm)
    }else await loadAutoGroups()
  })
}
