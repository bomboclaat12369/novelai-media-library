const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const {once}=require('node:events');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
(async()=>{
 const s=spawn(process.env.NAI_PYTHON,['duplicate-review/tests/serve_organizer.py','--auto-sets'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
 const lines=createInterface({input:s.stdout});
 const {url}=JSON.parse((await once(lines,'line'))[0]);
 browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
 const page=await browser.newPage({viewport:{width:1500,height:1000}});
 page.setDefaultTimeout(6000);
 const errors=[];page.on('pageerror',err=>errors.push(err.message));
 const base=new URL(url).origin;
 await page.goto(base+'/storage');
 await page.waitForFunction(()=>document.getElementById('stamp').textContent.startsWith('Scan to'));
 await page.route('**/api/storage/scan',r=>r.fulfill({json:{running:true,folder:'Test folder',files:42,elapsed_seconds:8}}));
 await page.route('**/api/storage/status*',r=>r.fulfill({json:{running:false,report:null,extra:[]}}));
 await page.locator('#scan').click();
 await page.locator('#storageMeter').waitFor();
 await page.locator('#progress').filter({hasText:'42 files'}).waitFor();
 assert.equal(await page.locator('#storageMeter').getAttribute('value'),null);
 await page.locator('#scanPanel').waitFor({state:'hidden'});
 assert(await page.locator('#scan').isEnabled());
 await page.goto(url);
 await page.waitForFunction(()=>window.document.querySelector('#collectionFolders') && data?.job && sessionReady && !busy);
 await page.evaluate(()=>{document.getElementById('foldersDialog').showModal();inventoryProgress({running:true,phase:'Reading images',done:7,total:12})});
 assert.equal(await page.locator('#inventoryBar').evaluate(e=>[e.value,e.max].join('/')),'7/12');
 await page.keyboard.press('Escape');
 assert(await page.locator('#foldersDialog').isVisible());
 for(const id of ['closeFolders','newFolders','refreshInventory','browseCollection','collectionPicker'])
   assert(await page.locator('#'+id).isDisabled(),id);
 assert(await page.evaluate(()=>data.inventory_running));
 await page.evaluate(()=>inventoryProgress({running:true,phase:'Discovering'}));
 assert.equal(await page.locator('#inventoryBar').getAttribute('value'),null);
 let polls=0,submissions=0;
 await page.route('**/api/organizer/folders',r=>{submissions++;return r.fulfill({json:{running:true}})});
 await page.route('**/api/bulk/state',r=>++polls===1
   ?r.fulfill({status:503,json:{error:'Temporary fault'}})
   :r.fulfill({json:{running:false,interrupted:true,phase:'Scan interrupted'}}));
 await page.evaluate(()=>waitInventory().catch(inventoryError));
 assert(await page.locator('#inventoryBar').isHidden());
 assert(await page.locator('#closeFolders').isEnabled());
 assert(await page.locator('#newFolders').isDisabled());
 assert.match(await page.locator('#folderStatus').textContent(),/Temporary fault.*Retry status/);
 await page.getByRole('button',{name:'Retry status'}).click();
 await page.waitForFunction(()=>!busy&&document.getElementById('folderStatus').textContent==='Scan interrupted');
 assert.equal(polls,2);
 assert.equal(submissions,0,'Retry must only poll the running scan');
 assert(!await page.evaluate(()=>data.inventory_running));
 assert(await page.locator('#newFolders').isEnabled());
 await page.locator('#closeFolders').click();
 await page.evaluate(()=>{window.testPromise=workbenchProgress.track('likely-groups',()=>new Promise(r=>window.done=r))});
 await page.locator('#workbenchActivity progress').waitFor();
 await page.evaluate(()=>window.done());
 await page.locator('#workbenchActivity').waitFor({state:'detached'});
 await page.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
 const dialog=page.locator('#matchingTools');
 if(!await dialog.evaluate(e=>e.open))await dialog.locator('summary').click();
 await page.route('**/api/organizer/prepare-matches',async r=>{await new Promise(resolve=>setTimeout(resolve,800));await r.continue()});
 await dialog.getByRole('button',{name:'Match photos',exact:true}).click();
 await dialog.locator('progress[data-job="match"]').waitFor();
 await page.locator('#matchedDialog').waitFor();
 assert(await dialog.locator('progress[data-job="match"]').isHidden());
 for(const path of ['/','/bulk']){await page.goto(base+path);await page.waitForFunction(()=>typeof workbenchProgress==='object')}
 assert.deepEqual(errors,[]);
 console.log('Edge passed storage counts and completion, inventory known and unknown totals, delayed progress, Auto-match start and finish, duplicate and bulk pages.');
 }finally{if(browser)await browser.close();s.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
