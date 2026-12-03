const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {once} = require('node:events');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + '/playwright');

(async () => {
  const fixture = spawn(process.env.WORKBENCH_PYTHON || 'python3',
    ['-B','duplicate-review/tests/serve_organizer.py','--download-preview'], {stdio:['pipe','pipe','inherit']});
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
    if(info.held_video) {
      await page.getByRole('button',{name:'Review older videos…'}).click();
      const old=page.getByRole('dialog',{name:'Review older videos',exact:true});
      await old.getByText('Scan this collection’s folders to check existing videos for missing audio.').waitFor();
      await old.getByRole('button',{name:'Scan collection folders'}).click();
      const older=old.getByRole('checkbox',{name:'old recording.mp4'});
      await older.waitFor();
      await old.locator('video').first().evaluate(v=>v.load());
      await page.waitForFunction(()=>document.querySelector('dialog[open] video')?.videoWidth===64);
      await older.check();
      await old.getByRole('button',{name:'Accept selected as silent'}).click();
      await older.waitFor({state:'hidden'});
      await old.getByRole('button',{name:'Close'}).click();
      const open=page.getByRole('button',{name:/Review videos without audio/});
      await open.click();
      const held=page.getByRole('dialog',{name:'Review videos without audio'});
      const check=held.getByRole('checkbox',{name:'Silent clip.mp4'});
      await check.waitFor();
      assert.equal(await check.isChecked(),false);
      const url=await held.locator('video').getAttribute('src');
      const response=await page.request.get(new URL(url,info.url).href,{headers:{Range:'bytes=0-15'}});
      assert.equal(response.status(),206);
      assert.equal((await response.body()).length,16);
      await held.locator('video').evaluate(video=>{video.load();});
      await page.waitForFunction(()=>document.querySelector('dialog[open] video')?.videoWidth===64);
      await check.check();
      await held.getByRole('button',{name:'Accept selected as silent'}).click();
      await held.getByText('All videos reviewed.').waitFor();
      await held.getByRole('button',{name:'Close'}).click();
      await open.waitFor({state:'hidden'});
    }
    await page.getByText('Download archive',{exact:true}).click();
    await page.getByLabel('Gallery-dl archives').fill(info.archive);
    await page.getByRole('button',{name:'Preview archive',exact:true}).click();
    await page.getByText('goonboxMissing',{exact:true}).waitFor();
    await page.getByLabel('Archive evidence').selectOption('located');
    await page.getByText('goonboxLocal',{exact:true}).waitFor();
    await page.getByLabel('Archive evidence').selectOption('ambiguous');
    await page.getByText('imagepondholiday',{exact:true}).waitFor();
    await page.getByText(/Possible file .*Holiday_aBcd345Z/).waitFor();
    await page.getByRole('button',{name:'Review matches by post'}).click();
    const review = page.getByRole('dialog',{name:'Review matches by post'});
    await review.getByRole('checkbox',{name:'Confirm imagepondscene'}).uncheck();
    await page.waitForFunction(()=>[...document.querySelectorAll('dialog[aria-label] img')].some(i=>i.naturalWidth>0));
    await review.getByRole('button',{name:'Confirm 1 match',exact:true}).click();
    await review.getByRole('checkbox',{name:'Confirm imagepondwave'}).waitFor();
    await review.getByRole('button',{name:'Confirm 1 match',exact:true}).click();
    await review.waitFor({state:'hidden'});
    await page.getByRole('button',{name:'Preview archive',exact:true}).click();
    await page.getByText('goonboxMissing',{exact:true}).waitFor();
    await page.getByLabel('Archive evidence').selectOption('located');
    await page.getByText(/Confirmed in post review .*Holiday_aBcd345Z/).waitFor();
    await page.getByLabel('Archive evidence').selectOption('ambiguous');
    await page.getByText('imagepondscene',{exact:true}).waitFor();
    if (!await page.getByLabel('Forum post or thread URL').isVisible())
      await page.getByText('Download from a source',{exact:true}).click();
    await page.getByText('New image 0',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Next results'}).click();
    await page.getByText('New image 41',{exact:true}).waitFor();
    await page.getByLabel('Source preview results').selectOption('known');
    await page.getByText('Known image',{exact:true}).waitFor();
    await page.getByLabel('Forum post or thread URL').fill('https://example.invalid/');
    await page.getByRole('button',{name:'Preview source changes',exact:true}).click();
    await page.getByText('Choose a forum post, forum thread or Instagram profile to preview.').waitFor();
    await page.getByRole('button',{name:'Test one post'}).click();
    await page.getByText('Paste an https://forums.socialmediagirls.com post or thread link.').waitFor();
    await page.getByRole('button',{name:'Download thread',exact:true}).click();
    await page.getByText('Paste the forum thread link to index its posts.').waitFor();
    await page.getByLabel('Forum post or thread URL').fill('https://www.instagram.com/mikaylademaiter/?hl=en');
    await page.getByRole('button',{name:'Test post and reel',exact:true}).waitFor();
    await page.getByRole('button',{name:'Download posts and reels',exact:true}).waitFor();
    let additionalScans=0;
    page.on('request',req=>{if (req.url().endsWith('/download-preview')) additionalScans++;});
    await page.getByLabel('Forum post or thread URL').fill('https://forums.socialmediagirls.com/posts/2640712/');
    await page.getByRole('button',{name:'Preview source changes',exact:true}).click();
    await page.getByLabel('Source preview results').selectOption('known');
    await page.getByText(/Matched by post and filename \(\.jpeg and \.jpg\)/).first().waitFor();
    await page.getByText('Beach_8Za2tHfR.jpeg',{exact:true}).waitFor();
    await page.getByLabel('Forum post or thread URL').fill('https://forums.socialmediagirls.com/posts/2640710/');
    await page.getByRole('button',{name:'Preview source changes',exact:true}).click();
    const linked=page.getByRole('button',{name:'Review matching posts',exact:true});
    await linked.click();
    assert.deepEqual(await review.getByLabel('Post to review').locator('option').allTextContents(),['Post 2640710 · 2 to review']);
    await review.getByRole('checkbox',{name:'Confirm pixhost315'}).uncheck();
    await review.getByRole('button',{name:'Confirm 1 match',exact:true}).click();
    await review.waitFor({state:'hidden'});
    await page.getByText(/1 already accounted for · 1 needs review/).waitFor();
    await linked.click();
    await review.getByRole('checkbox',{name:'Confirm pixhost315'}).waitFor();
    assert.equal(await review.getByRole('checkbox').count(),1);
    await review.getByRole('button',{name:'Confirm 1 match',exact:true}).click();
    await linked.waitFor({state:'hidden'});
    await page.getByText(/2 already accounted for · 0 needs review/).waitFor();
    assert.equal(additionalScans,0);
    await page.getByLabel('Forum post or thread URL').fill('https://forums.socialmediagirls.com/posts/2640711/');
    await page.getByRole('button',{name:'Preview source changes',exact:true}).click();
    await page.getByText(/Source preview · .*2640711/).waitFor();
    await page.getByLabel('Source preview results').selectOption('recovery');
    await page.getByRole('checkbox',{name:'Recover Lost one.png'}).check();
    await page.getByRole('button',{name:'Recover selected files'}).click();
    await page.getByText(/1 already accounted for · 1 needs review/).waitFor();
    assert.equal(await page.getByRole('checkbox',{name:'Recover Lost one.png'}).count(),0);
    await page.getByRole('checkbox',{name:'Recover Lost two.png'}).waitFor();
    await page.getByRole('checkbox',{name:'Recover Lost two.png'}).check();
    await page.getByRole('button',{name:'Don’t recover selected'}).click();
    await page.getByText(/2 already accounted for · 0 needs review/).waitFor();
    await page.getByRole('button',{name:'Excluded from recovery (1)',exact:true}).click();
    const excluded=page.getByRole('dialog',{name:'Excluded from recovery'});
    await excluded.getByText('Lost two.png').waitFor();
    await excluded.getByRole('button',{name:'Restore to review'}).click();
    await excluded.getByText(/0 excluded/).waitFor();
    await excluded.getByRole('button',{name:'Close'}).click();
    await page.getByRole('checkbox',{name:'Recover Lost two.png'}).waitFor();
    await page.getByRole('dialog').getByRole('button',{name:'Close',exact:true}).click();
    // Open an active collection the same way a user returning to a long job would.
    const active={running:true, can_pause:true, message:'Downloading thread…', imagepond_wait:38,
      intake_counts:{complete:12},threads:[{url:'https://forums.socialmediagirls.com/threads/fixture.123/',
        local_matches:2,album_local_matches:7,
        images:{found:20,remaining:9,saved:8,attention:2,skipped:1,pending_sources:3},
        page:4,next_page:5,phase:'running',posts:60,checked:8,failed:47,current_post:{id:'456',position:1,links_left:2,records:0}}],
      attempts:[{post:'https://forums.socialmediagirls.com/posts/123/',count:1,counts:{failed:1},
        outcomes:[{position:1,status:'failed',key:'fixture123',error:'Media host: HTTP 404'}]}]};
    let paused=true;
    const starts=[];
    await page.route('**/api/organizer/download-status',r=>r.fulfill({json:paused?
      {...active,running:false,can_pause:false,threads:[{...active.threads[0],phase:'paused',resume_archives:[info.archive]}]}:active}));
    await page.route('**/api/organizer/download-thread',r=>{
      starts.push(r.request().postDataJSON());
      paused=false;
      return r.fulfill({json:active});
    });
    await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('download-archives-')).forEach(k=>localStorage.removeItem(k)));
    await page.reload();
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    const panel=page.locator('.dl-hero');
    const scansBeforeResume=additionalScans;
    await panel.getByRole('button',{name:'Resume thread',exact:true}).click();
    await panel.getByRole('button',{name:'Pause download',exact:true}).waitFor();
    assert.equal(additionalScans,scansBeforeResume+1);
    assert.equal(starts.length,1);
    assert.equal(starts[0].url,active.threads[0].url);
    assert.deepEqual(starts[0].archives,[info.archive]);
    assert.equal(starts[0].no_archive,false);
    await panel.getByText(/20 identified images · 55 of 60 discovered posts processed · 2 links matched locally · 7 album files matched locally · 3 source links to check/).waitFor();
    const remaining = panel.locator('.dl-metric').filter({hasText:'Images remaining'}).locator('b');
    assert.equal(await remaining.textContent(),'9');
    await panel.getByText('Post #456 · Checking link #1 · 2 links left in this post · 0 media items recorded').waitFor();
    active.threads[0].images.remaining = 8;
    active.threads[0].images.saved = 9;
    active.threads[0].current_post = {id:'456',position:2,links_left:1,records:1};
    await panel.getByText('Post #456 · Checking link #2 · 1 link left in this post · 1 media item recorded').waitFor();
    await panel.getByText(/12 files saved/).waitFor();
    await panel.getByText(/38s/).waitFor();
    assert.equal(await panel.locator('progress').evaluate(p=>p.value/p.max),12/20);
    assert.equal(await remaining.textContent(),'8');
    await panel.getByRole('button',{name:'Pause download'}).waitFor();
    await page.getByText('Download failure report',{exact:true}).click();
    await page.getByText(/The older record has no further detail/).waitFor();
    await page.getByLabel('Failure reason').selectOption('unavailable');
    await page.getByText('fixture-missing',{exact:true}).waitFor();
    await page.getByText(/Post 300 · Position 2/).waitFor();
    await page.getByText('Download failure report',{exact:true}).click();
    await page.setViewportSize({width:390,height:780});
    assert.ok(await page.locator('dialog.downloads').evaluate(d=>d.scrollWidth<=d.clientWidth+1));
    await page.getByText('Recent activity and errors',{exact:true}).click();
    await page.getByText('Post 123',{exact:true}).click();
    await page.getByText(/Position 1 .*fixture123/).waitFor();
    if(process.env.WORKBENCH_DOWNLOAD_SCREENSHOT){
      await page.setViewportSize({width:1060,height:880});
      await page.getByText('Recent activity and errors',{exact:true}).click();
      await page.locator('dialog.downloads').evaluate(d=>{
        for(const section of d.querySelectorAll('.dl-fold'))section.open=false;
        d.scrollTop=0;
      });
      await page.locator('dialog.downloads').screenshot({path:process.env.WORKBENCH_DOWNLOAD_SCREENSHOT});
    }
    await page.getByRole('button',{name:'Review downloaded copies…'}).click();
    await page.waitForURL(url => url.pathname === '/');
    assert.deepEqual(errors,[]);
    console.log('Workbench browser preview, filters, source validation and return to collection passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
