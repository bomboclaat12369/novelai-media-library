const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
  const server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer_import.py'],{stdio:['pipe','pipe','inherit']});
  let browser;
  try{
    const lines=createInterface({input:server.stdout});
    const {url}=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(server,'exit').then(([code])=>{throw Error('Server exit '+code)})]));
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    const page=await browser.newPage({viewport:{width:1280,height:820}});
    page.setDefaultTimeout(8000);
    const errors=[],transfers=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',request=>{
      const path=new URL(request.url()).pathname.split('/').pop();
      if(path.startsWith('transfer-'))transfers.push(path);
    });
    await page.goto(url);
    await page.waitForFunction(()=>sessionReady&&view&&!busy);
    const dialog=page.locator('#transferDialog');
    const button=name=>dialog.getByRole('button',{name,exact:true});
    const done=dialog.getByRole('heading',{name:'Import complete'});
    const retry=button('Retry refresh');
    const skip=button('Skip conflicting set images');
    const idle=()=>page.waitForFunction(()=>!busy);
    const failure=error=>({status:503,json:{error}});
    await page.locator('#applyDrafts').click();
    for(const [response,message] of [[failure('Apply failed.'),/Apply failed/],[{json:{sets:1}},/did not confirm/]]){
      await page.route('**/transfer-apply',route=>route.fulfill(response),{times:1});
      await skip.click();
      await button('Preview again').waitFor();
      assert.match(await dialog.innerText(),message);
      assert(!await done.count()&&!await retry.count());
      await button('Preview again').click();
    }
    await skip.waitFor();

    // Hold the first read after the real commit. Its receipt must already be visible.
    transfers.length=0;
    let release;
    const blocked=new Promise(resolve=>{release=resolve});
    await page.route('**/api/organizer/state',async route=>{
      await blocked;
      await route.fulfill(failure('State unavailable.'));
    },{times:1});
    const reading=page.waitForRequest('**/api/organizer/state');
    await page.route('**/transfer-apply',async route=>{
      const applied=await route.fetch();
      assert(applied.ok());
      await route.abort('failed');
    },{times:1});
    await page.route('**/transfer-receipt',route=>route.abort('failed'),{times:1});
    await skip.click();
    await button('Check receipt').waitFor();
    assert.match(await dialog.innerText(),/Import unconfirmed/);
    assert.equal(transfers.at(-1),'transfer-receipt');
    const copied=transfers.filter(path=>path==='transfer-import').length;
    await button('Check receipt').click();
    await reading;
    try{
      assert(await done.isVisible(),'The receipt must appear before Workbench finishes refreshing');
      assert.equal(transfers.at(-1),'transfer-receipt');
      assert.equal(transfers.filter(path=>path==='transfer-import').length,copied);
      assert.match(await dialog.innerText(),/Confirmed from the saved receipt/);
      assert.match(await dialog.innerText(),/1 regular Set applied/);
      assert.match(await dialog.innerText(),/1 individual image processed/);
      assert.match(await dialog.innerText(),/1 conflicting photo skipped/);
      assert(await dialog.getByRole('link',{name:'Open Media Library'}).isVisible());
      assert.match(await dialog.innerText(),/Choose Filters → Latest import/);
      assert(await dialog.getByRole('progressbar',{name:'Refreshing Workbench'}).isVisible());
      assert(!await skip.count()&&!await button('Preview again').count());
      await button('Close').click();
      assert(!await dialog.isVisible());
    }finally{release()}
    await idle();
    assert(await retry.isVisible(),'A late refresh failure must still offer a retry');
    assert.match(await dialog.innerText(),/State unavailable/);
    assert(!await dialog.getByRole('progressbar').count());
    assert.equal(transfers.filter(path=>path==='transfer-apply').length,1);
    const committed=[...transfers];
    await page.route('**/api/organizer/page?*',route=>route.fulfill(failure('Page unavailable.')),{times:1});
    await retry.click();
    await dialog.getByText(/Page unavailable/).waitFor();
    assert(await done.isVisible());
    await retry.click();
    await idle();
    assert.deepEqual(transfers,committed);
    assert(await done.isVisible()&&!await retry.count()&&!await dialog.getByRole('progressbar').count());
    assert.equal(await page.evaluate(()=>data.individuals.length),0);
    await button('Close').click();

    // Only a new, explicit import may move the skipped photo.
    await page.locator('#applyDrafts').click();
    await button('Apply and move memberships').click();
    await done.waitFor();
    await idle();
    assert.doesNotMatch(await dialog.innerText(),/conflicting photo skipped/);
    assert(!await retry.count());
    assert.equal(transfers.filter(path=>path==='transfer-apply').length,2);
    assert.deepEqual(errors,[]);
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.pid){server.stdin.end();await once(server,'exit')}
  }
  assert.equal(server.exitCode,0);
  console.log('Verified import failure, lost Apply and receipt replies, skipped conflict, refresh without replay and normal import.');
})().catch(error=>{console.error(error);process.exitCode=1});
