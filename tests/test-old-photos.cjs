// Real standalone page, temporary companion, and the Workbench transfer picker.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python',['-B','tests/serve_efficiency_fixture.py'],
  {windowsHide:true,env:{...process.env,NAI_TEST_PORT:'0',NAI_RELEASE_CONFIG:'release-standalone.json'}});
 let browser,page;
 server.stderr.pipe(process.stderr);
 fs.mkdirSync('.release-output',{recursive:true});
 try{
  const port=await new Promise((resolve,reject)=>{
   server.stdout.on('data',b=>{const m=b.toString().match(/READY (\d+)/);if(m)resolve(m[1])});
   server.on('exit',c=>reject(Error('server '+c)));server.on('error',reject);
  });
  const url='http://127.0.0.1:'+port;
  const lib=async()=>await (await fetch(url+'/api/library')).json();
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  page=await browser.newPage({viewport:{width:1360,height:900}});
  page.setDefaultTimeout(5500);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',async d=>{console.error(d.message());errors.push(d.message());await d.dismiss()});
  await page.goto(url+'/library/');
  await page.getByText('Local library connected',{exact:true}).waitFor();
  const click=s=>page.locator(s).first().click(),wait=s=>page.locator(s).first().waitFor();
  await click('#naiSetsCat');await click('#naiTagOld');
  const cover='.naiSetTile',photo='.tile[data-id]';
  await click(cover+' .naiOldChip');await wait(cover+' .naiOldChip[aria-pressed=true]');
  assert.equal((await lib()).media.filter(m=>m.reference_old).length,2);
  await page.screenshot({path:'.release-output/old-sets.png'});
  await click(cover+' img');await click(photo+' .naiOldChip');
  await wait(photo+' .naiOldChip:not(.isOld)');
  await page.locator('#search').fill('excluded:yes');
  await page.waitForFunction(()=>document.getElementById('nai-media-host').shadowRoot.querySelectorAll('#grid .tile[data-id]').length===1);
  await page.locator('#search').fill('old:yes');
  await page.waitForFunction(()=>document.getElementById('nai-media-host').shadowRoot.querySelectorAll('#grid .tile[data-id]').length===1);
  assert.equal((await lib()).media.filter(m=>m.reference_old).length,1);
  await page.locator('#search').fill('');
  await wait(photo+' .naiOldChip:not(.isOld)');
  await page.setViewportSize({width:1024,height:768});
  await page.screenshot({path:'.release-output/old-photos.png'});
  await click('#naiSetBackBtn');await wait(cover+' .naiOldChip[aria-pressed=mixed]');
  await click('#naiSetFilters');await page.locator('#naiOldFilter').selectOption('mixed');
  await page.getByText('Apply filters',{exact:true}).click();
  await wait(cover);await click('#naiSelectSets');await click(cover);
  await click('#naiClearSetsOld');
  await page.locator(cover).waitFor({state:'detached'});
  assert.equal((await lib()).media.filter(m=>m.reference_old).length,0);
  await click('#categories [data-cat="all"]:visible');
  await wait(photo+' .naiOldChip');
  await page.locator(photo+' .naiOldChip').evaluateAll(chips=>chips.slice(0,2).forEach(c=>c.click()));
  await page.waitForFunction(()=>document.getElementById('nai-media-host').shadowRoot.querySelectorAll('#grid .tile .naiOldChip.isOld').length===2);
  assert.equal((await lib()).media.filter(m=>m.reference_old).length,2);
  await click('#naiFinishOld');
  console.log('Library Set, individual, old:yes, mixed Set filter, bulk clear OK');
  const wb=await browser.newPage();wb.setDefaultTimeout(3500);
  const code=fs.readFileSync('duplicate-review/organizer-workflow.js','utf8');
  await wb.addScriptTag({content:code.slice(code.indexOf('function oldPhotoPicker'),code.indexOf('async function showTransfer'))});
  await wb.evaluate(()=>{
    window.el=(t,s)=>Object.assign(document.createElement(t),{textContent:s||''});
    window.imageURL=()=>'';window.picks=new Set();
    oldPhotoPicker(document.body,{name:'Shoot'},['a','b','c'],picks,new Set(['c']));
  });
  await wb.locator('summary').click();await wb.locator('label').first().click();
  assert.deepEqual(await wb.evaluate(()=>[...picks]),['a','b']);
  await wb.getByLabel('Shoot · Exclude photo 2').uncheck();
  assert.deepEqual(await wb.evaluate(()=>[...picks]),['a']);
  assert(await wb.getByLabel('Shoot · Exclude photo 3').isDisabled());
  assert.deepEqual(errors,[]);
  console.log('Workbench Set toggle, mixed exceptions and queued flag OK');
 }catch(e){if(page)await page.screenshot({path:'.release-output/old-error.png'});throw e}
 finally{await browser?.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
