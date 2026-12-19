const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const path = require('node:path');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

async function review(browser, width) {
  const server = spawn(process.env.NAI_PYTHON || 'python3',
    ['duplicate-review/tests/serve_organizer.py','--likely-sets','--likely-additions'],
    {stdio:['ignore','pipe','inherit']});
  let context;
  try {
    const [line] = await Promise.race([
      once(createInterface({input:server.stdout}),'line'),
      once(server,'exit').then(([code])=>{throw Error('Fixture exited: '+code)})
    ]);
    const {url, extras, gap} = JSON.parse(line);
    context = await browser.newContext({viewport:{width,height:width<600?844:820},hasTouch:width<600});
    const page = await context.newPage(), errors = [];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(url);
    const idle = ()=>page.waitForFunction(()=>data?.job && !busy);
    await idle();
    if(width<600)await page.getByRole('button',{name:'Browse posts & Sets',exact:true}).click();
    await page.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
    await page.getByRole('heading',{name:'Additions for my Sets',exact:true}).waitFor();
    await idle();
    if(width<600)await page.getByRole('button',{name:'Groups',exact:true}).click();
    const range=page.getByRole('combobox',{name:'Suggestion range'});
    assert.equal(await range.inputValue(),'started');
    await range.selectOption('closest');
    // The previous list stays mounted while the new suggestions are loading.
    await idle();
    const dialog = page.locator('#likelyGroups'), nav = dialog.getByRole('navigation');
    const side = dialog.getByRole('region',{name:'Possible additions',includeHidden:true});
    const core = dialog.locator('.likely-suggestions input[type=checkbox]');
    const extra = i=>side.locator('input[value="'+i+'"]');
    const primary = dialog.locator('.likely-footer .primary');
    await core.first().waitFor({state:'attached'});
    while (!await extra(extras[0]).count()) {
      assert(await dialog.getByRole('button',{name:'Next group'}).isEnabled());
      await dialog.getByRole('button',{name:'Next group'}).click();await idle();
    }
    const initial = await core.evaluateAll(c=>c.filter(x=>x.checked).map(x=>x.value));
    const name = dialog.getByRole('textbox',{name:'New Set name'});
    await name.fill('Studio selection');
    assert.equal(await extra(extras[0]).isChecked(),false);
    await nav.getByRole('button',{name:/Possible additions/}).click();
    assert(await side.isVisible());
    assert.equal(await primary.textContent(),'Approve group ('+initial.length+')');
    assert(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1));
    await extra(extras[0]).locator('xpath=ancestor::div[contains(@class,"likely-strip")][1]')
      .getByRole('button',{name:/Select 3 from/}).click();
    await extra(extras[2]).uncheck();
    const section = side.locator('.likely-tools').filter({has:page.getByRole('heading',{name:'Studio repost'})});
    await section.getByRole('button',{name:'View post'}).click();
    const located = dialog.locator('.likely-post-browser .located input');
    await located.waitFor();assert.equal(await located.inputValue(),gap);await located.check();
    await nav.getByRole('button',{name:/Possible additions/}).click();
    assert(await extra(gap).isChecked());
    if(process.env.LIKELY_SCREENSHOTS){
      await side.locator('img').first().evaluate(img=>img.decode());
      await page.screenshot({path:path.join(process.env.LIKELY_SCREENSHOTS,width+'-additions.png')});
    }
    await nav.getByRole('button',{name:/^Group \(/}).click();
    assert.equal(await name.inputValue(),'Studio selection');
    const expected = [...initial, extras[0], extras[1], gap];
    assert.equal(await primary.textContent(),'Approve selected ('+expected.length+')');
    await primary.click();await idle();
    const members = await page.evaluate(()=>data.sets.find(g=>g.name==='Studio Selection').members);
    assert.deepEqual(new Set(members),new Set(expected));
    const undo = dialog.getByRole('button',{name:'Undo last review'});
    if(!await undo.isVisible())await dialog.getByRole('button',{name:'More actions'}).click();
    await undo.click();await idle();
    assert(!(await page.evaluate(()=>data.sets.some(g=>g.name==='Studio Selection'))));
    assert.deepEqual(errors,[]);
    console.log(width+'px: checked a run, omitted one, added a photo in a second post, approved exact members, undid the Set.');
  } finally {
    if(context)await context.close();
    server.kill();
  }
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  try {await review(browser,1280);await review(browser,390)} finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
