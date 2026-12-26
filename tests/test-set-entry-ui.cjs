// Build the standalone page first. All requests stay inside this fixture.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const read = p => fs.readFileSync(path.resolve(__dirname, '..', p), 'utf8');
const {version} = JSON.parse(read('release-standalone.json'));
const html = read('payload/standalone-'+version+'.html');
const origin = 'http://127.0.0.1:8765';
const errors = [];

async function typeAndClear(page, selector, term) {
  const input = page.locator(selector);
  await input.waitFor();
  assert(await input.evaluate(e => e === e.getRootNode().activeElement), selector+' lost focus');
  await page.keyboard.type(term);
  assert.equal(await input.inputValue(), term);
  const wrapper = page.locator('.naiSearchField').filter({has:input});
  await wrapper.getByRole('button',{name:'Clear search'}).click();
  assert.equal(await input.inputValue(), '');
  await page.keyboard.type(term);
  assert.equal(await input.inputValue(), term);
}

async function exercise(browser, fallback) {
  const ctx = await browser.newContext({viewport:{width:1600,height:960},serviceWorkers:'block'});
  try {
    const page = await ctx.newPage();
    page.setDefaultTimeout(7000);
    page.on('pageerror',e=>errors.push(String(e)));
    page.on('dialog',d=>{errors.push(d.message());return d.dismiss()});
    if (fallback) await page.addInitScript(()=>{Element.prototype.moveBefore=undefined});
    let reads=0, checks=0;
    const media = [0,1].map(i=>({id:'m'+i,character_id:'c',media_type:'image',in_all:true,
      original_name:'fixture'+i+'.jpg',created_at:'2026-01-0'+(i+1),categories:[]}));
    const library = {revision:'first',characters:[{id:'c',name:'Fixture',categories:[]}],media,
      sets:[{id:'s',character_id:'c',kind:'set',name:'Sample',media_ids:['m0'],categories:[],aliases:[]}]};
    await ctx.route('**/*',r=>{
      const url = new URL(r.request().url()), p=url.pathname;
      if (url.origin!==origin) {errors.push('Unexpected external request');return r.abort()}
      if (p==='/library/') return r.fulfill({contentType:'text/html',body:html});
      if (r.request().resourceType()==='image'||p.endsWith('/thumb'))
        return r.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg"/>'});
      if (p==='/api/library') {reads++;return r.fulfill({json:library})}
      if (p==='/api/library/revision') {
        checks++;
        if (fallback) return r.fulfill({status:404,json:{error:'Older companion'}});
        return r.fulfill({json:{revision:library.revision}});
      }
      if (p==='/api/health') return r.fulfill({json:{ok:true,version:9,mixed_collections:true,video_set_only:true,featured_flags:true,persistent_rapid_review:true}});
      if (p==='/api/rapid-review') return r.fulfill({json:{items:[],state:{}}});
      if (p==='/api/battles/summary') return r.fulfill({json:{entries:[],votes:0}});
      if (p==='/api/collection/state') return r.fulfill({json:{owned:[],entries:[],cards:[]}});
      if (p==='/api/standalone/check') return r.fulfill({json:{version}});
      errors.push(p);
      return r.fulfill({status:404,json:{}});
    });
    await page.goto(origin+'/library/');
    await page.locator('#grid .tile[data-id]').first().waitFor();
    await page.locator('#search').fill('fixture1');
    assert.match(await page.locator('#counter').textContent(),/\/ 1$/);
    await page.locator('#search').fill('');
    assert.match(await page.locator('#counter').textContent(),/\/ 2$/);
    await page.locator('#naiSetsCat').click();
    await page.locator('#naiLibTools').click();
    const before=reads, checksBefore=checks;
    await page.locator('#naiManageSetsBtn').click();
    await typeAndClear(page,'#naiManageSetSearch','sample');
    assert.equal(checks,checksBefore+1);
    assert.equal(reads,before+Number(fallback));
    library.revision='second';
    library.sets[0].name='Updated name';
    await page.getByRole('button',{name:'Edit contents',exact:true}).click();
    await typeAndClear(page,'#naiGroupSearch','fixture0');
    assert.equal(await page.locator('#naiSetNameInput').inputValue(),'Updated name');
    assert.equal(reads,before+Number(fallback)+1);
    assert.equal(checks,checksBefore+2);
    // Workbench uses the same search behavior outside the shadow root.
    const workbench=await ctx.newPage();
    await workbench.setContent('<html data-local-duplicate-review="1"><body></body></html>');
    await workbench.addScriptTag({content:read('duplicate-review/no-autofill.js')});
    await workbench.evaluate(()=>{
      const field=document.createElement('input');
      field.id='testSearch';field.type='search';
      document.body.append(field);field.focus();
    });
    await typeAndClear(workbench,'#testSearch','needle');
    assert.deepEqual(errors,[]);
  } finally {await ctx.close()}
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  try {
    await exercise(browser,false);
    await exercise(browser,true);
    console.log('PASS: grid counts, revision refresh, stale and older companions, immediate typing and clear in both apps.');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
