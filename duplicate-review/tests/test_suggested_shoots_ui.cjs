const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
  const server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--likely-sets'],{stdio:['ignore','pipe','inherit']});
  let browser;
  try{
    const lines=createInterface({input:server.stdout});
    const info=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(server,'exit').then(([code])=>{throw Error('Server exit '+code)})]));
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    const page=await browser.newPage({viewport:{width:1280,height:820}});
    page.setDefaultTimeout(8000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(info.url);
    await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
    await page.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
    await page.getByRole('heading',{name:'Additions for my Sets',exact:true}).waitFor();
    const picker=page.getByRole('combobox',{name:'Suggestion range'});
    await picker.selectOption('shoots');
    const dialog=page.getByRole('region',{name:'Suggested shoots'});
    const approve=dialog.getByRole('button',{name:/^Approve group/});
    await page.waitForFunction(()=>!busy&&document.querySelector('select[aria-label="Suggestion range"]')?.disabled===false);
    await approve.waitFor();
    await dialog.locator('[data-pane="group"]').waitFor();
    const original=await page.evaluate(()=>data.sets.length);
    // The first group has two unavailable matches. Group 2 has another
    // complete unassigned group in the same outfit.
    await page.locator('#matchQueue .match-queue-row').nth(1).click();
    const checkGroup=page.locator('#matchRelated').getByRole('button',{name:/^Check all \d+$/}).first();
    await checkGroup.waitFor();
    const count=Number((await checkGroup.textContent()).split(' ').pop());
    const initial=await dialog.locator('.likely-suggestions input:checked').count();
    await checkGroup.click();
    await dialog.getByRole('button',{name:'Checked ('+(initial+count)+')',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>data.sets.length),original);
    await dialog.getByRole('button',{name:/^Approve /}).first().click();
    await page.waitForFunction(n=>data.sets.length===n+1&&!busy,original);
    assert(await page.evaluate(n=>data.sets.some(s=>s.members.length===n),initial+count));
    await dialog.getByRole('button',{name:'Undo last review'}).click();
    await page.waitForFunction(n=>data.sets.length===n&&!busy,original);
    await approve.click();
    await page.waitForFunction(n=>data.sets.length===n+1&&!busy,original);
    await dialog.getByRole('button',{name:'Undo last review'}).click();
    await page.waitForFunction(n=>data.sets.length===n&&!busy,original);
    await approve.waitFor();
    await page.setViewportSize({width:390,height:844});
    assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await dialog.getByRole('button',{name:'Groups',exact:true}).click();
    await picker.selectOption('closest');
    await page.getByRole('heading',{name:'Likely groups across posts'}).waitFor();
    // Exercise the flagged variant of the same disposable group.
    const fresh=await browser.newPage({viewport:{width:1280,height:820}});
    fresh.setDefaultTimeout(8000);
    fresh.on('pageerror',e=>errors.push(e.message));
    await fresh.route('**/likely-groups',async route=>{
      if(route.request().postDataJSON().breadth!=='shoots')return route.continue();
      const response=await route.fetch();
      const json=await response.json();
      await route.fulfill({response,json:{...json,check_individually:true}});
    });
    await fresh.goto(info.url);
    await fresh.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
    await fresh.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
    await fresh.getByRole('heading',{name:'Additions for my Sets',exact:true}).waitFor();
    await fresh.waitForFunction(()=>!busy&&document.querySelector('select[aria-label="Suggestion range"]')?.disabled===false);
    await fresh.getByRole('combobox',{name:'Suggestion range'}).selectOption('shoots');
    const flagged=fresh.getByRole('region',{name:'Suggested shoots'});
    await flagged.getByText(/^Possible mixed shoots/).waitFor();
    await fresh.setViewportSize({width:390,height:844});
    assert(await flagged.getByRole('button',{name:'Approve selected (0)',exact:true}).isDisabled());
    await flagged.getByRole('button',{name:'Select suggested',exact:true}).click();
    assert(await flagged.getByRole('button',{name:/^Approve group/}).isEnabled());
    assert(await flagged.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    assert.deepEqual(errors,[]);
    console.log('Verified suggested shoots, one-click save, Undo, narrow view, Closest and flagged group selection.');
  }finally{if(browser)await browser.close();server.kill()}
})().catch(err=>{console.error(err);process.exitCode=1});
