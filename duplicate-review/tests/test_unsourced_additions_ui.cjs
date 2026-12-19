const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
 const server=spawn(process.env.NAI_PYTHON||'python3',['duplicate-review/tests/serve_organizer.py','--unsourced'],{stdio:['ignore','pipe','inherit']});
 let browser;
 try{
  const lines=createInterface({input:server.stdout});
  const info=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),once(server,'exit').then(([code])=>{throw Error('Fixture exit '+code)})]));
  browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  const page=await browser.newPage({viewport:{width:1460,height:900}});
  page.setDefaultTimeout(6500);
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  const ready=()=>page.waitForFunction(()=>!busy);
  await page.goto(info.url);
  await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
  const count=await page.evaluate(()=>data.sets.length);
  await page.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
  await page.getByRole('heading',{name:'Additions for my Sets'}).waitFor();await ready();
  await page.getByRole('combobox',{name:'Suggestion range'}).selectOption('shoots');
  await page.getByRole('heading',{name:'Suggested shoots'}).waitFor();await ready();
  const panel=page.getByRole('region',{name:'Suggested shoots'});
  const group=panel.locator('.likely-suggestions input[value="'+info.ids[6]+'"]');
  for(let n=0;n<8&&!(await group.count());n++){
   await panel.getByRole('button',{name:'Next group',exact:true}).click();await ready();
  }
  await panel.getByRole('button',{name:'Possible additions (4)',exact:true}).click();
  const lane=panel.locator('.likely-additions');
  await lane.getByText('Visual matches without a post',{exact:true}).waitFor();
  assert.equal(await lane.getByRole('button',{name:'View post',exact:true}).count(),1);
  assert.doesNotMatch(await lane.innerText(),/#null|#undefined/);
  const chosen=lane.locator('input[value="'+info.ids[12]+'"]');
  assert.equal(await lane.locator('input:checked').count(),0);
  await chosen.check();
  await panel.getByRole('button',{name:/^Approve selected/}).click();
  await page.waitForFunction(n=>!busy&&data.sets.length===n+1,count);
  assert(await page.evaluate(ids=>data.sets.some(g=>g.members.includes(ids[6])&&g.members.includes(ids[12])&&!g.members.includes(ids[13])),info.ids));
  await panel.getByRole('button',{name:'Undo last review'}).click();
  await page.waitForFunction(n=>!busy&&data.sets.length===n,count);
  assert.deepEqual(errors,[]);
  console.log('Source-free additions appeared separately, unchecked, without a false post link. Explicit add and Undo passed.');
 }finally{if(browser)await browser.close();server.kill()}
})().catch(e=>{console.error(e);process.exitCode=1});
