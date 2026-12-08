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
    await page.getByLabel('Auto-download link').fill('https://x.com/Example/media');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    const saved=page.getByLabel('Saved sources');
    await page.waitForFunction(()=>document.querySelector('select[aria-label="Saved sources"]')?.options.length===2);
    await page.getByLabel('Auto-download link').fill('https://www.instagram.com/example/');
    await page.getByRole('button',{name:'Save source',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('select[aria-label="Saved sources"]')?.options.length===3);
    await saved.selectOption('https://x.com/example');
    await page.getByLabel('Media to download').selectOption('both');
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.getByText('1 checked · 1 new',{exact:true}).waitFor();
    const inboxButton=page.getByRole('button',{name:'Auto-download review (1)'});
    await inboxButton.click();
    const inbox=page.getByRole('dialog',{name:'Auto-download review',exact:true});
    await page.waitForFunction(()=>document.querySelector('.ad-grid img')?.naturalWidth>0);
    await inbox.getByRole('button',{name:'Select page'}).click();
    await inbox.getByRole('button',{name:'Skip',exact:true}).click();
    await inbox.getByText(/No files pending/).waitFor();
    await inbox.getByRole('button',{name:'View skipped'}).click();
    await inbox.getByRole('checkbox').check();
    await inbox.getByRole('button',{name:'Restore to review'}).click();
    await inbox.getByText(/No files skipped/).waitFor();
    await inbox.getByRole('button',{name:'Back to pending'}).click();
    await inbox.getByRole('checkbox').check();
    await inbox.getByRole('button',{name:'Move to Posts (1)'}).click();
    await inbox.getByText(/No files pending/).waitFor();
    await inbox.getByRole('button',{name:'Close'}).click();
    await page.getByRole('button',{name:'Auto-download review (0)'}).waitFor();
    await saved.selectOption('all');
    await page.getByLabel('Media to download').selectOption('photos');
    await page.getByRole('button',{name:'Download new',exact:true}).click();
    await page.waitForFunction(()=>document.querySelectorAll('.ad-source').length===2);
    await page.waitForFunction(()=>document.querySelectorAll('.ad-source [data-state=Finished]').length===2);
    assert.equal(await page.locator('.ad-box .dl-metric b').nth(1).textContent(),'0');
    await page.reload();
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('select[aria-label="Saved sources"]')?.options.length===3);
    assert.deepEqual(errors,[]);
    console.log('Auto-download source persistence, one/all, repeat, preview, skip, restore, accept passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
