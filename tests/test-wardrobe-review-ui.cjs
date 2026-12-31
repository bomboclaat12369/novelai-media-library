// Exercise the real Wardrobe frame with local swatches and a broken image.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(5000);
  await page.route('**/*',r=>r.abort());
  await page.setContent('<div id="nai-media-host"></div>');
  await page.evaluate(async()=>{
   const root=document.querySelector('#nai-media-host').attachShadow({mode:'open'});
   root.innerHTML='<div id="naiLibToolsPanel"><div class="glCommands"></div></div><input id="characterSelect" value="test">';
   root.naiGetLibrary=()=>({characters:[{id:'test',name:'Test'}],sets:[]});
   const swatch=await new Promise(resolve=>document.createElement('canvas').toBlob(resolve));
   const drafts=[0,1,2].map(i=>({code:'test'+i,title:'Set '+i,person:'Test',set_name:'Set '+i,
    kind:'Top',colors:[],details:[],notes:[],standard:'A top.',sources:[{mid:'primary'},{mid:'alternate'}]}));
   window.decisions=[];
   window.fetch=async(path,{body})=>{
    const entry=JSON.parse(body);
    switch(path){
     case '/api/wardrobe/open':return Response.json({items:[]});
     case '/api/wardrobe/drafts':return Response.json({items:drafts,token:'test',omitted:0});
     case '/api/wardrobe/preview':
      return new Response(entry.index===2||entry.view===entry.index?swatch:new Blob(['broken'],{type:'image/png'}));
     case '/api/wardrobe/decide':window.decisions.push([entry.index,entry.decision]);return Response.json({});
     default:throw Error('Unexpected request '+path);
    }
   };
  });
  await page.addScriptTag({path:'ui-src/library-wardrobe.js'});
  await page.locator('#naiWardrobe').click();
  const frame=page.frameLocator('iframe[title=Wardrobe]'),find=s=>frame.locator(s);
  const approve=find('#approve'),views=find('#draftViews button');
  const ready=()=>find('#skip:enabled').waitFor();
  await find('#reviewDrafts').click();
  await find('#draftFile').setInputFiles({name:'test.json',mimeType:'application/json',buffer:Buffer.from('{}')});
  await ready();
  assert.ok(await approve.isEnabled());
  await views.nth(1).click();await ready();
  assert.match(await find('#draftIssue').innerText(),/unavailable/);
  assert.ok(await approve.isDisabled(),'Cannot approve while the alternate is broken');
  await views.first().click();await ready();
  await approve.click();await ready();
  assert.equal(await find('#draftTitle').innerText(),'Set 1');
  assert.match(await find('#draftIssue').innerText(),/unavailable/);
  await views.nth(1).click();await ready();
  assert.ok(await find('#draftPhoto').isVisible());
  assert.ok(await approve.isDisabled(),'A previous primary and a current alternate cannot authorize this draft');
  assert.match(await find('#draftIssue').innerText(),/primary photo/);
  await find('#skip').click();await ready();
  await views.nth(1).click();await ready();
  assert.ok(await approve.isEnabled(),'After the primary loads, a working alternate permits approval');
  await approve.click();
  await find('#draftGrid').waitFor({state:'hidden'});
  assert.deepEqual(await page.evaluate(()=>window.decisions),[[0,'approve'],[1,'skip'],[2,'approve']]);
  console.log('Wardrobe requires a decoded primary for this draft and a working current preview.');
  await queueChecks(browser);
  await galleryChecks(browser);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

// Separate page and local responses only. No listener or installed Library needed.
async function queueChecks(browser){
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 page.setDefaultTimeout(4500);
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>route.request().isNavigationRequest()
  ? route.fulfill({contentType:'text/html',body:'<div id="nai-media-host"></div>'})
  : route.abort());
 await page.goto('http://127.0.0.1/library/');
 await page.evaluate(()=>{
  const root=document.querySelector('#nai-media-host').attachShadow({mode:'open'});
  root.innerHTML='<div id="naiLibToolsPanel"><div class="glCommands"></div></div><input id="characterSelect" value="test">';
  const media=['left','right','solo','done','busy','old'].map((id,i)=>({id,character_id:'test',media_type:'image',
   sha256:String(i).repeat(64),original_name:id+'.jpg'}));
  const lib={revision:'first',characters:[{id:'test',name:'Example'}],media,
   sets:[{id:'set',character_id:'test',name:'Evening',media_ids:['left','right']}]};
  root.naiGetLibrary=()=>lib;
  root.naiReloadLibrary=async()=>{};
  root.naiVersionMediaUrl=()=>document.createElement('canvas').toDataURL();
  root.naiOutfitRequest=async()=>({sets:[]});
  root.naiApplyLibraryPatch=async patch=>{lib.revision=patch.revision};
  const entry=(status,i,set_id=null)=>({id:'row'+i,version:2,status,character_id:'test',set_id,
   media_ids:[media[i].id],hashes:{[media[i].id]:media[i].sha256},history:[]});
  const original=entry('review',0,'set');
  original.history=[['original','blocked'],['A','review'],['B','blocked']].map(([variant,status])=>({
   variant,status,media_ids:['left'],at:'2026-01-01'}));
  const items=[original,entry('completed',3),entry('working',4),{...entry('queued',5),stale:true}];
  window.calls=[];
  window.fetch=async(path,{body})=>{
   if(path!=='/api/wardrobe/queue')throw Error('Unexpected fetch');
   const request=JSON.parse(body);window.calls.push(request);
   if(request.action==='queue'){
    await new Promise(resolve=>{window.rejectSave=resolve});
    return Response.json({error:'Selection changed. Refresh.'},{status:409});
   }
   return Response.json({items,revision:lib.revision,previous_revision:lib.revision});
  };
 });
 await page.addScriptTag({path:'ui-src/library-wardrobe.js'});
 await page.locator('#naiOutfitQueue').click();
 const q=s=>page.locator('#naiOutfitDialog').locator(s);
 await q('#variants').waitFor();
 assert.ok(await q('#notes').isHidden(),'Older Companions cannot save instructions');
 assert.ok(await q('#showBlocks').isHidden());
 assert.deepEqual(await q('#variants span').allTextContents(),
   ['Original · Blocked','Option A · Awaiting review','Option B · Blocked']);
 for(const status of ['working','completed','review']){
  await q('[data-status='+status+']').click();
  assert.equal(await q('.source').count(),1);
  assert.ok(await q('#next').isHidden() && await q('#cancel').isHidden());
 }
 await q('[data-status=queued]').click();
 assert.match(await q('#problem').textContent(),/changed/);
 assert.ok(await q('#next').isDisabled(),'A changed source needs an explicit new selection');
 await q('[data-status=available]').click();
 assert.equal(await q('#title').textContent(),'solo.jpg');
 await q('#next').click();
 assert.equal(await page.evaluate(()=>window.calls.length),1);
 await q('#next').click();
 await q('#progress').waitFor();
 await page.waitForFunction(()=>!!window.rejectSave);
 const calls=await page.evaluate(()=>{window.rejectSave();return window.calls});
 assert.deepEqual(calls[1],{character_id:'test',action:'queue',set_id:null,media_ids:['solo'],hashes:{solo:'2'.repeat(64)},expected:0});
 await q('#progress').waitFor({state:'hidden'});
 assert.match(await q('#notice').textContent(),/Selection changed/);
 assert.ok(await q('#next').isHidden());
 await q('#refresh').click();
 await q('#next').waitFor();
 assert.deepEqual(await page.evaluate(()=>window.calls.map(c=>c.action)),['list','queue','list']);
 await page.setViewportSize({width:480,height:800});
 await q('#back').click();await q('.source').click();
 assert.ok(await q('#work').evaluate(n=>n.scrollWidth<=n.clientWidth));
 await q('#exit').click();
 // A different local client posts working and review while this dialog is open.
 await page.setViewportSize({width:1360,height:900});
 await page.evaluate(()=>{
  const root=document.getElementById('nai-media-host').shadowRoot;
  let lib=root.naiGetLibrary();
  const items=[{id:'job',version:1,status:'queued',stale:false,character_id:'test',set_id:'set',
    media_ids:['right','left'],hashes:{left:lib.media[0].sha256,right:lib.media[1].sha256},history:[]}];
  window.remote={revision:lib.revision,items,reloads:0,reads:0,changes:0};
  root.naiGetLibrary=()=>lib;
  root.naiReloadLibrary=async()=>{remote.reloads++;lib={...lib,revision:remote.revision}};
  window.fetch=async(path,{body})=>{
    const {action}=JSON.parse(body);
    if(action!=='list'){remote.changes++;throw Error('Unexpected write')}
    remote.reads++;
    if(remote.keepChanging)remote.revision+='x';
    if(remote.pause)await new Promise(r=>window.continueList=r);
    return Response.json({items,revision:remote.revision,previous_revision:remote.revision});
  };
 });
 await page.locator('#naiOutfitQueue').click();
 await q('#cancel').waitFor();
 await q('#query').fill('Even');
 await q('#kind').selectOption('set');
 await q('#attempt').selectOption('prior');
 await q('#photos [data-mid=left]').click();
 await q('#refresh').click();
 await q('#progress').waitFor({state:'hidden'});
 assert.equal(await q('#photos [aria-pressed=true]').count(),1);
 assert.equal(await page.evaluate(()=>remote.reads),2);
 await q('#photos [data-mid=left]').click();
 await page.evaluate(()=>{
   const job=remote.items[0];
   for(const status of ['working','review']){
     job.history.push({status,media_ids:job.media_ids,at:'2026-01-02'});
     job.version++;job.status=status;remote.revision='v'+job.version;
   }
 });
 await q('#refresh').click();await q('#progress').waitFor({state:'hidden'});
 assert.equal(await q('#status').textContent(),'Awaiting review',await q('#notice').textContent());
 assert.equal(await q('#title').textContent(),'Evening');
 assert.equal(await q('#query').inputValue(),'Even');
 assert.equal(await q('#kind').inputValue(),'set');
 assert.equal(await q('#attempt').inputValue(),'prior');
 assert.deepEqual(await q('#photos .tile').evaluateAll(ns=>ns.map(n=>n.dataset.mid)),['right','left']);
 assert.equal(await q('#past > div').count(),2);
 assert.ok(await q('#next').isHidden()&&await q('#cancel').isHidden());
 assert.equal(await q('#work').evaluate(el=>el.inert),false);
 assert.equal(await page.evaluate(()=>remote.reloads),1);
 await page.evaluate(()=>{remote.keepChanging=true});
 await q('#refresh').click();await q('#progress').waitFor({state:'hidden'});
 assert.ok(await q('#work').evaluate(el=>el.inert));
 assert.match(await q('#notice').textContent(),/changed/);
 assert.equal(await page.evaluate(()=>remote.reloads),2);
 await page.evaluate(()=>{remote.keepChanging=false;remote.pause=true});
 await q('#refresh').click();
 await page.waitForFunction(()=>!!window.continueList);
 await page.evaluate(()=>{
   document.getElementById('nai-media-host').shadowRoot.getElementById('characterSelect').value='other';
   remote.revision='later';window.continueList();
 });
 await q('#progress').waitFor({state:'hidden'});
 assert.ok(await q('#work').evaluate(el=>el.inert));
 assert.equal(await page.evaluate(()=>remote.changes),0);
 assert.equal(await page.evaluate(()=>remote.reloads),3);
 await q('#exit').click();
 await page.evaluate(()=>{
   const root=document.getElementById('nai-media-host').shadowRoot;
   root.getElementById('characterSelect').value='test';
   remote.items.length=0;remote.pause=false;remote.revision=root.naiGetLibrary().revision;
 });
 await page.locator('#naiOutfitQueue').click();
 await q('#photos [data-mid=right]').click();await q('#next').click();
 await page.evaluate(()=>{document.getElementById('nai-media-host').shadowRoot.naiGetLibrary().revision='changed'});
 await q('#next').click();
 assert.equal(await page.evaluate(()=>remote.changes),0);
 assert.ok(await q('#work').evaluate(el=>el.inert));
 assert.match(await q('#summary').textContent(),/1 unsaved/);
 page.once('dialog',d=>d.accept());await q('#exit').click();
 await instructionChecks(page,q);
 await largerSelectionCheck(page,q);
 await concurrentSaveChecks(page,q);
 assert.deepEqual(errors,[]);
 console.log('Outfit queue preserves independent outcomes, excludes stale selections and never retries a failed request.');
}

async function largerSelectionCheck(page,q){
 await page.evaluate(()=>{
  const lib=document.getElementById('nai-media-host').shadowRoot.naiGetLibrary();
  lib.sets[0].media_ids.push('done','busy','old');
  saved.status='queued';
 });
 await page.locator('#naiOutfitQueue').click();
 await q('#all').click();assert.ok(await q('#photoLimit').isVisible());
 await q('#photos [data-mid=old]').click();assert.ok(await q('#photoLimit').isHidden());
 await q('#all').click();await q('#next').click();
 assert.equal(await q('#photos .chosen').count(),5);
 assert.ok(await q('#photoLimit').isVisible()&&await q('#next').isEnabled());
 page.once('dialog',d=>d.accept());await q('#exit').click();
 await page.evaluate(()=>document.getElementById('nai-media-host').shadowRoot.naiGetLibrary().sets[0].media_ids.splice(2));
}

async function concurrentSaveChecks(page,q){
 for(const timing of ['before','during','plain','advance','continued','different','id','version','digest','held','owner']){
  await page.evaluate(timing=>{
   const root=document.getElementById('nai-media-host').shadowRoot;
   let lib=root.naiGetLibrary(),revision=lib.revision,items=[];
   root.getElementById('characterSelect').value='test';
   window.stats={writes:0,lists:0,reloads:0};
   root.naiGetLibrary=()=>lib;
   root.naiReloadLibrary=async()=>{stats.reloads++;lib={...lib,revision}};
   root.naiApplyLibraryPatch=async p=>{lib.revision=p.revision};
   root.naiOutfitRequest=async()=>({sets:stats.writes&&timing==='held'?[{media_ids:['left']}]:[]});
   window.fetch=async(path,{body})=>{
    const req=JSON.parse(body);
    if(req.action==='list'){
     stats.lists++;
     if(stats.writes&&timing==='continued'&&stats.lists===2)revision+='x';
     return Response.json({items,instructions_limit:1000,previous_revision:revision,revision});
    }
    stats.writes++;
    const previous_revision=timing==='plain'||timing==='during'?revision:revision+'x';
    const row={...req,id:'saved',status:'queued',version:1,history:[{version:1,status:'queued',media_ids:req.media_ids}]};
    items=[row];revision=previous_revision+'s';
    const res=Response.json({items,instructions_limit:1000,previous_revision,revision});
    if(timing==='during')lib={...lib,revision:revision+'other'};
    if(timing==='owner')root.getElementById('characterSelect').value='other';
    if(timing==='different')row.instructions='Other edit';
    if(timing==='id')row.id='other';
    if(timing==='version')row.version++;
    if(timing==='digest')row.hashes[row.media_ids[0]]='a'.repeat(64);
    if(timing==='advance'){
     row.version++;row.status='working';revision+='w';
     row.history.push({version:2,status:'working',media_ids:row.media_ids});
    }
    return res;
   };
  },timing);
  await page.locator('#naiOutfitQueue').click();
  await q('#instructions').waitFor();
  await q('#photos [data-mid=right]').click();await q('#photos [data-mid=left]').click();
  await q('#instructions').fill('Other draft');
  await q('.source').nth(1).click();await q('#instructions').fill('No hat');
  await q('#next').click();await q('#next').click();
  await q('#progress').waitFor({state:'hidden'});
  const stop=['continued','different','id','version','digest','owner','held'].includes(timing);
  assert.equal(await q('#work').evaluate(e=>e.inert),stop,timing+' '+await q('#notice').textContent());
  const reloads=['plain','owner'].includes(timing)?0:1;
  assert.deepEqual(await page.evaluate(()=>stats),{writes:1,lists:1+reloads,reloads});
  if(!stop||timing==='continued'){
   if(!stop){
    assert.equal(await q('#instructions').inputValue(),'No hat');
    assert.equal(await q('#status').textContent(),timing==='advance'?'In progress':'Queued');
   }
   await q('#refresh').click();await q('#progress').waitFor({state:'hidden'});
   await q('.source').first().click();assert.equal(await q('#instructions').inputValue(),'Other draft');
   await q('#next').click();
   assert.deepEqual(await q('#photos .tile').evaluateAll(ns=>ns.map(n=>n.dataset.mid)),['right','left']);
   assert.equal(await page.evaluate(()=>stats.writes),1);
  }
  page.once('dialog',d=>d.accept());await q('#exit').click();
 }
 console.log('Concurrent saves reconcile once, preserve unrelated drafts and never replay writes.');
}

async function instructionChecks(page,q){
 await page.evaluate(()=>{
  const root=document.getElementById('nai-media-host').shadowRoot;
  const lib=root.naiGetLibrary();
  root.naiApplyLibraryPatch=async patch=>{lib.revision=patch.revision};
  window.saved={id:'s',version:1,status:'queued',character_id:'test',set_id:'set',
    media_ids:['right','left'],hashes:{left:lib.media[0].sha256,right:lib.media[1].sha256},history:[]};
  window.writes=[];
  window.fetch=async(path,{body})=>{
   const request=JSON.parse(body);
   if(request.action!=='list'){
    writes.push(request);
    saved.instructions=request.instructions;saved.version++;saved.status='queued';
    saved.history.push({status:'queued',media_ids:request.media_ids,version:saved.version});
   }
   return Response.json({items:[saved],instructions_limit:1000,block_history:window.blocks,
    previous_revision:lib.revision,revision:request.action==='list'?lib.revision:lib.revision+'n'});
  };
 });
 const open=async()=>{await page.locator('#naiOutfitQueue').click();await q('#instructions').waitFor()};
 await open();
 const note="Don't include the hat\n🧥 金色 <b>plain text</b>";
 const field=q('#instructions');
 assert.equal(await field.inputValue(),'');
 await field.fill('🧥'.repeat(1000));
 assert.ok(await q('#next').isEnabled());
 await field.fill('🧥'.repeat(1001));
 assert.ok(await q('#next').isDisabled());
 assert.equal(await field.getAttribute('aria-invalid'),'true');
 await field.fill(note);
 await q('.source').nth(1).click();
 assert.equal(await field.inputValue(),'');
 await q('.source').first().click();
 assert.equal(await field.inputValue(),note);
 page.once('dialog',d=>d.dismiss());await q('#exit').click();
 await q('#refresh').click();await q('#progress').waitFor({state:'hidden'});
 assert.equal(await field.inputValue(),note);
 await q('#next').click();
 assert.equal(await q('#next').textContent(),'Update queue');
 assert.equal(await page.evaluate(()=>writes.length),0);
 await q('#next').click();
 await q('#cancel').waitFor();
 const [request]=await page.evaluate(()=>writes);
 assert.deepEqual(request.media_ids,['right','left']);
 assert.equal(request.instructions,note);
 assert.equal(request.expected,1);
 await q('#exit').click();await open();
 assert.equal(await field.inputValue(),note);
 await q('#next').click();
 assert.equal(await q('#next').textContent(),'Done');
 await field.fill('');
 assert.equal(await q('#next').textContent(),'Update queue');
 await q('#next').click();await q('#cancel').waitFor();
 assert.deepEqual(await page.evaluate(()=>writes.map(w=>w.instructions)),[note,'']);
 await page.evaluate(()=>{saved.status='working';saved.instructions='Keep this'});
 await q('#refresh').click();await q('#progress').waitFor({state:'hidden'});
 assert.equal(await field.inputValue(),'Keep this');
 assert.ok(!await field.isEditable());
 await page.evaluate(()=>{saved.status='blocked';saved.history.push({status:'blocked',media_ids:saved.media_ids})});
 const refresh=async()=>{await q('#refresh').click();await q('#progress').waitFor({state:'hidden'})};
 await refresh();
 assert.ok(!await field.isEditable(),'Old Companion still locks blocked cards');
 await page.evaluate(()=>{saved.change_required=true});
 await refresh();
 assert.ok(await field.isEditable(),'Change the instructions on a blocked card');
 assert.ok(await q('#next').isDisabled());
 for(const text of ['  ', ' KEEP   this ', '']){
  await field.fill(text);assert.ok(await q('#next').isDisabled());
 }
 await field.fill('Use a long coat');
 await q('#next').click();
 assert.equal(await q('#next').textContent(),'Queue revision');
 assert.equal(await page.evaluate(()=>writes.length),2);
 await q('#next').click();
 await q('#cancel').waitFor();
 const change=await page.evaluate(()=>writes[2]);
 assert.equal(change.expected,3);
 assert.equal(change.instructions,'Use a long coat');
 assert.deepEqual(change.media_ids,['right','left']);
 await q('#exit').click();await open();
 assert.equal(await field.inputValue(),change.instructions);
 assert.match(await q('#past').textContent(),/Blocked/);
 await page.route('**/api/wardrobe/blocks/**',route=>route.fulfill({contentType:'image/svg+xml',
  body:'<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15"></svg>'}));
 await page.evaluate(()=>{window.blocks=[
  {character_id:'test',title:'Early <b>draft</b>',stage:'input',refs:[{asset:'a'.repeat(64)}]},
  {character_id:'test',request:'s',version:3,variant:'original',refs:[null,{media_id:'left',sha256:'c'.repeat(64)}]},
  {character_id:'other',title:'Private',refs:[]}
 ]});
 await refresh();
 await field.fill('Unsaved sleeve changes');
 assert.equal(await q('#showBlocks').textContent(),'Block history · 2');
 await q('#showBlocks').click();
 assert.equal(await q('#blockedList article').count(),2);
 assert.match(await q('#blockedList').textContent(),/Early <b>draft<\/b>/);
 assert.match(await q('#blockedList').textContent(),/Queue v3 · original · Now queued/);
 assert.equal(await q('#blockedList small').count(),2);
 await q('#blockedList .tile').click();
 await q('#zoom').waitFor();
 await page.keyboard.press('Escape');
 await q('#backToQueue').click();
 assert.equal(await field.inputValue(),'Unsaved sleeve changes');
 await field.fill('');
 assert.ok(await q('#next').isDisabled());
 await field.fill(change.instructions);
 assert.equal(await page.evaluate(()=>writes.length),3);
 await q('#exit').click();
}

// A late reply must never label a different profile or an already recycled tile.
async function galleryChecks(browser){
 const page=await browser.newPage();
 page.setDefaultTimeout(3500);
 await page.route('**/*',r=>r.request().isNavigationRequest()
   ?r.fulfill({contentType:'text/html',body:'<div id="nai-media-host"></div>'}):r.abort());
 await page.goto('http://127.0.0.1/library/');
 await page.evaluate(()=>{
  const root=document.querySelector('#nai-media-host').attachShadow({mode:'open'});
  root.innerHTML='<div id="naiLibToolsPanel"><div class="glCommands"></div></div><input id="characterSelect" value="one"><div id="grid"></div>';
  const photos=['cover','ref','former','blocked','old','other'].map((id,i)=>({
   id,stored_rel:id+'.jpg',media_type:'image',character_id:id==='other'?'two':'one',sha256:String(i).repeat(64)}));
  const group=(id,...media_ids)=>({id,character_id:'one',media_ids});
  const lib={revision:'r',characters:[{id:'one'},{id:'two'}],media:photos,
   sets:[group('set','cover','ref'),group('moved','former'),group('none','blocked','old')]};
  const person=root.getElementById('characterSelect'),grid=root.getElementById('grid');
  root.naiGetLibrary=()=>lib;root.naiFindMedia=id=>photos.find(m=>m.id===id);
  root.naiPhotoSets=id=>lib.sets.filter(g=>g.media_ids.includes(id));
  root.naiOutfitRequest=async()=>({sets:[]});
  root.naiVersionMediaUrl=()=>document.createElement('canvas').toDataURL();
  const nodes=new Map();
  root.naiVirtualGrid={render(key,rows,options){
   grid.replaceChildren();
   for(const row of rows){
    const el=nodes.get(row)||document.createElement('div');nodes.set(row,el);
    if(row.media_ids){el.className='naiSetTile';el.dataset.setId=row.id}
    else{el.className='tile';el.dataset.id=row.id}
    grid.append(el);options.onVisibleEntry?.(el,{value:row});
   }
  }};
  window.show=owner=>{person.value=owner;root.naiVirtualGrid.render('test',[...lib.sets,...photos],{})};
  const job=(m,set_id,status,stale=false)=>({character_id:m.character_id,set_id,status,stale,media_ids:[m.id],hashes:{[m.id]:m.sha256}});
  const items=[job(photos[1],'set','completed'),job(photos[2],null,'review',true),
   job(photos[3],'none','blocked'),job(photos[4],'none','completed'),job(photos[5],null,'review')];
  photos[4].sha256='f'.repeat(64);
  window.reads=[];
  window.fetch=async(path,{body})=>{
   if(path!=='/api/wardrobe/queue'||JSON.parse(body).action!=='list')throw Error('Unexpected gallery action');
   await new Promise(resolve=>reads.push(resolve));
   return Response.json({items,revision:'r',previous_revision:'r',past_outfits:[
    {character_id:'one',media_id:'ref',sha256:photos[1].sha256,kind:'study'},
    {character_id:'one',media_id:'former',sha256:photos[2].sha256,kind:'completed'}
   ]});
  };
 });
 await page.addScriptTag({path:'ui-src/library-wardrobe.js'});
 const flags=page.locator('#grid .naiOutfitFlag');
 const ids=()=>flags.evaluateAll(nodes=>nodes.map(n=>n.parentNode.dataset.setId||n.parentNode.dataset.id));
 await page.evaluate(()=>{show('one');show('one');reads[0]()});
 await flags.first().waitFor();
 assert.deepEqual(await ids(),['set','moved','ref','former']);
 assert.equal(await flags.first().getAttribute('aria-label'),'Outfit · Complete');
 assert.equal(await flags.nth(2).getAttribute('aria-label'),'Outfit · Complete');
 assert.match(await flags.nth(1).getAttribute('aria-label'),/Earlier.*Draft/);
 assert.equal(await page.evaluate(()=>reads.length),1);
 await page.evaluate(()=>{show('two');show('one')});
 assert.equal(await flags.count(),0);
 await page.evaluate(()=>show('two'));
 await page.evaluate(()=>{reads.at(-1)();reads[1]()});
 await flags.first().waitFor();
 assert.deepEqual(await ids(),['other']);
 await page.evaluate(()=>{
  window.actions=[];
  window.fetch=async(path,{body})=>{
   actions.push(JSON.parse(body));
   return Response.json({items:[],revision:'r',previous_revision:'r',past_outfits:[
    {character_id:'one',media_id:'ref',sha256:'1'.repeat(64),kind:'completed'},
    {character_id:'one',media_id:'former',sha256:'2'.repeat(64),kind:'study'},
    {character_id:'one',media_id:'old',sha256:'4'.repeat(64),kind:'completed'},
    {character_id:'two',media_id:'blocked',sha256:'3'.repeat(64),kind:'completed'}
   ]});
  };
  show('one');
 });
 await flags.first().waitFor();
 assert.deepEqual(await ids(),['set','moved','ref','former']);
 assert.deepEqual(await flags.evaluateAll(ns=>ns.map(n=>n.getAttribute('aria-label'))),
  ['Past outfit','Past study','Past outfit','Past study']);
 await page.locator('#naiOutfitQueue').click();
 const q=id=>page.locator('#naiOutfitDialog').locator('#'+id);
 await q('pastCount').getByText(/2 photos marked automatically/).waitFor();
 assert.equal(await q('showPast').count(),0);
 await q('attempt').selectOption('result');
 assert.equal(await q('list').locator('.source').count(),0);
 assert.equal(await flags.count(),4);
 assert.deepEqual(await page.evaluate(()=>actions),Array(2).fill({action:'list',character_id:'one'}));
 await page.close();
 console.log('Outfit flags follow exact references, Set membership and current profile.');
}
