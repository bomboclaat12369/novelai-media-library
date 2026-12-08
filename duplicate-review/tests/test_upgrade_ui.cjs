const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
const fixture=String.raw`
from test_library_workflow import VerifiedUpgrades
from app import make_server
import threading
test=VerifiedUpgrades()
test.setUp()
try:
    app=make_server(test.engine)
    threading.Thread(target=app.serve_forever,daemon=True).start()
    print('http://127.0.0.1:%d/'%app.server_port,flush=True)
    input()
    app.shutdown()
    app.server_close()
finally:
    test.tearDown()
`;
(async()=>{
  const child=spawn(process.env.WORKBENCH_PYTHON||'python',['-B','-c',fixture],{
    cwd:__dirname,stdio:['pipe','pipe','inherit']
  });
  const lines=createInterface({input:child.stdout});
  let browser;
  try{
    const [url]=await Promise.race([once(lines,'line'),once(child,'exit').then(()=>{throw Error('Fixture exited')})]);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true});
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[],requests=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(r.url().endsWith('/api/library/replace'))requests.push(r.postDataJSON())});
    await page.goto(url);
    await page.click('#previewVerified');
    await page.waitForSelector('#upgradeApply:enabled');
    assert.match(await page.textContent('#upgradeCurrentInfo'),/320 × 420/);
    assert.match(await page.textContent('#upgradeSourceInfo'),/640 × 840/);
    await page.click('#upgradeSkip');
    await page.waitForSelector('#upgradeDialog',{state:'hidden'});
    assert.equal(requests.length,0);
    assert.equal(await page.textContent('#moved'),'0');
    await page.click('#autoVerified');
    await page.click('#upgradeApply');
    await page.waitForSelector('#upgradeDialog',{state:'hidden'});
    await page.waitForSelector('#undo:enabled');
    assert.equal(requests.length,1);
    await page.click('#undo');
    await page.waitForSelector('#grid .card');
    await page.click('#previewVerified');
    await page.waitForSelector('#upgradeApply:enabled');
    assert.deepEqual(errors,[]);
    console.log('Library upgrade preview, skip, direct cleanup prompt, replacement and Undo passed.');
  }finally{
    if(browser)await browser.close();
    lines.close();child.stdin.end('\n');
  }
})().catch(e=>{console.error(e);process.exitCode=1});