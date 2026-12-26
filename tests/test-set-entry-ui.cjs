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

async function arrivalSearch(ctx, media, conflict) {
  const page=await ctx.newPage();
  page.setDefaultTimeout(7000);
  page.on('pageerror',e=>errors.push(String(e)));
  const entries=media.map(({id,original_name,created_at})=>({
    id, name:original_name, images:[id], categories:[], sets:[], count:1,
    rating:1200, rd:350, played:0, tier:'Unranked', rating_status:'Unrated',
    edition_settings:{choice:'auto',traits:[]},available_editions:[],owned_editions:[],titles:[],
    arrival:{at:created_at,token:'token-'+id,seen:false}
  }));
  const state={character_id:'c',kind:'images',revision:1,entries,votes:0,new_count:entries.length};
  const writes=[];
  let finish;
  const wait=new Promise(resolve=>{finish=resolve});
  try {
    await page.route('**/api/battles/cards',r=>r.fulfill({json:state}));
    await page.route('**/api/battles/seen',async r=>{
      writes.push(r.request().postDataJSON().tokens);
      await wait;
      if (conflict) return r.fulfill({status:409,json:{error:'Synthetic conflict'}});
      const marked=entries.map(e=>({...e,arrival:{...e.arrival,seen:true}}));
      return r.fulfill({json:{...state,revision:2,new_count:0,entries:marked}});
    });
    await page.goto(origin+'/library/');
    await page.locator('#grid .tile[data-id]').first().waitFor();
    await page.locator('#naiLibTools').click();
    await page.locator('#naiBattlesBtn').click();
    const panel=page.locator('.naiBattleWrap');
    await panel.getByRole('button',{name:/New arrivals/}).click();
    const search=panel.getByLabel('Search leaderboard');
    const close=panel.getByRole('button',{name:'Close',exact:true});
    const meter=panel.getByRole('progressbar',{name:'Marking arrivals viewed'});
    await search.focus();
    await page.keyboard.type('f');
    await meter.waitFor();
    assert(await close.isDisabled());
    assert(await search.evaluate(e=>e===e.getRootNode().activeElement));
    // Matching cards re-rendered by typing must stay locked without queuing a second write.
    await page.keyboard.type(conflict?'ail':'ix');
    const gallery=panel.locator('.naiBattleGallery');
    assert(await gallery.evaluate(e=>e.inert));
    finish();
    await meter.waitFor({state:'detached'});
    assert(await close.isEnabled());
    assert(!await gallery.evaluate(e=>e.inert));
    await page.keyboard.type(conflict?'ed':'ture');
    assert.equal(await search.inputValue(),conflict?'failed':'fixture');
    if (conflict) assert.match(await panel.locator('.naiBattleError').textContent(),/Synthetic conflict/);
    await page.waitForTimeout(650); // Two full arrival debounce periods.
    assert.deepEqual(writes,[Object.fromEntries(entries.map(e=>[e.id,e.arrival.token]))]);
  } finally {finish();await page.close()}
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
      if (p==='/api/collection/state') return r.fulfill({json:{collection:{finish:'obsidian',frames:{}},owned:[],entries:[],cards:[]}});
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
    await arrivalSearch(ctx,media,fallback);
    assert.deepEqual(errors,[]);
  } finally {await ctx.close()}
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  try {
    await exercise(browser,false);
    await exercise(browser,true);
    console.log('PASS: grid counts, revision refresh, stale and older companions, typing and clear, unique arrival writes and typing through success and conflict.');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
