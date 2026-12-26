// A temporary browser profile and loopback Workbench with synthetic restore replies.
const assert=require('node:assert/strict'),fs=require('node:fs');
const {spawn}=require('node:child_process'),{once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require('playwright');
const {version}=require('../release-standalone.json');
const button=(root,name)=>root.getByRole('button',{name,exact:true});
const library={
 '/api/library':{revision:'r',characters:[{id:'c',name:'Fixture',categories:[]}],media:[],sets:[]},
 '/api/library/revision':{revision:'r'},
 '/api/health':{ok:true,version:9,mixed_collections:true,video_set_only:true,featured_flags:true,persistent_rapid_review:true},
 '/api/rapid-review':{items:[],state:{}},'/api/battles/summary':{entries:[],votes:0},
 '/api/collection/state':{owned:[],entries:[],cards:[]},'/api/standalone/check':{version}
};
async function exercise(browser,serverURL){
 const wb=!!serverURL,url=serverURL||'http://127.0.0.1:8765/library/';
 const page=await browser.newPage({serviceWorkers:'block',viewport:{width:1560,height:960}});
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(6000);
 let change,release,requests=0,restores=0;
 const paused=new Promise(ok=>{release=ok});
 await page.route('**/*',async route=>{
  const r=route.request(),u=new URL(r.url()),path=u.pathname;
  if(u.origin!==new URL(url).origin){errors.push('non-fixture request');return route.abort()}
  if(path.endsWith('/checkpoints'))return route.fulfill({json:{checkpoints:[{id:'fixture',at:'Today',label:'Test'}]}});
  if(/checkpoints?[-/]preview$/.test(path)){
   if(++requests===1)await paused;
   const companion={current:{media:3,sets:1},restore:{media:2,sets:1},missing_media:[],token:'preview',...change};
   return route.fulfill({json:wb?{companion,missing_files:[],changed_files:[],source_exclusions:2,token:'preview'}:companion});
  }
  if(/checkpoints?[-/]restore$/.test(path)){
   restores++;assert.deepEqual(r.postDataJSON(),{id:'fixture',token:'preview'});
   return route.fulfill({json:{error:'The test snapshot changed.'},status:409});
  }
  if(wb)return route.continue();
  if(path==='/library/')return route.fulfill({path:'payload/standalone-'+version+'.html',contentType:'text/html'});
  if(!library[path])errors.push(path);
  return route.fulfill({json:library[path]||{}});
 });
 try{
  await page.goto(url);
  if(wb)await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
  const trigger=wb?page.getByText('Checkpoints',{exact:true}).first():page.locator('#naiProjectTools');
  await trigger.evaluate(b=>b.click());
  const dialog=wb?page.locator('dialog[open]').filter({hasText:'Complete project checkpoints'}):page.locator('.naiWorkflowPanel').filter({hasText:'Project tools'});
  const preview=button(dialog,'Preview restore'),back=button(dialog,'Back');
  const action=button(dialog,wb?'Restore this checkpoint':'Restore checkpoint');
  change={changed_media:['different.jpg'],restore_protocol:1};
  await preview.click();
  await dialog.getByRole('progressbar').first().waitFor();
  if(!wb)assert.ok(await preview.isDisabled());
  await dialog.getByText(wb?/^0m /:/s elapsed/).first().waitFor();
  release();
  await action.waitFor();
  assert.ok(await action.isDisabled());
  assert.match(await dialog.innerText(),/Changed: different.jpg/);
  if(wb)assert.match(await dialog.innerText(),/unavailable when saved: 2/);
  await dialog.getByRole('progressbar').first().waitFor({state:'hidden'});
  for(const [values,pattern] of [[{missing_media:['missing.jpg']},/Missing: missing.jpg/],[{},/Update the Media Library companion/]]){
   await back.click();change=values;await preview.click();await action.waitFor();
   if(!wb&&!change.missing_media)assert.ok(await action.isEnabled());
   else {assert.ok(await action.isDisabled());assert.match(await dialog.innerText(),pattern)}
  }
  assert.equal(restores,0);
  await back.click();change={changed_media:[],restore_protocol:1};await preview.click();await action.waitFor();
  await action.click();await dialog.getByText(/test snapshot changed/).first().waitFor();
  assert.ok(await action.isDisabled());assert.equal(restores,1);
  assert.deepEqual(errors,[]);
  console.log((wb?'Workbench':'Library')+' passed progress, changed and missing holds, legacy compatibility and stale confirmation');
 }finally{release();await page.close()}
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
 let server;
 try{
  await exercise(browser);
  server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--source-post'],{stdio:['pipe','pipe','inherit']});
  const lines=createInterface({input:server.stdout});
  const info=JSON.parse(await Promise.race([once(lines,'line').then(([line])=>line),once(server,'exit').then(()=>{throw Error('fixture exited')})]));
  await exercise(browser,info.url);
 }finally{
  if(server)server.stdin.end('\n');
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1});
