const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
 const fixture=spawn(process.env.NAI_PYTHON||'python3',['-B','duplicate-review/tests/serve_organizer.py','--likely-sets'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const lines=createInterface({input:fixture.stdout});
  const {url}=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(fixture,'exit').then(([code])=>{throw Error('Fixture exit '+code)})]));
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  const errors=[],requests=[];
  async function reopen(){
   // A fresh profile rules out an accidental pass from in-memory views or localStorage.
   const p=await browser.newPage({viewport:{width:1280,height:800}});
   p.setDefaultTimeout(9000);
   p.on('pageerror',e=>errors.push(e.message));
   p.on('request',r=>{if(r.method()==='POST')requests.push(new URL(r.url()).pathname.split('/').pop())});
   await p.goto(url);
   await p.waitForFunction(()=>sessionReady&&!busy&&intakeStatus);
   return p;
  }
  let page=await reopen();
  const other=await reopen();
  const next=()=>page.locator('#collectionNext');
  const current=()=>page.locator('#matchQueue .match-queue-row[aria-current=true]');
  const idle=()=>page.waitForFunction(()=>!busy&&document.querySelector('select[aria-label="Suggestion range"]')?.disabled===false);
  async function restart(){
   await page.waitForFunction(async()=>{const s=await api('state');return !!reviewPlace?.key&&s.state.ui?.match?.key===reviewPlace.key});
   await page.close();
   page=await reopen();
  }
  assert.equal(await next().getAttribute('data-action'),'shoots');
  await next().click();
  await idle();
  const original=await page.evaluate(()=>data.sets.length);
  await page.locator('#matchQueue .match-queue-row').nth(1).click();
  await idle();
  const second=await current().textContent();
  const key=await page.evaluate(()=>reviewPlace.key);
  assert(key);
  await page.waitForFunction(async()=>reviewPlace.key===(await api('state')).state.ui?.match?.key);
  await other.evaluate(()=>saveSession());
  await other.close();
  await restart();
  assert.match(await next().textContent(),/Resume suggested shoots/);
  await next().click();await idle();
  assert.equal(await current().textContent(),second);
  assert.equal(await page.evaluate(()=>reviewPlace.key),key);
  assert.equal(await page.evaluate(()=>data.sets.length),original);
  assert(!requests.some(x=>['auto-start','auto_sets','index','transfer-apply','approve_likely','dismiss_likely'].includes(x)));
  await page.getByRole('button',{name:'Dismiss group',exact:true}).click();
  await page.waitForFunction(k=>!busy&&reviewPlace?.key&&reviewPlace.key!==k,key);
  const following=await page.evaluate(()=>reviewPlace.key);
  await restart();
  await next().click();await idle();
  assert.equal(await page.evaluate(()=>reviewPlace.key),following);
  assert.equal(await page.evaluate(()=>data.sets.length),original);
  await page.getByRole('button',{name:'Undo last review',exact:true}).click();await idle();
  assert(await page.evaluate(k=>reviewPlace.key===k||document.querySelectorAll('#matchQueue .match-queue-row').length>=2,key));
  await page.locator('#postsTab').click();
  await page.waitForFunction(()=>!busy&&!matchWorkspace.active);
  const decisions=await page.evaluate(()=>{
   const step=x=>collectionStep(x)?.action;
   const prior=reviewPlace,summary=data,normal=step({}),results=[];
   results.push(step({held_videos:75}),step({auto:{pairs:4}}),step({auto:{counts:{checking:3}}}),step({auto:{batch:{paused:true}}}));
   data={...data,state:{...data.state,revision:data.state.revision+1}};
   results.push(step({}));
   data={...data,match_stills:0,match_remaining:0,sets:[],posts:[{count:1}],individuals:[]};
   results.push(step({held_videos:1,auto:{counts:{pending:1}}}));
   data={...data,posts:[]};
   results.push(step({auto:{sources:[{url:'saved'}]}}),step({auto:{sources:[{url:'saved'}],batch:{rows:[{url:'saved',phase:'Stopped'}]}}}));
   data=summary;reviewPlace=prior;
   return [normal,...results];
  });
  assert.deepEqual(decisions,['resume','resume','duplicates','downloads','downloads','shoots',undefined,'downloads','downloads']);
  const stale=await reopen();
  await page.evaluate(async()=>{
   $('setName').value='Manual draft';await saveDraft();
  });
  await stale.evaluate(()=>refresh());
  const staleWrite=await stale.evaluate(async()=>{
   try{await saveDraft();return 'overwritten'}catch(e){return e.message}
  });
  assert.match(staleWrite,/another window/);
  assert.equal(await page.evaluate(async()=>(await api('state')).state.new_name),'Manual draft');
  await stale.close();
  assert.deepEqual(errors,[]);
  console.log('Collection resume passed. A fresh browser reopened the exact second group, dismissal advanced, Resume reopened the next group, Undo stayed available. Stale decisions and video-only holds did not restart work.');
 }finally{await browser?.close();fixture.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
