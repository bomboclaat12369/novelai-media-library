// Exercise the real Wardrobe frame with local swatches and a broken image.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(5000);
  await page.route('**/*',r=>r.abort());
  await page.setContent('<div id="nai-media-host"></div>');
  await page.evaluate(async()=>{
   const root=document.querySelector('#nai-media-host').attachShadow({mode:'open'});
   root.innerHTML='<div id="naiLibToolsPanel"><div class="glCommands"></div></div><input id="characterSelect" value="test">';
   root.naiGetLibrary=()=>({characters:[{id:'test',name:'Test'}],sets:[]});
   const swatch=await new Promise(resolve=>document.createElement('canvas').toBlob(resolve));
   const drafts=[0,1,2].map(i=>({code:'test'+i,title:'Set '+i,person:'Test',set_name:'Set '+i,
    kind:'Top',colors:[],details:[],notes:[],standard:'A top.',sources:[{mid:'primary'},{mid:'alternate'}]}));
   window.decisions=[];
   window.fetch=async(path,{body})=>{
    const entry=JSON.parse(body);
    switch(path){
     case '/api/wardrobe/open':return Response.json({items:[]});
     case '/api/wardrobe/drafts':return Response.json({items:drafts,token:'test',omitted:0});
     case '/api/wardrobe/preview':
      return new Response(entry.index===2||entry.view===entry.index?swatch:new Blob(['broken'],{type:'image/png'}));
     case '/api/wardrobe/decide':window.decisions.push([entry.index,entry.decision]);return Response.json({});
     default:throw Error('Unexpected request '+path);
    }
   };
  });
  await page.addScriptTag({path:'ui-src/library-wardrobe.js'});
  await page.locator('#naiWardrobe').click();
  const frame=page.frameLocator('iframe[title=Wardrobe]'),find=s=>frame.locator(s);
  const approve=find('#approve'),views=find('#draftViews button');
  const ready=()=>find('#skip:enabled').waitFor();
  await find('#reviewDrafts').click();
  await find('#draftFile').setInputFiles({name:'test.json',mimeType:'application/json',buffer:Buffer.from('{}')});
  await ready();
  assert.ok(await approve.isEnabled());
  await views.nth(1).click();await ready();
  assert.match(await find('#draftIssue').innerText(),/unavailable/);
  assert.ok(await approve.isDisabled(),'Cannot approve while the alternate is broken');
  await views.first().click();await ready();
  await approve.click();await ready();
  assert.equal(await find('#draftTitle').innerText(),'Set 1');
  assert.match(await find('#draftIssue').innerText(),/unavailable/);
  await views.nth(1).click();await ready();
  assert.ok(await find('#draftPhoto').isVisible());
  assert.ok(await approve.isDisabled(),'A previous primary and a current alternate cannot authorize this draft');
  assert.match(await find('#draftIssue').innerText(),/primary photo/);
  await find('#skip').click();await ready();
  await views.nth(1).click();await ready();
  assert.ok(await approve.isEnabled(),'After the primary loads, a working alternate permits approval');
  await approve.click();
  await find('#draftGrid').waitFor({state:'hidden'});
  assert.deepEqual(await page.evaluate(()=>window.decisions),[[0,'approve'],[1,'skip'],[2,'approve']]);
  console.log('Wardrobe requires a decoded primary for this draft and a working current preview.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
