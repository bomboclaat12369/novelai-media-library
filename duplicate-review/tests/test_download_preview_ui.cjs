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
    await page.getByRole('dialog').getByRole('button',{name:'Close',exact:true}).click();
    await page.getByRole('button',{name:'Downloads…',exact:true}).click();
    await page.getByRole('button',{name:'Review downloaded copies…'}).click();
    await page.waitForURL(url => url.pathname === '/');
    assert.deepEqual(errors,[]);
    console.log('Workbench browser preview, filters, source validation and return to collection passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
