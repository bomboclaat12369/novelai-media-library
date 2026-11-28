const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

const gateway={status:502,contentType:'text/plain',body:'The local program disconnected. Reopen its section to reconnect.'};

(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--selection-review']);
 let browser,stderr='';
 server.stderr.on('data',b=>stderr+=b);
 try {
  const info=await new Promise((resolve,reject)=>{
   let out='';
   server.stdout.on('data',b=>{out+=b;if(out.includes('\n'))resolve(JSON.parse(out.split('\n')[0]));});
   server.on('exit',code=>reject(Error(stderr+code)));
   server.on('error',reject);
  });
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true,args:['--no-sandbox','--disable-gpu','--disable-background-networking']});
  const page=await browser.newPage({viewport:{width:1650,height:1040}}), errors=[], hydration=[];
  page.setDefaultTimeout(15000);
  page.on('pageerror',e=>errors.push(e.message));
  let failRelated=false,failDraft=false,holdDraft=false,releaseDraft,dropSaveAck=false,failState=false,saveCalls=[];
  let markDraftIntercepted;
  const draftIntercepted=new Promise(resolve=>{markDraftIntercepted=resolve});
  const origin=new URL(info.url).origin;
  await page.route('**/*',async route=>{
   const url=new URL(route.request().url());
   if(url.origin!==origin)return route.abort();
   if(url.pathname.endsWith('/selection-images'))hydration.push(route.request().postDataJSON());
   if(url.pathname.endsWith('/related')&&failRelated)return route.fulfill(gateway);
   if(url.pathname.endsWith('/draft')){
    if(failDraft)return route.fulfill(gateway);
    if(holdDraft) {
     holdDraft=false;
     await new Promise(resolve=>{releaseDraft=resolve;markDraftIntercepted()});
    }
   }
   if(url.pathname.endsWith('/state')&&failState)return route.fulfill(gateway);
   if(url.pathname.endsWith('/save')){
    const payload=route.request().postDataJSON();
    saveCalls.push(payload);
    if(dropSaveAck&&payload.membership_confirmation){
     dropSaveAck=false;
     const response=await route.fetch();
     assert.equal(response.status(),200);
     assert.ok((await response.json()).save_receipt.id);
     return route.fulfill(gateway);
    }
   }
   return route.continue();
  });
  await page.goto(info.url);
  await page.waitForFunction(()=>sessionReady&&currentId==='post:1');
  const pending=info.ids[2],crossPost=info.ids[7];
  const pick=id=>page.locator('#grid [data-id="'+id+'"] [data-pick]').click();
  const nav=label=>page.locator('#postList > button').filter({hasText:label}).click();
  const use=page.locator('#suggestions .match').filter({hasText:'Existing shoot'}).getByRole('button',{name:'Use',exact:true});
  const backend=()=>page.evaluate(()=>api('state'));
  const selected=()=>page.evaluate(()=>[...selection]);
  const save=page.locator('#save');

  await pick(pending);
  await use.waitFor();
  await page.locator('#setName').fill('Keep draft name');
  failRelated=true;
  const pickedDraft=page.waitForResponse(response=>response.url().endsWith('/draft')&&
   response.request().postDataJSON().target==='library:existing');
  await use.click();
  await page.getByRole('button',{name:'Retry suggestions'}).waitFor();
  assert.equal(await page.locator('#target').inputValue(),'library:existing');
  assert.match(await save.textContent(),/Add to set/);
  assert.equal((await (await pickedDraft).json()).saved,true);
  assert.equal((await backend()).state.target,'library:existing');
  assert.equal(saveCalls.length,0);
  assert.deepEqual(await selected(),[pending]);
  assert.equal(await page.locator('#setName').inputValue(),'Keep draft name');
  failRelated=false;
  await page.getByRole('button',{name:'Retry suggestions'}).click();
  await page.getByRole('button',{name:'Retry suggestions'}).waitFor({state:'hidden'});

  failDraft=true;
  await page.locator('#target').selectOption('');
  await use.click();
  await save.click();
  await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('Your draft is still here'));
  assert.equal(saveCalls.length,0);
  assert.equal(await page.locator('#target').inputValue(),'library:existing');
  failDraft=false;

  await nav('Post 2');
  await page.waitForFunction(()=>!busy&&currentId==='post:2');
  await pick(crossPost);
  await nav('Mixed dump');
  await page.waitForFunction(()=>!busy&&currentId==='post:dump');
  holdDraft=true;
  const pendingDraft=page.waitForRequest(request=>request.url().endsWith('/draft')&&request.postDataJSON().ids.length===67);
  await page.locator('#selectAll').click();
  await page.waitForFunction(()=>selection.size===67);
  await pendingDraft;
  await draftIntercepted;
  const ordered=await selected();
  assert.deepEqual(ordered.slice(0,2),[pending,crossPost]);
  assert.equal(await page.evaluate(()=>images.has('dump-image-0064')),false);
  await page.locator('#grid').evaluate(grid=>{grid.scrollTop=410});
  const before=await page.evaluate(()=>({post:currentId,offset,scroll:$('grid').scrollTop,target:$('target').value,history:sessionStorage.getItem('organizer-back')}));
  const gallery=page.locator('#selectedPhotos');
  await page.locator('#reviewSelection').click();
  await gallery.getByText('1–60 of 67 selected').waitFor();
  await gallery.locator('img').first().waitFor();
  const tileIds=()=>gallery.locator('img').evaluateAll(imgs=>imgs.map(el=>new URL(el.src).searchParams.get('id')));
  const first=await tileIds();
  await gallery.getByRole('button',{name:'Next page →'}).click();
  await gallery.getByText('61–67 of 67 selected').waitFor();
  await gallery.locator('img').first().waitFor();
  assert.deepEqual(first.concat(await tileIds()),ordered);
  assert.ok(hydration.every(call=>call.ids.length<=60&&call.job==='fixture-job'&&call.scope));
  const last=gallery.getByRole('button',{name:/Inspect /}).last();
  await last.click();
  await page.waitForFunction(()=>$('viewer').open&&$('largeImage').naturalWidth>0);
  assert.equal(await page.locator('#largeImage').evaluate(el=>new URL(el.src).searchParams.get('job')),'fixture-job');
  await page.locator('#viewerSelect').click();
  await page.locator('#viewerClose').click();
  await gallery.getByText('61–66 of 66 selected').waitFor();
  await gallery.getByRole('button',{name:/Deselect /}).first().click();
  await gallery.getByText('61–65 of 65 selected').waitFor();
  await gallery.getByRole('button',{name:'Back to organizer'}).click();
  const after=await page.evaluate(()=>({post:currentId,offset,scroll:$('grid').scrollTop,target:$('target').value,history:sessionStorage.getItem('organizer-back')}));
  assert.deepEqual(after,before);
  assert.equal(await page.locator('#setName').inputValue(),'Keep draft name');
  assert.equal(await page.locator('#selectionCount').textContent(),'65 selected');
  assert.equal(typeof releaseDraft,'function');
  const lastDraft=page.waitForResponse(response=>response.url().endsWith('/draft')&&
   response.request().postDataJSON().ids.length===65);
  releaseDraft();
  assert.equal((await (await lastDraft).json()).saved,true);
  assert.deepEqual((await backend()).state.selection,await selected());

  await page.locator('#clear').click();
  await page.locator('#reviewSelection').click();
  await gallery.getByText('0 selected',{exact:true}).waitFor();
  await gallery.getByRole('button',{name:'Back to organizer'}).click();
  await nav('Post 2');
  await page.waitForFunction(()=>!busy&&currentId==='post:2');
  const conflict=info.ids[6];
  await pick(conflict);
  const revision=(await backend()).state.revision;
  // A second window changes the review revision without consuming this selection.
  await page.evaluate(id=>api('pin',{job:data.job,revision:data.state.revision,id,pinned:true}),crossPost);
  await save.click();
  await page.waitForFunction(()=>!busy&&document.querySelector('#notice').textContent.includes('changed in another window'));
  assert.deepEqual(await selected(),[conflict]);
  assert.equal(await page.locator('#target').inputValue(),'library:existing');
  assert.equal(await page.locator('#setName').inputValue(),'Keep draft name');
  assert.equal(saveCalls.length,0);

  dropSaveAck=true;
  await save.click();
  await page.locator('#membershipWarning').waitFor();
  await page.locator('#membershipContinue').click();
  await page.waitForFunction(()=>!busy&&$('save').textContent==='Retry Set save');
  assert.deepEqual(await selected(),[conflict]);
  assert.equal(await page.locator('#target').inputValue(),'library:existing');
  assert.equal(await page.locator('#clear').isDisabled(),true);
  const anotherPick=page.locator('#grid [data-id="'+crossPost+'"] [data-pick]');
  assert.equal(await anotherPick.isDisabled(),true);
  await anotherPick.dispatchEvent('click',{shiftKey:true});
  await page.locator('#selectAll').dispatchEvent('click');
  assert.deepEqual(await selected(),[conflict]);
  assert.equal(saveCalls.length,2);
  assert.equal((await backend()).state.revision,revision+2);

  failState=true;
  await save.click();
  await page.getByRole('button',{name:'Refresh Set view'}).waitFor();
  assert.equal(saveCalls.length,3);
  assert.deepEqual(saveCalls[1],saveCalls[2]);
  assert.equal(await page.locator('#selectionCount').textContent(),'0 selected');
  assert.match(await page.locator('.basket').textContent(),/1 selected photo saved in “Existing Shoot”/);
  failState=false;
  await page.getByRole('button',{name:'Refresh Set view'}).click();
  await page.waitForFunction(id=>!busy&&data.sets.find(g=>g.id==='library:existing').members.includes(id),conflict);
  assert.equal((await backend()).state.revision,revision+2);
  const movedState=await backend();
  assert.equal(movedState.sets.some(g=>g.name==='Other Shoot'&&g.members.includes(conflict)),false);
  await page.locator('#undo').click();
  await page.waitForFunction(id=>!busy&&data.sets.some(g=>g.name==='Other Shoot'&&g.members.includes(id)),conflict);
  await page.locator('#clear').click();
  await nav('Disposable clip');
  await page.waitForFunction(()=>!busy&&currentId==='post:clip');
  await pick(info.video);
  await page.locator('#reviewSelection').click();
  await gallery.getByRole('button',{name:/Inspect /}).click();
  await page.waitForFunction(()=>$('viewer').open&&$('largeImage').naturalWidth>0);
  assert.equal(await page.locator('#originalQuality').isDisabled(),true);
  const clipOpened=page.waitForResponse(response=>response.url().endsWith('/history/open'));
  await page.locator('#viewerOriginal').click();
  assert.equal((await clipOpened).status(),200);
  await page.locator('#viewerClose').click();
  await gallery.getByRole('button',{name:'Back to organizer'}).click();
  await page.locator('#clear').click();
  await nav('Post 1');
  await page.waitForFunction(()=>!busy&&currentId==='post:1');
  await pick(pending);
  await page.locator('#reviewSelection').click();
  await gallery.getByRole('button',{name:/Inspect /}).click();
  await page.waitForFunction(()=>$('viewer').open);
  await page.evaluate(()=>api('switch',{job:data.job,id:'other-job'}));
  const denied=page.waitForResponse(response=>response.url().endsWith('/history/open'));
  await page.locator('#viewerOriginal').click();
  const response=await denied;
  assert.equal(response.status(),400);
  assert.equal(response.request().postDataJSON().job,'fixture-job');
  assert.match((await response.json()).error,/active collection changed/);
  await page.locator('#viewer [role=status]').filter({hasText:'The active collection changed'}).waitFor();
  const reveal=await page.evaluate(id=>workbenchJSONRequest('/api/history/reveal',{id,...selectedPhotoViewerContext})
   .then(()=>null,e=>e.message),pending);
  assert.match(reveal,/active collection changed/);
  assert.deepEqual(errors,[]);
  console.log('Selected photos and Set save passed: 67 photos, ordered draft writes, proxy 502 recovery, one committed move and Undo, scoped clip opening and stale-collection rejection.');
 } finally {
  await browser?.close();
  if(server.exitCode===null&&server.pid){server.stdin.end();await once(server,'exit');}
 }
})().catch(e=>{console.error(e);process.exitCode=1});
