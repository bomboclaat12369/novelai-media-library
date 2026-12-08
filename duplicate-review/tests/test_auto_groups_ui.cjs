const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {once} = require('node:events');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + '/playwright');

(async () => {
  const fixture = spawn(process.env.WORKBENCH_PYTHON || 'python3',
    ['-B','duplicate-review/tests/serve_organizer.py','--download-preview','--auto-download'], {stdio:['pipe','pipe','inherit']});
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
    const actions=[];
    page.on('request',r=>{if(r.method()==='POST')actions.push(new URL(r.url()).pathname)});
    await page.getByLabel('Auto-download link').fill('https://x.com/groupdemo');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    await page.getByRole('checkbox',{name:'X · groupdemo'}).waitFor();
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.getByRole('button',{name:'Review duplicates (4)',exact:true}).click();
    const modal=page.getByRole('dialog',{name:'Auto-download duplicates'});
    const review=modal.frameLocator('iframe');
    const cards=review.locator('#grid .card');
    await cards.nth(2).waitFor();
    assert.equal(await review.locator('#groupList .group-button').count(),2);
    await review.locator('#columns').selectOption('2');
    await review.locator('#sort').selectOption('fewest');
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#next').click();
    await cards.nth(2).waitFor();
    await cards.last().getByRole('button',{name:'Different image'}).click();
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#compare').click();
    await review.locator('#keepRight').click();
    await review.getByText('1 group to review',{exact:true}).waitFor();
    await cards.first().getByRole('button',{name:'Same photo · prefer this version'}).click();
    await modal.waitFor({state:'detached'});
    await page.getByRole('button',{name:'Auto-download review (3)',exact:true}).waitFor();
    assert.deepEqual(actions.filter(p=>!p.startsWith('/api/organizer/')),[]);
    assert.deepEqual(errors,[]);
    console.log('Grouped Auto-download split, sort, navigation and choice from grid and large comparison passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
