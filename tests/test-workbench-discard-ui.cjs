// Exercise the actual Set dialog with a disposable preview and a delayed save.
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
const src=fs.readFileSync('ui-src/sets.js','utf8');
const snippet=(start,end)=>src.slice(src.indexOf('  function '+start+'('),src.indexOf('  function '+end+'('));
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.NAI_CHROMIUM});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.setContent('<main></main>');
  await page.addScriptTag({content:`
   const modalRoot=document.querySelector('main'),root={naiLoadThumbnail(){},naiReloadLibrary(){}};
   let selectingSets=false,chosenSets=new Set(),openSetId=null,setsView=false,arranging=false;
   function defaultSetSearch(){} function restoreSetSearch(){} function applySetChanges(){}
   const mediaById=id=>({original_name:id});
   async function postSet(route,body){
    if(body.token)return new Promise(resolve=>{window.sent=body;window.finish=resolve});
    return {token:'checked',workbench_discard:!window.old,eligible:['example.jpg'],removed:'Fixture',members:2,cards:[],votes:{}};
   }
   ${snippet('setDialog','categoryChecklist')}
   ${snippet('planSetAction','visibleCollections')}
   planSetAction({id:'test'});
  `});
  const box=page.locator('#naiDeleteSetPhotos'),save=page.locator('[data-save]');
  await box.waitFor();
  assert(!await box.isChecked());
  assert.equal(await save.innerText(),'Delete Set only');
  await box.check();
  await page.getByText('Move 1 Set-only photo to Workbench Discard',{exact:true}).waitFor();
  assert.equal(await page.locator('.naiRemovalPreview img').count(),1);
  assert.equal(await save.innerText(),'Delete Set and discard 1 Set-only photo');
  await save.click();
  await page.locator('progress').waitFor();
  assert.equal(await page.evaluate(()=>sent.delete_photos),true);
  await page.evaluate(()=>finish({}));
  await page.locator('progress').waitFor({state:'detached'});
  await page.evaluate(()=>{window.old=true;planSetAction({id:'other'})});
  await page.getByText(/Update the Library companion/).waitFor();
  assert(await box.isDisabled());
  assert.deepEqual(errors,[]);
  console.log('PASS: Set-only checkbox, confirmation preview, pending activity and older companion guard.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
