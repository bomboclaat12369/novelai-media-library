const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
 const fixture=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--pair-review'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const lines=createInterface({input:fixture.stdout});
  const info=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(fixture,'exit').then(([code])=>{throw Error('Fixture exit '+code)})]));
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  const page=await browser.newPage({viewport:{width:1480,height:906}});
  page.setDefaultTimeout(7500);
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  const ready=()=>page.waitForFunction(()=>!busy);
  const button=(name)=>page.getByRole('button',{name,exact:true});
  await page.goto(info.url);
  await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
  await page.evaluate(()=>task(()=>openLikelyGroups('filmstrip',0,'forum:smg:88661')));
  await button('Review visual pairs').click();
  const batch=page.getByRole('region',{name:'Batch review'});
  await batch.getByText(/^Visual pairs .*available/).waitFor();
  await ready();
  assert.equal(await batch.locator('.filmstrip-run input:checked').count(),0);
  await button('Photo pairs').click();await ready();
  const pairs=page.getByRole('region',{name:'Photo pairs'});
  await pairs.getByText(/^Two-photo posts .*available/).waitFor();
  assert.equal(await pairs.locator('.filmstrip-run input:checked').count(),0);
  await button('Edit group').first().click();
  await page.getByRole('heading',{name:'Suggested shoots',exact:true}).waitFor();
  await ready();
  await page.getByRole('combobox',{name:'Destination Set'}).waitFor();
  assert.equal(await page.locator('.likely-suggestions input[type=checkbox]').count(),2);
  const search=page.getByRole('searchbox',{name:'Filter by post, group or #photo'});
  const visible=page.locator('#matchQueue .match-queue-row:visible');
  await search.fill('weekend archive #1');
  assert.equal(await visible.count(),1);
  const first=await visible.first().innerText();
  await search.fill('Weekend archive #55');
  assert.equal(await visible.count(),1);
  assert.equal(await visible.first().innerText(),first);
  await search.fill('Weekend archive #109');
  assert.equal(await visible.count(),0);
  await search.fill('');
  assert(await visible.count()>8);
  await page.getByRole('combobox',{name:'Suggestion range'}).selectOption('closest');
  await ready();
  const warning=page.getByText(/^Possible outfit change/);
  for(let i=0;i<5&&!await warning.isVisible();i++){
   await button('Next group').click();await ready();
  }
  await warning.waitFor();
  const checked=page.locator('.likely-suggestions input[type=checkbox]:checked');
  assert.equal(await checked.count(),0);
  await page.setViewportSize({width:390,height:820});
  await page.getByRole('button',{name:/^Only .*\(2\)$/}).first().click();
  assert.equal(await checked.count(),2);
  await button('Approve selected (2)').click();await ready();
  await page.getByRole('heading',{name:'Remaining photos'}).waitFor();
  assert.equal(await checked.count(),0);
  assert.deepEqual(errors,[]);
  console.log('Interleaved post, visual pairs, destination and outfit conflict selection passed.');
 }finally{if(browser)await browser.close();fixture.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
