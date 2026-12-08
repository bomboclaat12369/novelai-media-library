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
    // ApplicationProxy assigns each app a separate origin. Only the Suite
    // shell can frame a Workbench HTTP response, including nested ones.
    const shell='http://127.0.0.1:8764';
    await page.route(shell+'/test-suite',route=>route.fulfill({
      contentType:'text/html',body:'<iframe width="1400" height="900" src="'+info.url+'"></iframe>'
    }));
    await page.route(new URL(info.url).origin+'/**',async route=>{
      if(!route.request().isNavigationRequest())return route.continue();
      const response=await route.fetch();
      const headers=response.headers();
      headers['content-security-policy']=headers['content-security-policy'].replace(/frame-ancestors [^;]+/,'frame-ancestors '+shell);
      await route.fulfill({response,headers});
    });
    await page.goto(shell+'/test-suite');
    const workbench=page.frameLocator('iframe');
    await workbench.getByRole('button',{name:'Downloads…',exact:true}).click();
    const actions=[];
    page.on('request',r=>{if(r.method()==='POST')actions.push(new URL(r.url()).pathname)});
    await workbench.getByLabel('Auto-download link').fill('https://x.com/groupdemo');
    await workbench.getByRole('button',{name:'Save source',exact:true}).click();
    await workbench.getByRole('checkbox',{name:'X · groupdemo'}).waitFor();
    await workbench.getByRole('button',{name:'Download new',exact:true}).click();
    await workbench.getByRole('button',{name:'Review duplicates (4)',exact:true}).click();
    const modal=workbench.getByRole('dialog',{name:'Auto-download duplicates'});
    const review=modal.frameLocator('iframe');
    const cards=review.locator('#grid .card');
    await cards.nth(2).waitFor();
    await cards.first().locator('img').evaluate(image=>image.decode());
    await review.getByRole('button',{name:'Back to Downloads'}).click();
    await modal.waitFor({state:'detached'});
    await workbench.getByRole('button',{name:'Review duplicates (4)',exact:true}).click();
    await cards.nth(2).waitFor();
    assert.equal(await review.locator('#groupList .group-button').count(),2);
    await review.locator('#exactBulk').click();
    await review.locator('#autoInfo').filter({hasText:'0 matching copies'}).waitFor();
    await review.locator('#autoPixels').click();
    await review.locator('#autoInfo').filter({hasText:'0 matching copies'}).waitFor();
    await review.locator('#previewVerified').click();
    await review.locator('#autoInfo').filter({hasText:'matching copies'}).waitFor();
    if(await review.locator('#verifiedDialog').isVisible()){
      await review.locator('#verifiedTargetImage').evaluate(i=>i.decode());
      await review.locator('#closeVerified').click();
    }
    await review.locator('#columns').selectOption('2');
    await review.locator('#sort').selectOption('fewest');
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#next').click();
    await cards.nth(2).waitFor();
    await cards.first().getByRole('button',{name:'Keep',exact:true}).click();
    await review.getByText('Finish group · keep 1, move 2',{exact:true}).waitFor();
    await review.locator('#finishGroup').click();
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#undo').click();
    await cards.nth(2).waitFor();
    await cards.first().getByText('✓ Keep',{exact:true}).waitFor();
    await page.keyboard.press('Control+z');
    await cards.first().getByText('Keep',{exact:true}).waitFor();
    await cards.last().locator('input').check();
    await review.locator('#moveSelected').click();
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#undo').click();
    await cards.nth(2).waitFor();
    await cards.last().getByRole('button',{name:'Different image'}).click();
    await review.locator('#splitGrid img').first().evaluate(i=>i.decode());
    await review.locator('#applySplit').click();
    await review.getByText('2 copies · 1 possible duplicate',{exact:true}).waitFor();
    await review.locator('#compare').click();
    await review.locator('#keepRight').click();
    await review.locator('#groupCount').filter({hasText:/^1$/}).waitFor();
    assert.equal(await review.getByRole('button',{name:/prefer this version/i}).count(),0);
    await cards.first().getByRole('button',{name:'Keep only this',exact:true}).click();
    await review.getByText('No pending groups',{exact:true}).waitFor();
    await review.getByRole('button',{name:'Back to Downloads'}).click();
    await modal.waitFor({state:'detached'});
    await workbench.getByRole('button',{name:'Auto-download review (3)',exact:true}).waitFor();
    await workbench.getByRole('button',{name:'Duplicate history / Undo'}).click();
    await review.locator('#undo').click();
    await cards.nth(1).waitFor();
    await review.locator('#quarantineGroup').click();
    await review.getByText('No pending groups',{exact:true}).waitFor();
    await review.locator('#undo').click();
    await cards.nth(1).waitFor();
    assert.deepEqual(actions.filter(p=>!p.startsWith('/api/organizer/')),[]);
    assert.deepEqual(errors,[]);
    console.log('Grouped Auto-download split, sort, navigation and choice from grid and large comparison passed.');
  } finally {
    if(browser) await browser.close();
    fixture.stdin.end('\n');
  }
})().catch(e => {console.error(e);process.exitCode=1;});
