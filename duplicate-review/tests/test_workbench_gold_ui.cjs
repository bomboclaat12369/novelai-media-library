const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
 const fixture=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--fresh-matching'],{stdio:['ignore','pipe','inherit']});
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
  async function openMatches(){
   await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
   await page.locator('#autoSets').click();
   await ready();
  }
  const matched=()=>page.waitForFunction(()=>document.querySelector('#matchQueue .match-queue-row')&&document.getElementById('matchedDialog')&&!busy);
  await page.goto(info.url);
  await openMatches();
  const tools=page.locator('#matchingTools');
  assert.equal(await tools.evaluate(e=>e.open),true);
  assert.equal(await page.evaluate(()=>data.sets.length),0);
  await tools.getByRole('button',{name:'Match photos',exact:true}).click();
  await matched();
  const ids=await page.evaluate(()=>data.sets.map(s=>s.id));
  assert.ok(ids.length>0);
  await page.reload();
  await openMatches();
  await matched();
  assert.deepEqual(await page.evaluate(()=>data.sets.map(s=>s.id)),ids);
  for(const [width,height] of [[2562,1287],[1280,850],[430,760]]){
   await page.setViewportSize({width,height});
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Horizontal overflow at '+width);
  }
  await page.locator('#matchedDialog .match-mobile-related').click();
  await page.locator('#matchRelated .match-mobile-related').click();
  await page.locator('#matchedDialog').waitFor();
  assert.deepEqual(errors,[]);
  console.log('Verified first match, reopening existing drafts, responsive layout and suggestions.');
 } finally {
  if(browser)await browser.close();
  fixture.kill();
 }
})().catch(error=>{console.error(error);process.exitCode=1});
