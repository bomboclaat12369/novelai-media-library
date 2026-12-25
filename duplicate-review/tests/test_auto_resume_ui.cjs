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
    assert.equal(await page.getByRole('button',{name:'Resume',exact:true}).count(),0);
    assert.equal(await page.getByText(/Interrupted/).count(),0);
    await page.getByRole('button',{name:'Pause',exact:true}).click();
    const resume=page.getByRole('button',{name:'Resume',exact:true});
    await resume.waitFor();
    await page.reload();
    await page.waitForFunction(() => typeof data !== 'undefined' && data?.job);
    await page.getByRole('button',{name:/^Downloads/}).first().click();
    await resume.click();
    await page.locator('.ad-source').getByText('Finished',{exact:true}).waitFor({timeout:12000});
    assert.equal(await meter.getAttribute('value'),'100');
    await page.getByText(/25 posts checked .*25 videos/).waitFor({timeout:3000});
    assert.deepEqual(errors,[]);
    console.log('Per-source estimate, Pause, reload, Resume and completed media counts passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
