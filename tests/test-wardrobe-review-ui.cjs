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
  await queueChecks(browser);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

// Separate page and local responses only. No listener or installed Library needed.
async function queueChecks(browser){
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 page.setDefaultTimeout(4500);
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>route.request().isNavigationRequest()
  ? route.fulfill({contentType:'text/html',body:'<div id="nai-media-host"></div>'})
  : route.abort());
 await page.goto('http://127.0.0.1/library/');
 await page.evaluate(()=>{
  const root=document.querySelector('#nai-media-host').attachShadow({mode:'open'});
  root.innerHTML='<div id="naiLibToolsPanel"><div class="glCommands"></div></div><input id="characterSelect" value="test">';
  const media=['left','right','solo','done','busy','old'].map((id,i)=>({id,character_id:'test',media_type:'image',
   sha256:String(i).repeat(64),original_name:id+'.jpg'}));
  const lib={revision:'first',characters:[{id:'test',name:'Example'}],media,
   sets:[{id:'set',character_id:'test',name:'Evening',media_ids:['left','right']}]};
  root.naiGetLibrary=()=>lib;
  root.naiReloadLibrary=async()=>{};
  root.naiVersionMediaUrl=()=>document.createElement('canvas').toDataURL();
  root.naiOutfitRequest=async()=>({sets:[]});
  root.naiApplyLibraryPatch=async patch=>{lib.revision=patch.revision};
  const entry=(status,i,set_id=null)=>({id:'row'+i,version:2,status,character_id:'test',set_id,
   media_ids:[media[i].id],hashes:{[media[i].id]:media[i].sha256},history:[]});
  const original=entry('review',0,'set');
  original.history=[['original','blocked'],['A','review'],['B','blocked']].map(([variant,status])=>({
   variant,status,media_ids:['left'],at:'2026-01-01'}));
  const items=[original,entry('completed',3),entry('working',4),{...entry('queued',5),stale:true}];
  window.calls=[];
  window.fetch=async(path,{body})=>{
   if(path!=='/api/wardrobe/queue')throw Error('Unexpected fetch');
   const request=JSON.parse(body);window.calls.push(request);
   if(request.action==='queue'){
    await new Promise(resolve=>{window.rejectSave=resolve});
    return Response.json({error:'Selection changed. Refresh.'},{status:409});
   }
   return Response.json({items,revision:lib.revision,previous_revision:lib.revision});
  };
 });
 await page.addScriptTag({path:'ui-src/library-wardrobe.js'});
 await page.locator('#naiOutfitQueue').click();
 const q=s=>page.locator('#naiOutfitDialog').locator(s);
 await q('#variants').waitFor();
 assert.deepEqual(await q('#variants span').allTextContents(),
   ['Original · Blocked','Option A · Awaiting review','Option B · Blocked']);
 for(const status of ['working','completed','review']){
  await q('[data-status='+status+']').click();
  assert.equal(await q('.source').count(),1);
  assert.ok(await q('#next').isHidden() && await q('#cancel').isHidden());
 }
 await q('[data-status=queued]').click();
 assert.match(await q('#problem').textContent(),/changed/);
 assert.ok(await q('#next').isDisabled(),'A changed source needs an explicit new selection');
 await q('[data-status=available]').click();
 assert.equal(await q('#title').textContent(),'solo.jpg');
 await q('#next').click();
 assert.equal(await page.evaluate(()=>window.calls.length),1);
 await q('#next').click();
 await q('#progress').waitFor();
 await page.waitForFunction(()=>!!window.rejectSave);
 const calls=await page.evaluate(()=>{window.rejectSave();return window.calls});
 assert.deepEqual(calls[1],{character_id:'test',action:'queue',set_id:null,media_ids:['solo'],hashes:{solo:'2'.repeat(64)},expected:0});
 await q('#progress').waitFor({state:'hidden'});
 assert.match(await q('#notice').textContent(),/Selection changed/);
 assert.ok(await q('#next').isHidden());
 await q('#refresh').click();
 await q('#next').waitFor();
 assert.deepEqual(await page.evaluate(()=>window.calls.map(c=>c.action)),['list','queue','list']);
 await page.setViewportSize({width:480,height:800});
 await q('#back').click();await q('.source').click();
 assert.ok(await q('#work').evaluate(n=>n.scrollWidth<=n.clientWidth));
 await q('#exit').click();
 assert.deepEqual(errors,[]);
 console.log('Outfit queue preserves independent outcomes, excludes stale selections and never retries a failed request.');
}
