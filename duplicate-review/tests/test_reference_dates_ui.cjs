// Disposable organizer. Date browsing must never change the open gallery or selection.
const assert=require('node:assert/strict'),{spawn}=require('node:child_process');
const {chromium}=require('playwright');
(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python3',['-B','duplicate-review/tests/serve_organizer.py','--reference-dates'],{windowsHide:true});
 let browser,page;
 server.stderr.pipe(process.stderr);
 try{
  const info=await new Promise((resolve,reject)=>{
   let out='';server.stdout.on('data',b=>{out+=b;if(out.includes('\n'))resolve(JSON.parse(out.split('\n')[0]))});
   server.on('exit',c=>reject(Error('server '+c)));
  });
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  page=await browser.newPage({viewport:{width:1360,height:800}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(6500);
  await page.goto(info.url);
  await page.waitForFunction(()=>data&&view&&!busy);
  await page.locator('#grid .card [data-pick]').first().click();
  await page.waitForFunction(()=>selection.size===1);
  const state=()=>page.evaluate(()=>[currentId,offset,[...selection],data.discarded_count]);
  const before=await state();
  await page.locator('#referenceDates').click();
  const dialog=page.locator('#dateReview'),days=dialog.locator('.drDay');
  await days.first().waitFor();
  assert.match(await days.first().innerText(),/2022-11-04/);
  await dialog.getByLabel('Photo order').selectOption('-1');
  assert.match(await days.first().innerText(),/2025-01-01/);
  await dialog.getByLabel('Date evidence').selectOption('unknown');
  assert.equal(await days.count(),1);assert(await days.first().isDisabled());
  await dialog.getByLabel('Date evidence').selectOption('all');
  await dialog.getByLabel('Photo status').selectOption('discard');
  assert.equal(await days.count(),2);
  assert.equal(await dialog.locator('.drTag').count(),2);
  await dialog.locator('.drImage').first().click();
  await page.waitForFunction(()=>document.querySelector('#dateDetail img')?.naturalWidth>0);
  await page.keyboard.press('ArrowRight');
  await page.getByText('Use this date',{exact:true}).click();
  assert.equal(await dialog.locator('input[type=date]').inputValue(),'2022-11-04');
  await dialog.getByLabel('Photo status').selectOption('all');
  await dialog.getByLabel('Jump to month').selectOption({label:'2022-11'});
  assert(await dialog.locator('.drGrid').evaluate(g=>g.scrollTop>0));
  await dialog.locator('[data-close]').click();
  assert.deepEqual(await state(),before);
  assert.deepEqual(errors,[]);
  console.log('Reference dates order, jump, discarded previews, arrow keys and isolated cutoff OK');
 }catch(e){
  if(page)console.error(await page.locator('#dateReview [data-note]').allTextContents());
  throw e;
 }finally{await browser?.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
