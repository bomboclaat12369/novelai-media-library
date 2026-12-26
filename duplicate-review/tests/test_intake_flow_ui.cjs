const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
  const fixture=spawn(process.env.WORKBENCH_PYTHON||process.env.NAI_PYTHON||'python3',
    ['-B','duplicate-review/tests/serve_intake_flow.py'],{stdio:['pipe','pipe','inherit']});
  const lines=createInterface({input:fixture.stdout})[Symbol.asyncIterator]();
  const response=async()=>{
    const line=await lines.next();
    assert.ok(!line.done,'Fixture exited before replying');
    return JSON.parse(line.value);
  };
  let browser,page;
  const errors=[],writes=[];
  try{
    const {url}=await response();
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    const reopen=async()=>{
      if(page)await page.close();
      page=await browser.newPage({viewport:{width:1360,height:850}});
      page.setDefaultTimeout(10000);
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{if(r.method()==='POST')writes.push(new URL(r.url()).pathname.split('/').pop())});
      await page.goto(url);
      await page.waitForFunction(()=>sessionReady&&!busy);
    };
    const step=async action=>page.locator('#collectionNext[data-action="'+action+'"]').click();
    const button=name=>page.getByRole('button',{name,exact:true});
    const verify=async()=>{fixture.stdin.write('verify\n');return response()};
    await reopen();
    assert.equal(await page.evaluate(()=>data.images),0);
    await step('downloads');
    await page.getByLabel('Auto-download link').fill('https://www.famousboard.com/threads/123-IntakeFixture');
    await button('Save source').click();
    await page.getByRole('checkbox',{name:/FamousBoard/}).waitFor();
    await page.getByLabel('Media to download').selectOption('both');
    await button('Download new').click();
    await button('Review duplicates (1)').waitFor();
    await button('Review held videos (1)').waitFor();
    await page.locator('dialog.downloads[open]').getByRole('button',{name:'Close',exact:true}).click();
    await step('duplicates');
    const modal=page.getByRole('dialog',{name:'Auto-download duplicates'});
    const review=modal.frameLocator('iframe');
    await review.locator('#grid .card').nth(1).waitFor();
    await review.locator('#grid .card').first().getByRole('button',{name:'Keep',exact:true}).click();
    await review.locator('#finishGroup').click();
    await review.getByText('No pending groups',{exact:true}).waitFor();
    await review.getByRole('button',{name:'Back to Downloads'}).click();
    await modal.waitFor({state:'detached'});
    await page.waitForFunction(()=>!busy&&data.match_remaining===9);

    await reopen();
    await step('first');
    await page.waitForFunction(()=>!busy&&data.sets.length===3&&data.sets.every(s=>s.auto_members.length===3));
    const memberships=()=>page.evaluate(()=>data.sets.map(s=>s.members.slice().sort()).sort());
    const members=await memberships();
    await button('Keep Set & next').click();
    await page.waitForFunction(()=>!busy&&data.sets.filter(s=>s.auto_reviewed?.length===3).length===1);
    await reopen();
    await page.locator('#collectionNext:is([data-action="matched"],[data-action="resume"])').click();
    await button('Keep Set & next').click();
    await button('Keep Set').click();
    await page.waitForFunction(()=>!busy&&data.sets.every(s=>s.auto_reviewed?.length===3));
    await reopen();
    await step('import');
    await button('Apply changes').click();
    await page.getByRole('heading',{name:'Import complete'}).waitFor();
    await page.waitForFunction(()=>!busy);
    const saved=await verify();
    assert.equal(saved.media.length,9);
    assert.deepEqual(saved.sets.map(ids=>ids.slice().sort()).sort(),members);
    assert.deepEqual(saved.sets.flat().sort(),saved.media.slice().sort());
    assert.deepEqual(saved.main,[]);

    await reopen();
    await page.waitForFunction(()=>intakeStatus?.state.held_videos===1);
    assert.equal(await page.locator('#collectionNext').isVisible(),false);
    assert.deepEqual(await memberships(),members);
    assert.deepEqual(await verify(),saved);
    for(const action of ['auto-start','auto_sets','transfer-apply'])
      assert.equal(writes.filter(route=>route===action).length,1,action);
    assert.deepEqual(errors,[]);
    console.log('PASS source → duplicate choice → reopen → drafts → approve → reopen → import once → reopen. Nine Set members, one held video, zero Main.');
  }catch(error){
    if(page&&!page.isClosed())console.error((await page.locator('body').innerText()).slice(0,950),errors);
    throw error;
  }finally{
    await browser?.close();
    fixture.stdin.end();
    if(fixture.exitCode===null)await once(fixture,'exit');
  }
})().catch(error=>{console.error(error);process.exitCode=1});
