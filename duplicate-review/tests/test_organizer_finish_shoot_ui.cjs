const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {existsSync}=require('node:fs');
const {join}=require('node:path');
const {createInterface}=require('node:readline');
let playwright;
try{playwright=require('playwright')}catch(error){
 if(error.code!=='MODULE_NOT_FOUND'||!process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES)throw error;
 playwright=require(join(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES,'playwright'));
}
const {chromium}=playwright;

(async()=>{
 const server=spawn(process.env.NAI_PYTHON||(process.platform==='win32'?'python':'python3'),
  ['duplicate-review/tests/serve_finish_shoot.py']);
 let browser,stderr='';
 server.stderr.on('data',chunk=>{stderr+=chunk});
 try {
  const info=await new Promise((resolve,reject)=>{
   const reader=createInterface({input:server.stdout});
   reader.once('line',line=>{try{resolve(JSON.parse(line))}catch(error){reject(error)}});
   server.on('exit',code=>reject(Error(stderr+code)));
   server.on('error',reject);
  });
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true,
   args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
  const page=await browser.newPage({viewport:{width:1280,height:720}});
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  page.setDefaultTimeout(22000);
  const origin=new URL(info.url).origin;
  await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
  await page.goto(info.url);
  try{await page.waitForFunction(()=>sessionReady&&!!view)}catch(error){
   throw new Error('Organizer startup: '+JSON.stringify({url:page.url(),errors,notice:await page.locator('#notice').textContent()}),{cause:error});
  }
  await page.evaluate(async ({other,focus})=>{
   selection.add(other);
   updateSelection(false);
   $('order').value='original';
   await open('post','post:shoot-browser',0,true,focus);
  },{other:info.other,focus:info.ids[1500]});
  await page.locator('#grid .card[data-id="'+info.ids[1500]+'"] [data-pick]').click();
  await page.locator('#finishShootEntry').click();
  const review=page.getByRole('dialog',{name:'Finish this shoot',exact:true});
  await review.getByRole('heading',{name:'Original post order',exact:true}).waitFor();
  await page.waitForFunction(()=>{
   const focused=document.querySelector('#finishShoot .shoot-focus');
   if(!focused||focused.dataset.position!=='1500')return false;
   const bounds=focused.getBoundingClientRect(),scroll=focused.closest('#finishShootBody').getBoundingClientRect();
   return bounds.bottom>scroll.top&&bounds.top<scroll.bottom;
  });
  assert.equal(await review.locator('.shoot-focus img').evaluate(node=>getComputedStyle(node).objectFit),'contain');
  await page.waitForFunction(()=>document.querySelector('#finishShoot .shoot-focus img')?.naturalWidth>0);
  await review.getByRole('button',{name:'Set first',exact:true}).click();
  await review.locator('[data-position="1497"] .shoot-preview').click();
  await review.getByRole('textbox',{name:'New shoot Set name'}).fill('Browser Range');
  await review.getByRole('spinbutton',{name:'Original post photo position'}).fill('1610');
  await review.getByRole('button',{name:'Go',exact:true}).click();
  await review.getByRole('button',{name:'Set last',exact:true}).click();
  await review.locator('[data-position="1610"] .shoot-preview').click();
  await review.getByText('Positions 1497–1610 · 114 included').waitFor();
  await review.locator('[data-position="1609"] input').uncheck();
  await review.getByText('Positions 1497–1610 · 113 included').waitFor();
  await review.getByRole('button',{name:'Set first',exact:true}).click();
  await review.getByRole('spinbutton',{name:'Original post photo position'}).fill('1498');
  await review.getByRole('button',{name:'Go',exact:true}).click();
  await review.locator('[data-position="1498"] .shoot-preview').click();
  assert(!await review.locator('#finishShootBody').evaluate(node=>node.scrollWidth>node.clientWidth));
  await review.getByRole('button',{name:'Approve 112 · Create Set'}).waitFor();
  await review.getByRole('combobox',{name:'Shoot destination Set'}).selectOption({label:'Range Destination'});
  await review.getByText('Positions 1498–1610 · 112 included').waitFor();

  // Lose the first response after the server saves. Retry with the exact request.
  const sent=[];
  await page.route('**/api/organizer/finish-shoot-action',async route=>{
   sent.push(route.request().postDataJSON());
   if(sent.length===1){const response=await route.fetch();assert.equal(response.status(),200);await route.abort()}
   else await route.continue();
  });
  await review.getByRole('button',{name:'Approve 112 · Add to Set'}).click();
  await review.getByRole('button',{name:'Retry',exact:true}).click();
  await review.getByText('112 photos saved in “Range Destination”.').waitFor();
  assert.equal(sent.length,2);
  assert.deepEqual(sent[0],sent[1]);
  const saved=await page.evaluate(()=>api('state'));
  assert.deepEqual(saved.state.selection,[info.other,info.ids[1500]]);
  const group=saved.sets.find(item=>item.name==='Range Destination');
  const selected=Array.from({length:113},(_,index)=>1498+index).filter(position=>position!==1609);
  assert.deepEqual(new Set(group.members),new Set([info.member,...selected.map(position=>info.ids[position])]));
  assert(existsSync(join(info.folder,'images','Original post','Photo 1500.jpg')));
  await review.getByRole('button',{name:'Undo last shoot action'}).click();
  await review.getByText('Undid the last shoot action.').waitFor();
  assert.deepEqual((await page.evaluate(()=>api('state'))).sets.find(item=>item.id===group.id).members,[info.member]);
  await review.getByRole('button',{name:'Close',exact:true}).click();
  await page.waitForFunction(()=>currentId==='post:shoot-browser'&&selection.size===2);
  assert.deepEqual(await page.evaluate(()=>Array.from(selection)),[info.other,info.ids[1500]]);
  assert.equal(await page.locator('#setName').inputValue(),'');

  // The same photo preserves explicit source context in a viewer and fits a phone.
  await page.setViewportSize({width:430,height:880});
  await page.locator('#grid .card[data-id="'+info.ids[1500]+'"] img').click();
  await page.locator('#viewer').getByRole('button',{name:'Finish this shoot'}).click();
  await review.locator('.shoot-focus').waitFor();
  assert.equal(await review.locator('.shoot-focus').getAttribute('data-position'),'1500');
  assert(!await review.locator('#finishShootBody').evaluate(node=>node.scrollWidth>node.clientWidth));
  await review.getByRole('button',{name:'Close',exact:true}).click();
  assert(await page.locator('#viewer').isVisible());
  await page.locator('#viewerClose').click();

  // A basket photo inspected away from its original post must offer its known origins.
  await page.evaluate(()=>open('post','post:1'));
  await page.locator('#reviewSelection').click();
  await page.locator('#selectedPhotos').getByRole('button',{name:'Inspect Photo 1500.jpg'}).click();
  await page.locator('#viewer').getByRole('button',{name:'Finish this shoot'}).click();
  const source=review.getByRole('combobox',{name:'Original source post'});
  await source.waitFor();
  assert.equal(await review.locator('.shoot-focus').count(),0);
  await source.selectOption('post:shoot-browser-copy');
  await review.locator('.shoot-focus').waitFor();
  assert.equal(await review.locator('.shoot-focus').getAttribute('data-position'),'1');
  await source.selectOption('post:shoot-browser');
  await page.waitForFunction(()=>document.querySelector('#finishShoot .shoot-focus')?.dataset.position==='1500');
  await review.getByRole('button',{name:'Close',exact:true}).click();
  await page.locator('#viewerClose').click();
  await page.locator('#selectedPhotos').getByRole('button',{name:'Back to organizer'}).click();
  await page.evaluate(()=>open('post','post:3'));
  const existing=page.locator('#grid .card[data-id="'+info.member+'"] img');
  await existing.click();
  await page.locator('#viewer').getByRole('button',{name:'Finish this shoot'}).click();
  assert.equal(await review.getByRole('combobox',{name:'Shoot destination Set'}).inputValue(),group.id);
  await review.getByRole('button',{name:'Shoot inbox',exact:true}).click();
  const inbox=page.getByRole('dialog',{name:'Shoot inbox',exact:true});
  await inbox.getByRole('button',{name:/Existing Shoot/i}).click();
  await review.locator('.shoot-focus').waitFor();
  assert.notEqual(await review.locator('.shoot-focus').getAttribute('data-photo-id'),info.member);
  assert.equal(await review.getByRole('combobox',{name:'Shoot destination Set'}).inputValue(),'library:existing');
  await review.getByRole('button',{name:'Close',exact:true}).click();
  await page.locator('#viewerClose').click();
  await page.locator('#setName').fill('Separate active draft');
  await existing.click();
  await page.locator('#viewer').getByRole('button',{name:'Finish this shoot'}).click();
  assert.equal(await review.getByRole('combobox',{name:'Shoot destination Set'}).inputValue(),'');
  assert.equal(await review.getByRole('textbox',{name:'New shoot Set name'}).inputValue(),'Separate active draft');
  await review.getByRole('button',{name:'Close',exact:true}).click();
  await page.locator('#viewerClose').click();
  await page.locator('#shootInbox').click();
  await inbox.getByRole('button',{name:/Range Destination/}).waitFor();
  await inbox.getByRole('button',{name:'Close',exact:true}).click();
  assert.deepEqual(errors,[]);
  console.log('Finish this shoot: 3,000-photo post, retained range and exception, 112 correct memberships, intact basket, exact retry, Undo, source chooser, membership default, inbox, and phone layout.');
 }finally{
  await browser?.close();
  server.stdin.end('\n');
 }
})().catch(error=>{console.error(error);process.exitCode=1});
