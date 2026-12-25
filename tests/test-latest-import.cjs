// Actual Library, disposable companion and one completed Workbench transfer.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
  const server=spawn(process.env.NAI_PYTHON||'python',['-B','tests/serve_efficiency_fixture.py'],
    {windowsHide:true,env:{...process.env,NAI_LATEST_IMPORT_FIXTURE:'1',NAI_TEST_PORT:'0',NAI_RELEASE_CONFIG:'release-standalone.json'}});
  server.stderr.pipe(process.stderr);
  let browser,page;
  try{
    const port=await new Promise((resolve,reject)=>{
      server.stdout.on('data',b=>{const m=b.toString().match(/READY (\d+)/);if(m)resolve(m[1])});
      server.on('exit',c=>reject(Error('server '+c)));server.on('error',reject);
    });
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    page=await browser.newPage({viewport:{width:1280,height:820}});
    page.setDefaultTimeout(6500);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('dialog',async d=>{errors.push(d.message());await d.dismiss()});
    const url='http://127.0.0.1:'+port;
    await page.goto(url+'/library/');
    await page.getByText('Local library connected',{exact:true}).waitFor();
    const visible=()=>page.locator('#grid .tile[data-id]').evaluateAll(ts=>ts.map(t=>t.dataset.id));
    const snapshot=async()=> (await page.request.get(url+'/api/library')).json();
    const ids=async (...expected)=>{
      for(let i=0;i<48;i++){
        if(JSON.stringify(await visible())===JSON.stringify(expected))return;
        await page.waitForTimeout(50);
      }
      assert.deepEqual(await visible(),expected);
    };
    const choose=async label=>{
      await page.locator('#libFilters').click();
      await page.getByRole('button',{name:label,exact:true}).click();
    };
    const status=page.locator('#grid .naiSetBreadcrumb [role=status]');
    const wait=text=>status.filter({hasText:text}).waitFor();
    const refresh=()=>page.click('#naiRefreshImport');
    const change=async name=>{
      await page.click('#libIdentity');await page.locator('.glPerson').filter({hasText:name}).click();
    };
    await choose('Latest import');await wait('No verified');await ids();
    await page.click('#naiSetBackBtn');
    const result=await page.request.post(url+'/test/transfer',{data:{}});
    assert.equal(result.status(),200);
    const batch=await result.json();
    const after=await snapshot(), byId=key=>batch.individuals['transfer-'+key].id;
    assert.equal(batch.media_ids.length,4);assert.equal(batch.rapid_ids.length,1);
    assert.equal(after.media.find(m=>m.id===byId(0)).in_all,false);
    const expected=batch.media_ids.filter(mid=>[byId(0),byId(1)].includes(mid));
    await choose('Latest import');
    await wait('4 in the last Workbench import');await ids(...expected);
    assert.match(await status.innerText(),/1 held .*1 in Rapid Review/);
    assert.equal(await page.locator('.naiRecentSetCaption').count(),1);
    assert.equal(await page.locator('#grid .naiMainBadge').count(),1);
    const navigation=()=>page.evaluate(()=>document.getElementById('nai-media-host').shadowRoot.naiViewerCollectionIds());
    assert.deepEqual(await navigation(),expected);
    await page.locator('#naiRecentOutsideMain').check();await ids(byId(0));
    await page.locator('#grid .naiRecentSetCaption').click();
    await page.locator('#naiRecentOutsideMain').waitFor({state:'detached'});
    await page.click('#naiSetBackBtn');await ids(byId(0));
    await page.locator('#naiRecentOutsideMain').uncheck();
    await page.selectOption('#naiRecentSetType','video');await ids();
    await page.selectOption('#naiRecentSetType','image');await ids(...expected);
    await page.fill('#search','main:no');await ids(byId(0));
    await page.fill('#search','');await ids(...expected);
    await choose('Recent Set items');
    await page.locator('#naiRefreshImport').waitFor({state:'detached'});
    assert.equal((await visible()).length,2);
    assert(!(await visible()).includes(byId(1)));
    assert.equal((await snapshot()).revision,after.revision,'browsing must be read-only');
    await page.setViewportSize({width:960,height:700});
    const endpoint='**/api/organizer/latest?*';
    await page.route(endpoint,r=>r.fulfill({status:404,body:''}),{times:1});
    await choose('Latest import');await wait('Could not verify');await ids();
    await page.route(endpoint,r=>r.fulfill({json:{...batch,owner:'wrong',revision:after.revision}}),{times:1});
    await refresh();await wait('Could not verify');await ids();
    await refresh();await wait('4 in the last');await ids(...expected);
    assert(await page.locator('#grid .naiSetBreadcrumb').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    // Make a real Main decision in this view and retain the existing Set.
    await page.locator('#naiRecentOutsideMain').check();await ids(byId(0));
    await page.locator('#grid .tile[data-id]').first().click({modifiers:['Control']});
    await page.selectOption('#naiBulk select[aria-label="Image action"]','main+');
    await page.click('#naiApplyImages');
    await page.locator('#naiBulk').waitFor({state:'hidden'});
    await ids();
    const edited=await snapshot();
    assert(edited.media.find(m=>m.id===byId(0)).in_all);
    assert.deepEqual(edited.sets.map(s=>s.media_ids),after.sets.map(s=>s.media_ids));
    await page.locator('#naiRecentOutsideMain').uncheck();await ids(...expected);
    // A discarded pending item must not hide the surviving import.
    const removed=await page.request.post(url+'/api/rapid-review/resolve',{headers:{Origin:url},
      data:{action:'discard',media_ids:batch.rapid_ids,character_id:batch.owner}});
    assert.equal(removed.status(),200);
    await refresh();await wait('1 no longer available');await ids(...expected);
    assert(!/in Rapid Review/.test(await status.innerText()));
    let release;
    const gate=new Promise(r=>release=r);
    let intercepted;
    const started=new Promise(r=>intercepted=r);
    await page.route(endpoint,async r=>{const response=await r.fetch();intercepted();await gate;await r.fulfill({response})},{times:1});
    await refresh();await started;
    await change('Other fixture');release();
    await page.locator('#naiRefreshImport').waitFor({state:'detached'});
    await choose('Latest import');await wait('No verified');await ids();
    assert.deepEqual(await navigation(),[]);
    assert.deepEqual(errors,[]);
    console.log('Latest import receipt, stale tab, manual Main, held, queue, navigation, filters, errors and owner changes OK');
  }catch(e){
    if(page){
      fs.mkdirSync('.release-output',{recursive:true});
      console.error((await page.locator('#grid .naiSetBreadcrumb').allTextContents()).join(' ').slice(0,320));
      await page.screenshot({path:'.release-output/latest.png'});
    }
    throw e;
  }finally{await browser?.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
