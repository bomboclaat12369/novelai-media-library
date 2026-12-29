// Switch ranking modes with a real draft, a late reply and an interrupted request.
const assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{once}=require('node:events')
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright'),path=require('node:path')
const cwd=path.resolve(__dirname,'../..')

async function trial(browser,width){
 const server=spawn(process.env.NAI_PYTHON||'python3',['-I','-B','-X','utf8','-u','-c',
  'import sys,runpy;sys.path.insert(0,"duplicate-review/tests");runpy.run_path("duplicate-review/tests/serve_organizer.py",run_name="__main__")','--selection-review'],
  {cwd,windowsHide:true,stdio:['pipe','pipe','pipe']})
 let err='',ctx
 server.stderr.on('data',b=>err+=b)
 try {
 const info=await new Promise((ok,fail)=>{
   let msg=''
   server.stdout.on('data',b=>{msg+=b;if(msg.includes('\n'))ok(JSON.parse(msg.split('\n')[0]))})
   server.on('exit',code=>fail(Error(err.slice(-375)+code)))
   server.on('error',fail)
 })
 const origin=new URL(info.url).origin
 assert.equal(new URL(info.url).hostname,'127.0.0.1')
 ctx=await browser.newContext({viewport:{width,height:width<600?844:910},serviceWorkers:'block'})
 const page=await ctx.newPage(),bad=[],calls=[],writes=[]
 page.setDefaultTimeout(8000)
 let deny=false,holdNext=null
 page.on('pageerror',e=>bad.push(e.message))
 await page.route('**/*',async route=>{
  const request=route.request(),u=new URL(request.url())
  if(u.origin!==origin)return route.abort()
  if(u.pathname.endsWith('/related')){
   const q=request.postDataJSON()
   calls.push([q.suggestion_mode,q.ids.length,q.target?'target':'free',deny])
   if(holdNext){
    const hold=holdNext;holdNext=null;
    const response=await route.fetch()
    const plan=await response.json()
    if(hold.stale)plan.sets[0].name='Delayed old result'
    hold.arrived()
    await hold.allow
    return route.fulfill({response,json:plan})
   }
   if(deny){deny=false;return route.fulfill({status:502,contentType:'text/plain',body:'Offline test interruption'})}
  }
  if(u.pathname.endsWith('/save')||u.pathname.endsWith('/transfer-apply')){writes.push(u.pathname);return route.abort()}
  return route.continue()
 })
 const pending=info.ids[2]
 const ready=()=>page.waitForFunction(()=>sessionReady&&currentId==='post:1'&&!busy)
 const picker=page.locator('#postSuggestionMode')
 const suggestions=page.locator('#suggestions .match').filter({hasText:'Existing shoot'})
 const use=suggestions.getByRole('button',{name:'Use',exact:true})
 const show=async()=>{if(!await picker.isVisible())await page.locator('#relatedToggle').click();await picker.waitFor()}
 const state=async()=>page.evaluate(async id=>{
  const backend=(await api('state')).state
  return {target:document.querySelector('#target').value==='library:existing',selected:selection.size===1&&selection.has(id),
   storedTarget:backend.target==='library:existing',revision:backend.revision,mode:document.querySelector('#postSuggestionMode').value}
 },pending)
 const mode=async value=>{
   const response=page.waitForResponse(r=>r.url().endsWith('/related')&&r.request().postDataJSON().suggestion_mode===value)
   await picker.selectOption(value)
   const status=(await response).status()
   await ready()
   return status
 }
 await page.goto(info.url);await ready()
 await page.locator('#grid [data-id="'+pending+'"] [data-pick]').click()
 await ready();await show();await use.waitFor()
 const start=await state()
 assert.equal(start.mode,'photoshoot');assert(!start.target&&start.selected)
 const retry=page.getByRole('button',{name:'Retry suggestions',exact:true})
 function delay(stale=false){
  let arrived,release
  const held=new Promise(ok=>arrived=ok)
  holdNext={arrived,stale,allow:new Promise(ok=>release=ok)}
  return {held,release}
 }
 // Keep an older Photoshoot refresh in flight while the newer Outfit request fails.
 const late=delay(true)
 const older=page.evaluate(()=>refreshDraftSuggestions())
 await late.held
 try{
  deny=true
  assert.equal(await mode('outfit'),502)
  await retry.waitFor()
  assert.equal(await page.locator('#suggestions').getByText('Finding suggestions\u2026',{exact:true}).count(),0)
  assert.equal(await use.count(),0)
  assert.equal(await page.locator('#suggestions button').count(),0)
  assert.deepEqual(await state(),{...start,mode:'outfit'})
  await retry.click();await ready()
  await use.waitFor()
 }finally{late.release()}
 await older
 assert.equal(await page.locator('#suggestions').getByText(/Delayed old result/).count(),0)
 assert(!await retry.isVisible())
 await use.waitFor()
 const alternate=await state()
 assert(!alternate.target&&alternate.selected&&alternate.mode==='outfit')
 const persisted=page.waitForResponse(r=>r.url().endsWith('/draft')&&r.request().postDataJSON().target==='library:existing',{timeout:6000}).catch(()=>null)
 await use.click();await ready()
 await page.waitForFunction(()=>document.querySelector('#target').value==='library:existing')
 const active=await state()
 assert(active.target&&active.selected)
 assert.equal(await mode('photoshoot'),200)
 const ack=await persisted
 assert(ack&&(await ack.json()).saved)
 const after=await state()
 assert(after.target&&after.selected&&after.storedTarget)
 assert.equal(after.revision,active.revision)
 const gate=delay()
 const pendingSwitch=mode('outfit')
 await gate.held
 try{
  assert.equal(await page.locator('#suggestions button').count(),0)
  assert.equal(await page.locator('#suggestions').innerText(),'Finding suggestions…')
  const current=await state()
  assert(current.target&&current.storedTarget&&current.selected)
 }finally{gate.release();assert.equal(await pendingSwitch,200)}
 deny=true
 assert.equal(await mode('photoshoot'),502)
 await retry.waitFor()
 assert.equal(await page.locator('#suggestions').getByText('Finding suggestions\u2026',{exact:true}).count(),0)
 assert.equal(await page.locator('#suggestions button').count(),0)
 const failed=await state()
 assert(failed.target&&failed.storedTarget&&failed.selected&&failed.mode==='photoshoot')
 assert.equal(failed.revision,after.revision)
 await retry.click()
 await ready()
 await retry.waitFor({state:'hidden'})
 await page.reload();await ready();await show()
 const reopened=await state()
 assert(reopened.target&&reopened.selected&&reopened.mode==='photoshoot')
 assert.deepEqual(writes,[]);assert.deepEqual(bad,[])
 assert.deepEqual(calls.filter(c=>c[3]).map(c=>c[0]),['outfit','photoshoot'])
 return {reopened,calls,writes}
 } finally {
  await ctx?.close()
  if(server.exitCode===null&&server.pid){const done=once(server,'exit');server.stdin.end();await done}
 }
}
;(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true,args:['--disable-background-networking','--disable-gpu']})
 try {
  for(const width of [1440,390]){
   const r=await trial(browser,width)
   console.log(width,r.calls.length,'requests',r.writes.length,'saves','recovered',r.reopened.selected)
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e.stack).slice(-600));process.exitCode=1})
