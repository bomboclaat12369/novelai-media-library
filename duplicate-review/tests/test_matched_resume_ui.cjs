const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
  const server=spawn(process.env.WORKBENCH_PYTHON||process.env.NAI_PYTHON||'python3',
    ['-B','duplicate-review/tests/serve_intake_flow.py','--paged-draft'],{stdio:['pipe','pipe','inherit']});
  let browser;
  try{
    const {value}=await createInterface({input:server.stdout})[Symbol.asyncIterator]().next();
    const {url}=JSON.parse(value);
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    const errors=[],confirmed=[];
    async function openReview(){
      const page=await browser.newPage({viewport:{width:1400,height:900}});
      page.setDefaultTimeout(10000);
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{
        if(r.url().endsWith('/confirm_matches'))confirmed.push(r.postDataJSON().ids);
      });
      await page.goto(url);
      await page.locator('#collectionNext').click();
      await page.locator('#matchedDialog .match-photo').first().waitFor();
      return page;
    }
    const first=await openReview();
    assert.equal(await first.locator('#matchedDialog .match-photo').count(),24);
    await first.getByRole('button',{name:'Keep page & next',exact:true}).click();
    await first.locator('#matchedDialog img[alt="item-25.jpg"]').waitFor();
    await first.waitForFunction(()=>!busy&&data.sets[0].auto_reviewed.length===24);
    await first.close();

    // No localStorage or transient server review token carried into the new browser context.
    const resumed=await openReview();
    const visible=resumed.locator('#matchedDialog .match-photo');
    assert.deepEqual(await visible.locator('figcaption').allTextContents(),['item-25.jpg']);
    await visible.getByRole('button',{name:'Keep',exact:true}).click();
    await resumed.waitForFunction(()=>!busy&&data.sets[0].auto_reviewed.length===25);
    assert.deepEqual(confirmed.map(ids=>ids.length),[24,1]);
    assert.equal(new Set(confirmed.flat()).size,25);
    assert.deepEqual(errors,[]);
    console.log('PASS 24 kept, collection resumed at photo 25 in a fresh browser context, each photo confirmed once.');
  }finally{
    await browser?.close();
    server.stdin.end();
    if(server.exitCode===null)await once(server,'exit');
  }
})().catch(e=>{console.error(e);process.exitCode=1});
