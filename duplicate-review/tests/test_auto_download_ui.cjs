const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {once} = require('node:events');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + '/playwright');

// Hold one real request until the test has exercised the controls that should be live.
async function duringRequest(page, path, start, check) {
  const url='**/api/organizer/'+path;
  let release;
  const gate=new Promise(resolve=>{release=resolve});
  await page.route(url,async route=>{await gate;await route.continue()},{times:1});
  try {
    const [request]=await Promise.all([page.waitForRequest(url),start()]);
    await check(request);
  } finally {release()}
}

async function stopFirstRun(page,matchCleared) {
  const panel=page.locator('#matchWorkspace > .match-intake');
  const attempts=[];
  function observe(request) {
    const action=new URL(request.url()).pathname.split('/').pop();
    if(['prepare-matches','cancel-matching','auto_sets'].includes(action))attempts.push(action);
  }
  page.on('request',observe);
  async function reopen() {
    await page.waitForFunction(()=>!busy&&!data.progress.running);
    assert.equal(await page.evaluate(()=>data.sets.length),0);
    assert.equal(await panel.count(),0);
    assert.equal(await page.locator('[data-match-stop]:visible').count(),0);
    assert.equal(await page.locator('[data-match-stop]',{hasText:'Stop'}).count(),0);
    await page.locator('#openDownloads').click();
    await matchCleared.waitFor();
  }
  // Exiting while the real indexer finishes must not continue to matching.
  await duringRequest(page,'progress',()=>matchCleared.click(),async()=>{
    await panel.getByRole('button',{name:'Back to Workbench'}).click();
  });
  await reopen();
  assert.deepEqual(attempts,[]);
  const desktop=page.viewportSize();
  const stopped=new Set();
  for(const keyboard of [false,true]){
    if(keyboard)await page.setViewportSize({width:390,height:844});
    let prepared,other;
    await page.route('**/api/organizer/prepare-matches',async route=>{
      const response=await route.fetch();
      prepared=await response.json();
      other=await (await route.fetch()).json(); // A second client watches this same job.
      await route.fulfill({response,json:{...prepared,running:true}});
    },{times:1});
    await duringRequest(page,'match-progress?*',()=>matchCleared.click(),async poll=>{
      const token=new URL(poll.url()).searchParams.get('token_id');
      assert.ok(token&&!stopped.has(token));
      assert.equal(prepared.token,token);
      assert.equal(other.token,token);
      const stop=panel.getByRole('button',{name:'Stop',exact:true});
      assert.ok(await stop.isVisible());
      assert.ok(await page.evaluate(()=>busy&&!matchWorkspace.center.inert&&matchWorkspace.queue.inert&&matchWorkspace.right.inert));
      const cancelled=page.waitForResponse('**/api/organizer/cancel-matching');
      if(keyboard){
        await stop.focus();
        assert.ok(await stop.evaluate(b=>document.activeElement===b));
        await page.keyboard.press('Enter');
      }else await stop.click();
      const response=await cancelled;
      assert.equal(response.request().postDataJSON().match_token,token);
      assert.equal((await response.json()).phase,'Matching stopped');
      stopped.add(token);
    });
    if(keyboard)await page.setViewportSize(desktop);
    await reopen();
    assert.deepEqual(attempts.splice(0),['prepare-matches','cancel-matching']);
  }
  page.off('request',observe);
  return stopped;
}

(async () => {
  const fixture = spawn(process.env.WORKBENCH_PYTHON || 'python3',
    ['-B','duplicate-review/tests/serve_organizer.py','--download-preview','--auto-download','--auto-repost','--fresh-matching'], {stdio:['pipe','pipe','inherit']});
  let browser;
  try {
    const lines = createInterface({input:fixture.stdout});
    const info = JSON.parse((await Promise.race([once(lines,'line'), once(fixture,'exit').then(() => {throw Error('Fixture stopped');})]))[0]);
    browser = await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true,args:['--disable-gpu']});
    const page = await browser.newPage({viewport:{width:1500,height:950}});
    const errors = [];
    page.on('pageerror',error => errors.push(error.message));
    await page.goto(info.url);
    await page.waitForFunction(() => typeof data !== 'undefined' && data?.job);
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    await page.getByLabel('Auto-download link').fill('https://x.com/Example/media');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    const saved=page.getByRole('group',{name:'Saved sources'});
    const x=saved.getByRole('checkbox',{name:'X · example'});
    const instagram=saved.getByRole('checkbox',{name:'Instagram · example'});
    await x.waitFor();
    await page.getByLabel('Auto-download link').fill('https://www.instagram.com/example/');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    await instagram.waitFor();
    await page.getByLabel('Auto-download link').fill('https://www.famousboard.com/threads/123-Third');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    const third=saved.getByRole('checkbox',{name:/FamousBoard/});
    await third.waitFor();
    const all=saved.getByRole('checkbox',{name:'All sources'});
    await all.uncheck();
    assert.ok(await page.getByRole('button',{name:'Download new',exact:true}).isDisabled());
    await x.check();
    const scan=page.getByLabel('How far to check');
    assert.equal(await scan.inputValue(),'auto');
    await scan.selectOption('full');
    await page.getByLabel('Media to download').selectOption('both');
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.getByText('2 checked · 1 new',{exact:true}).waitFor();
    await scan.waitFor();
    assert.equal(await scan.inputValue(),'auto');
    await page.locator('.ad-source').getByText(/Full scan/).waitFor();
    const recheck=page.getByRole('button',{name:'Recheck saved photos',exact:true});
    await recheck.click();
    await page.getByText(/Duplicate check · Complete/).waitFor();
    await recheck.waitFor();
    const groups=page.getByRole('button',{name:'Open in Groups',exact:true});
    const matchCleared=page.getByRole('button',{name:'Auto-match cleared photos',exact:true});
    await matchCleared.waitFor();
    assert.equal(await page.evaluate(()=>data.sets.length),0);
    const stopped=await stopFirstRun(page,matchCleared);
    const retry=page.waitForResponse('**/api/organizer/prepare-matches');
    const commit=page.waitForRequest('**/api/organizer/auto_sets');
    await duringRequest(page,'match-review',()=>matchCleared.click(),async()=>{
      const {token}=await (await retry).json();
      assert.ok(token&&!stopped.has(token));
      assert.equal((await commit).postDataJSON().match_token,token);
      assert.ok(await page.evaluate(()=>busy&&matchWorkspace.center.inert&&matchWorkspace.queue.inert&&matchWorkspace.right.inert));
    });
    await page.locator('#matchedDialog').waitFor();
    await page.waitForFunction(()=>!busy&&data.sets.length&&data.match_analyzed===data.match_stills);
    assert.ok(await page.evaluate(()=>!matchWorkspace.center.inert&&!matchWorkspace.queue.inert&&!matchWorkspace.right.inert));
    assert.equal(await page.locator('.match-intake, [data-match-stop]:visible').count(),0);
    assert.equal(await page.locator('[data-match-stop]',{hasText:'Stop'}).count(),0);
    assert.equal(await page.evaluate(()=>data.sets.some(s=>s.auto_reviewed?.length)),false);
    await page.locator('#postsTab').click();
    await page.locator('#openDownloads').click();
    await groups.click();
    const source=page.locator('#sourceFilter');
    await page.waitForFunction(()=>document.querySelector('#sourceFilter').value==='batch:1'&&currentId==='twitter:123456'&&!busy);
    assert.deepEqual(await source.locator('option').allTextContents(),['All sources','Auto downloads','Instagram posts','X posts','Picazor','TWPornStars','Forum posts','Auto-download batch #1','Auto-download batch #1 + existing photos']);
    assert.equal(await page.locator('#order').inputValue(),'original');
    assert.equal(await page.locator('#postList .post').count(),1);
    await page.waitForFunction(()=>document.querySelector('#grid .card img')?.naturalWidth>0);
    assert.ok(await page.locator('#autoSets').isVisible());
    const photo=await page.locator('#grid .card').first().getAttribute('data-id');
    await source.selectOption('mixed:1');
    await page.waitForFunction(()=>!busy&&view.total===1);
    assert.equal(await page.locator('#postList .post').count(),1);
    await source.selectOption('twitter');
    await page.waitForFunction(()=>!busy&&filtered().length===2&&filtered().every(p=>p.kind==='twitter'));
    await page.getByRole('button',{name:/X \/ 123457/}).click();
    await page.waitForFunction(()=>currentId==='twitter:123457'&&!busy);
    assert.equal(await page.locator('#grid .card').first().getAttribute('data-id'),photo);
    await source.selectOption('batch:1');
    await page.waitForFunction(()=>currentId==='twitter:123456'&&!busy);

    assert.equal(await page.getByText(/to review$/).filter({hasText:/Downloads/}).count(),0);
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    await instagram.check();
    assert.equal(await third.isChecked(),false);
    assert.equal(await all.evaluate(c=>c.indeterminate),true);
    await page.getByLabel('Media to download').selectOption('photos');
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.waitForFunction(()=>document.querySelectorAll('.ad-source').length===2);
    await page.waitForFunction(()=>document.querySelectorAll('.ad-source [data-state=Finished]').length===2);
    assert.equal(await page.locator('.ad-box .dl-metric b').nth(1).textContent(),'0');
    await page.reload();
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    await third.waitFor();
    assert.ok(await x.isChecked() && await instagram.isChecked() && !await third.isChecked());
    await all.check();
    assert.ok(await third.isChecked());
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.getByRole('button',{name:'Review duplicates (1)',exact:true}).waitFor();
    assert.equal(await matchCleared.isVisible(),false);
    await page.locator('dialog.downloads[open]').getByRole('button',{name:'Close',exact:true}).click();
    await source.selectOption('all');
    await page.locator('#filter').selectOption('all');
    await page.locator('#postList .post').filter({hasText:'in duplicate review'}).first().click();
    const held=page.locator('#grid img[alt*="awaiting duplicate review"]').first();
    await held.waitFor();
    await held.evaluate(img=>img.decode());
    await page.locator('#position').getByRole('button',{name:'Review duplicates'}).click();
    const pairs=page.getByRole('dialog',{name:'Auto-download duplicates',exact:true});
    const review=pairs.frameLocator('iframe');
    await review.locator('#grid .card img').nth(1).waitFor({timeout:10000});
    assert.equal(await review.locator('#groupList .group-button').count(),1);
    assert.equal(await review.locator('#grid .card').count(),2);
    assert.ok(await review.locator('#grid img').evaluateAll(images=>Promise.all(images.map(i=>i.decode())).then(()=>images.every(i=>i.naturalWidth>0))));
    for(const id of ['moveSelected','quarantineGroup','undo','finishGroup','clearSelection','history','autoPixels','previewVerified'])
      assert.equal(await review.locator('#'+id).isVisible(),true,id);
    assert.equal(await review.locator('#undo').isDisabled(),true);
    assert.equal(await review.locator('#grid input:disabled').count(),1);
    await review.getByRole('button',{name:'Compare large'}).click();
    await review.getByLabel('Zoom both previews').selectOption('150');
    assert.equal(await review.locator('#leftImage').evaluate(el=>el.src.includes('/auto-file?')),true);
    await review.locator('#closeCompare').click();
    await review.getByRole('button',{name:'Back to Downloads'}).click();
    await pairs.waitFor({state:'detached'});
    await page.getByRole('button',{name:/^Downloads(?:…| ·)/}).click();
    await page.getByRole('button',{name:'Review duplicates (1)',exact:true}).click();
    assert.equal(await page.getByText('Move to Posts',{exact:true}).count(),0);
    await review.getByRole('button',{name:'Different photos'}).click();
    await review.getByText('No pending groups',{exact:true}).waitFor();
    await review.locator('#undo').click();
    await review.locator('#grid .card').nth(1).waitFor();
    await review.getByRole('button',{name:'Different photos'}).click();
    await review.getByText('No pending groups',{exact:true}).waitFor();
    await review.getByRole('button',{name:'Back to Downloads'}).click();
    await pairs.waitFor({state:'detached'});
    await matchCleared.waitFor();
    await groups.click();
    await page.waitForFunction(()=>document.querySelector('#sourceFilter').value==='batch:2'&&currentId==='forum:famousboard:99999'&&!busy);
    assert.equal(await page.locator('#postList .post').count(),1);
    await source.selectOption('forum');
    await page.waitForFunction(()=>!busy);
    assert.ok((await page.locator('#postList').innerText()).includes('FamousBoard'));
    await source.selectOption('batch:1');
    await page.waitForFunction(()=>currentId==='twitter:123456'&&!busy);
    assert.equal(await page.locator('#postList .post').count(),1);
    await page.evaluate(()=>saveSession());
    await page.reload();
    await page.waitForFunction(()=>document.querySelector('#sourceFilter')?.value==='batch:1'&&currentId==='twitter:123456');

    assert.deepEqual(errors,[]);
    await page.route('**/api/organizer/download-status',async route=>{
      const response=await route.fetch(),state=await response.json();
      const row=state.auto.batch.rows[0];
      Object.assign(row,{phase:'Stopped',detail:'Source verification did not complete.'});
      Object.assign(state.auto.batch,{running:false,screen:'Complete'});
      await route.fulfill({json:state});
    });
    await page.getByRole('button',{name:/^Downloads/}).first().click();
    await page.getByText('Auto-download · Incomplete',{exact:true}).waitFor();
    await page.getByText('Manage sources',{exact:true}).click();
    await page.getByText(/0 exact repeats across sources/).first().waitFor();
    await page.getByLabel('Auto-download link').fill('https://example.org/unsupported');
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.getByText(/This link is still unsaved/).waitFor();
    await page.getByRole('button',{name:'Retry affected sources'}).waitFor();
    console.log('Auto-download source persistence, repeat, duplicate gate, first-run Back, pointer and keyboard Stop, retry, numbered Groups, filters and reload passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
