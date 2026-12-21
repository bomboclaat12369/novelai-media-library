// Real standalone page, temporary companion, and disposable photos.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {spawn}=require('node:child_process'),{chromium}=require('playwright');
(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python',['-B','tests/serve_efficiency_fixture.py'],
  {windowsHide:true,env:{...process.env,NAI_PHOTO_DATES_FIXTURE:'1',NAI_TEST_PORT:'0',NAI_RELEASE_CONFIG:'release-standalone.json'}});
 let browser,page;
 server.stderr.pipe(process.stderr);
 fs.mkdirSync('.release-output',{recursive:true});
 try{
  const port=await new Promise((resolve,reject)=>{
   server.stdout.on('data',b=>{const m=b.toString().match(/READY (\d+)/);if(m)resolve(m[1])});
   server.on('exit',c=>reject(Error('server '+c)));server.on('error',reject);
  });
  const url='http://127.0.0.1:'+port;
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  page=await browser.newPage({viewport:{width:1360,height:900}});
  page.setDefaultTimeout(5500);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',async d=>{console.error(d.message());errors.push(d.message());await d.dismiss()});
  await page.goto(url+'/library/');
  await page.getByText('Local library connected',{exact:true}).waitFor();
  const click=s=>page.locator(s).first().click();
  const badge='#grid .naiPhotoDay';
  const check=async(...dates)=>{
    for(let i=0;i<48;i++){
      const actual=await page.locator(badge).allTextContents();
      if(JSON.stringify(actual)===JSON.stringify(dates))return;
      await page.waitForTimeout(75);
    }
    assert.deepEqual(await page.locator(badge).allTextContents(),dates);
  };
  const query=async q=>page.fill('#search',q);
  await click('#libFilters');
  await page.selectOption('#sortSelect','photo_date');
  await check('2022-11-04','2024-01-10','Undated');
  await click('#sortDirectionBtn');
  await check('2024-01-10','2022-11-04','Undated');
  if(await page.isVisible('#sortSelect'))await click('#libFilters');
  await page.getByLabel('Include Set-only photos').check();
  await check('2024-01-10','~ 2023-01-01','2022-11-04','Undated');
  await query('before:2023');await check('2022-11-04');
  await query('date:estimated');await check('~ 2023-01-01');
  await query('date:unknown');await check('Undated');
  await query('from:2023-01 to:2024-01');await check('2024-01-10','~ 2023-01-01');
  await query('');await click('#naiSetsCat');
  await page.selectOption('#naiSetSort','photo_date_asc');
  await check('2022-11-04','~ 2023-01-01');
  await query('date:2024');await check('2022-11-04');
  await query('date:2023');await check('~ 2023-01-01');
  await query('');
  await click('#libIdentity');
  await page.locator('.glPerson').filter({hasText:'Second fixture'}).click();
  await check();
  assert.deepEqual(errors,[]);
  console.log('Photo dates, direction, Set-only, search, Sets and character switch OK');
 }catch(e){
   if(page){
    console.error(await page.locator('#naiPhotoDates').allTextContents());
    await page.screenshot({path:'.release-output/date.png'});
   }
   throw e;
 }finally{await browser?.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
