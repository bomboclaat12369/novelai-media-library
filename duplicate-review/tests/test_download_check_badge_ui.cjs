const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--auto-sets'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const lines=createInterface({input:server.stdout});
  const info=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(server,'exit').then(([code])=>{throw Error('Fixture exit '+code)})]));
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  const page=await browser.newPage({viewport:{width:1340,height:880}});
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  let starts=0;
  await page.route('**/auto-start',route=>{starts++;return route.abort()});
  let checking=37;
  await page.route('**/download-status',async route=>{
   const response=await route.fetch();
   const state=await response.json();
   state.auto={sources:[],counts:{checking},batch:{token:'demo',rows:[],mode:'photos',
    screen:checking?'Incomplete':'Complete',screen_error:checking?'Media Library request: no companion is accepting connections.':''}};
   await route.fulfill({response,json:state});
  });
  await page.goto(info.url);
  await page.waitForFunction(()=>data?.job&&!busy);
  const badge=page.getByRole('button',{name:'Downloads · 37 awaiting checks',exact:true});
  await badge.waitFor();
  assert.match(await badge.getAttribute('title'),/Open Media Library/);
  await badge.click();
  const dialog=page.locator('dialog.downloads');
  await dialog.getByText(/37 photos need duplicate checks before Set matching/).waitFor();
  await dialog.getByRole('button',{name:'Check duplicates (37)',exact:true}).waitFor();
  checking=0;
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Downloads…',exact:true}).waitFor();
  assert.equal(starts,0);
  assert.deepEqual(errors,[]);
  console.log('Interrupted duplicate checks show the count and companion recovery step. Cleared on completion without launching a download.');
 }finally{if(browser)await browser.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
