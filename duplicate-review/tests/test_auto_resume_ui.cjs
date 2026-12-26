const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {once} = require('node:events');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + '/playwright');

(async () => {
  const fixture = spawn(process.env.WORKBENCH_PYTHON || 'python3',
    ['-B','duplicate-review/tests/serve_organizer.py','--download-preview','--auto-download','--separate-downloader'], {stdio:['pipe','pipe','inherit']});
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
    await page.getByLabel('Auto-download link').fill('https://x.com/pausedemo');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    await page.getByRole('checkbox',{name:'X · pausedemo'}).waitFor();
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    const meter=page.locator('.ad-source progress');
    await page.getByText(/9 of ≈25 posts checked/).waitFor({timeout:12000});
    assert.equal(await meter.getAttribute('value'),'36');
    await page.reload();
    await page.getByRole('button',{name:/^↓ X · \d+ checked/}).first().click({timeout:8000});
    await page.getByText('Auto-download · Running',{exact:true}).waitFor({timeout:4000});
    const sourcePhase=page.locator('.ad-source .dl-phase');
    assert.equal(await sourcePhase.innerText(),'Checking');
    assert.equal(await meter.getAttribute('value'),'36');
    assert.equal(await page.getByRole('button',{name:'Resume',exact:true}).count(),0);
    assert.equal(await page.getByText(/Interrupted/).count(),0);
    await page.getByRole('button',{name:'Pause',exact:true}).click();
    const resume=page.getByRole('button',{name:'Resume',exact:true});
    await resume.waitFor();
    await page.reload();
    await page.waitForFunction(() => typeof data !== 'undefined' && data?.job);
    await page.getByRole('button',{name:/^Downloads/}).first().click();
    await resume.waitFor();
    assert.equal(await sourcePhase.innerText(),'Paused');
    await page.getByText(/may recheck the listing.*skips files already saved/).waitFor();
    await resume.click();
    await page.locator('.ad-source').getByText('Finished',{exact:true}).waitFor({timeout:12000});
    assert.equal(await meter.getAttribute('value'),'100');
    await page.getByText(/25 posts checked .*25 videos/).waitFor({timeout:3000});
    // A single forum source is displayed in both panels. Only the automatic worker
    // carries its photos-only setting and duplicate queue through a restart.
    const forum='https://forums.socialmediagirls.com/threads/retry.123/';
    const token='a'.repeat(32),requests=[],saves=[];
    let removed=false;
    function snapshot(){
      const paused=!requests.length;
      const failed=requests.length===1?1:0;
      const source={kind:'SocialMediaGirls',url:forum,archives:[]};
      const row={...source,phase:paused?'Checking':'Needs attention',failed_posts:failed,
        detail:paused?'Reading posts':'2 posts indexed',saved:1,checked:2,known:0,failed:1};
      const thread={url:forum,phase:paused?'interrupted':'finished',page:1,posts:2,checked:1,failed,
        images:{found:2,remaining:0,saved:1,attention:1,skipped:0}};
      if(removed)return {running:false,attempts:[],
        threads:[{...thread,failed:1,auto_mode:'photos',resume_archives:['example.sqlite3']}],
        auto:{sources:saves.length?[source]:[],counts:{},batch:{mode:'both',token:'b'.repeat(32),rows:[]}}};
      return {running:false,attempts:[],threads:[thread,{...thread,url:forum+'other',phase:'paused'}],
        auto:{sources:[source],counts:{pending:1},batch:{token,paused,running:false,
          error:paused?'Interrupted. Select Resume to continue.':'',mode:'photos',rows:[row]}}};
    }
    await page.route('**/api/organizer/download-status',r=>r.fulfill({json:snapshot()}));
    await page.route('**/api/organizer/auto-start',r=>{
      const {job,...request}=r.request().postDataJSON();
      requests.push(request);
      return r.fulfill({json:snapshot()});
    });
    await page.reload();
    await page.locator('#openDownloads').click();
    await resume.waitFor();
    assert.equal(await sourcePhase.innerText(),'Interrupted');
    assert.doesNotMatch(await page.locator('.ad-source').innerText(),/Reading posts|Finding posts|Checking|left in this check/);
    assert.equal(await meter.count(),0);
    await page.getByText(/may recheck the listing.*skips files already saved/).waitFor();
    const manual=page.getByRole('button',{name:'Resume thread',exact:true});
    assert.equal(await manual.count(),1); // Unrelated legacy thread only.
    assert.equal(await page.locator('.dl-hero').getByRole('button',{name:'Resume thread'}).count(),0);
    await resume.click();
    const retry=page.getByRole('button',{name:'Retry affected sources'});
    await retry.waitFor();
    assert.equal(await page.getByRole('button',{name:'Retry failed items'}).count(),0);
    await page.getByLabel('Media to download').selectOption('both');
    await retry.click();
    await page.getByText(/no failed posts to retry/).waitFor();
    assert.equal(await retry.count(),0);
    removed=true;
    await page.route('**/api/organizer/auto-save',r=>{
      const {job,...request}=r.request().postDataJSON();
      saves.push(request);
      return r.fulfill({json:snapshot()});
    });
    await page.reload();
    await page.locator('#openDownloads').click();
    await page.getByRole('button',{name:'Restore source…'}).click();
    assert.equal(await page.getByRole('button',{name:'Retry failed items'}).count(),0);
    assert.equal(await page.getByLabel('Auto-download link').inputValue(),forum);
    assert.equal(await page.getByLabel('Media to download').inputValue(),'photos');
    assert.deepEqual(saves,[]);
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    await page.getByText('Use Auto-download above for this thread.').waitFor();
    assert.deepEqual(saves,[{url:forum,archives:['example.sqlite3']}]);
    assert.deepEqual(requests,[{resume:token},{retry:token}]);
    assert.deepEqual(errors,[]);
    console.log('Per-source estimate, Pause, reload, Resume, forum retry isolation and completed media counts passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
