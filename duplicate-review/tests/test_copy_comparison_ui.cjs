// Exercise the shipped modal against disposable local Workbench and Library stores.
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {createInterface}=require('node:readline');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');
const fixture=String.raw`
from test_library_workflow import VerifiedUpgrades,artwork
from test_copy_comparison import Comparison
from download_queue import DownloadQueue
from download_posts import database
from test_download_posts import receive
import auto_download,auto_duplicates
from app import make_server
from unittest.mock import patch
from pathlib import Path
import io,sys,threading
kind=sys.argv[1]
test=Comparison() if kind in ('auto','history') else VerifiedUpgrades()
test.setUp()
try:
    if kind=='move':
        artwork().resize((320,420)).save(test.source/'small.png')
        test.scan()
    if kind=='history':
        source,other=test.review()
        (test.incoming/'survivor.jpg').write_bytes(Path(other['path']).read_bytes())
        test.scan()
        group,=test.engine.groups()['groups']
        target=next(r for r in test.engine.groups(group['id'])['files'] if r['sha']==source['sha'])
        with test.engine.db() as db:
            test.engine._move_records(db,target,None)
        with patch.object(test.bulk,'recover_visual_aliases',return_value=0):
            test.bulk.start(dict(roots=[str(test.incoming)],limit=0,duplicate_mode='broad',workers=1),inventory_only=True)
            test.bulk.thread.join(30)
    if kind=='auto':
        test.work()
        job=test.bulk.current=dict(id='fixture',running=False,collection_id='bound',source_catalog={},
                                   config=dict(roots=[str(test.incoming)]))
        test.bulk.persist()
        queue=DownloadQueue(database(test.engine.state_dir,job).parent,job['collection_id'])
        queue.auto_source='https://x.com/fixture'
        auto_download.setup(queue)
        for key,quality in [('one',91),('two',79)]:
            data=io.BytesIO()
            artwork().save(data,'JPEG',quality=quality)
            receive(queue,key,123,1,key+'.jpg',data.getvalue())
        auto_duplicates.scan(queue,job,test.engine,lambda _:None,lambda:False)
    if kind in ('auto','history'):
        with patch('bulk.workbench.Workbench',return_value=test.bulk):
            app=make_server(test.engine)
    else:
        app=make_server(test.engine)
    threading.Thread(target=app.serve_forever,daemon=True).start()
    print('http://127.0.0.1:%d/'%app.server_port,flush=True)
    for command in sys.stdin:
        action=command.strip()
        if not action:break
        if action=='remove':
            test.new.unlink()
        else:
            test.store.set_needs_replacement(test.item['id'],action=='manual')
        print(action,flush=True)
    app.shutdown()
    app.server_close()
finally:
    test.tearDown()
`;

async function exercise(browser,kind){
  const child=spawn(process.env.WORKBENCH_PYTHON||'python',['-B','-c',fixture,kind],
      {cwd:__dirname,stdio:['pipe','pipe','inherit']});
  const lines=createInterface({input:child.stdout});
  const page=await browser.newPage({viewport:{width:1440,height:900}});
  page.setDefaultTimeout(12000);
  const errors=[],bodies=[],other=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{
    const path=new URL(r.url()).pathname;
    if(path==='/api/compare-copies')bodies.push(r.postDataJSON());
    else if(r.method()==='POST')other.push(path);
  });
  let review=page;
  const ready=async()=>{
    await review.waitForFunction(()=>document.querySelector('#detailStatus').textContent.startsWith('Original files checked')||
        document.querySelector('#detailStatus').hasAttribute('data-error'));
    assert.equal(await review.locator('#detailStatus[data-error]').count(),0,kind);
    const tiles=await review.locator('#detailDialog img').evaluateAll(imgs=>imgs.map(im=>({
      actual:[im.width,im.height],native:[im.naturalWidth,im.naturalHeight],blob:im.src.startsWith('blob:')
    })));
    assert.equal(tiles.length,2);
    for(const tile of tiles){assert(tile.blob);assert.deepEqual(tile.actual,tile.native);assert(Math.max(...tile.native)<=360)}
  };
  try{
    const [url]=await Promise.race([once(lines,'line'),once(child,'exit').then(()=>{throw Error('Fixture exited')})]);
    async function change(action){
      const response=once(lines,'line');
      child.stdin.write(action+'\n');
      assert.deepEqual(await response,[action]);
    }
    await page.goto(url);
    if(kind==='history'||kind==='auto'){
      await page.waitForFunction(()=>snapshot&&!polling);
      if(kind==='history'){
        await page.selectOption('#reviewQueue','history');
        await page.waitForFunction(()=>historyData?.review_status==='pending'&&members.length>=2&&!busy);
      }else{
        await page.evaluate(async()=>{
          const {screen}=await api('/api/organizer/auto-review-screen',{job:'fixture'});
          const frame=document.createElement('iframe');
          frame.dataset.autoReviewJob='fixture';frame.srcdoc=screen;
          frame.width=1300;frame.height=800;
          document.body.replaceChildren(frame);
        });
        review=await (await page.locator('iframe').elementHandle()).contentFrame();
        await review.waitForFunction(()=>typeof members!=='undefined'&&members.length===2&&!busy);
      }
      await review.click('#compare');await review.click('#compareDetail');await ready();
      assert.equal(bodies.at(-1).mode,kind);
      assert.match(await review.textContent('#detailLeftRole'),kind==='history'?/Quarantine/:/Download/);
      await page.keyboard.press('Escape');
      assert(await review.isVisible('#compareDialog'));
      await review.click('#closeCompare');
      assert(!other.some(p=>/confirm-origin|mark-origin|replace|\/undo|\/apply/.test(p)),other);
      assert.deepEqual(errors,[]);
      return;
    }
    await page.waitForFunction(()=>members.length>=2&&!busy);
    if(kind==='pair'){
      await page.click('#pairDetail');await ready();
      assert.equal(bodies.at(-1).mode,'review');
      assert.equal(bodies.at(-1).region,'center');
      assert.deepEqual(await page.locator('#detailDialog img').evaluateAll(a=>a.map(i=>i.width).sort()),[320,360]);
      await page.keyboard.press('k');await page.keyboard.press('Control+z');
      await page.keyboard.press('ArrowRight');await ready();
      assert.equal(bodies.at(-1).region,'bottom-left');
      for(const r of ['top-left','top-right','bottom-right']){
        await page.click('[data-region="'+r+'"]');await ready();
        assert.equal(bodies.at(-1).region,r);
      }
      assert.equal(await page.locator('#detailDialog [aria-pressed=true]').count(),1);
      await page.keyboard.press('Escape');
      assert(await page.locator('#detailDialog').isHidden());
      assert.equal(await page.evaluate(()=>document.activeElement.id),'pairDetail');
      assert.equal(await page.locator('#detailDialog img').count(),0);
      await page.click('#compare');
      await page.selectOption('#zoom','150');
      const before=await page.evaluate(()=>[$('leftChoice').value,$('rightChoice').value,$('zoom').value,selected.size]);
      await page.click('#compareDetail');await ready();
      await page.setViewportSize({width:670,height:555});
      await page.click('[data-region="bottom-right"]');await ready();
      assert(await page.locator('#detailDialog').evaluate(e=>e.scrollWidth<=e.clientWidth));
      await page.setViewportSize({width:1440,height:900});
      // Hold one completed response outside fetch. An old completion must not win.
      await page.evaluate(()=>{
        const original=reviewRequest;
        reviewRequest=async(...args)=>{
          const result=await original(...args);
          if(args[1]?.region==='top-right'){
            reviewRequest=original;
            await new Promise(r=>{window.finishOld=r});
          }
          return result;
        };
      });
      await page.click('[data-region="top-right"]');
      await page.waitForFunction(()=>!!window.finishOld);
      await page.click('[data-region="bottom-left"]');await ready();
      await page.evaluate(()=>window.finishOld());
      await page.waitForFunction(()=>document.querySelectorAll('#detailDialog img').length===2);
      assert((await page.locator('#detailDialog img').first().getAttribute('alt')).endsWith('bottom left detail'));
      await page.keyboard.press('Escape');
      assert(await page.locator('#compareDialog').isVisible());
      assert.equal(await page.evaluate(()=>document.activeElement.id),'compareDetail');
      assert.deepEqual(await page.evaluate(()=>[$('leftChoice').value,$('rightChoice').value,$('zoom').value,selected.size]),before);
      await page.click('#closeCompare');
      assert(!other.some(p=>/group|undo|move|replace/.test(p)),other);
    }
    await page.click('#previewVerified');
    await page.waitForSelector('#upgradeApply:enabled');
    await page.click('#upgradeDetail');await ready();
    assert.equal(bodies.at(-1).mode,'upgrade');
    assert.match(await page.textContent('#detailLeftRole'),/Current · Media Library/);
    assert.match(await page.textContent('#detailLeftSize'),/320 × 420/);
    assert.match(await page.textContent('#detailRightSize'),/640 × 840/);
    assert.equal(await page.textContent('#detailLeftCrop .detail-flag'),'Below resolution limit');
    assert.equal(await page.locator('#detailRightCrop .detail-flag').count(),0);
    if(kind==='pair'){
      for(const [action,region,label] of [['manual','top-right','Flagged for replacement'],['clear','bottom-left','Flag cleared manually']]){
        await change(action);
        await page.click('[data-region="'+region+'"]');await ready();
        assert.equal(await page.textContent('#detailLeftCrop .detail-flag'),label);
      }
    }
    await page.click('#detailClose');
    assert(await page.locator('#upgradeDialog').isVisible());
    assert.equal(await page.evaluate(()=>document.activeElement.id),'upgradeDetail');
    await page.click('#upgradeSkip');
    if(kind==='move'){
      await page.uncheck('#verifiedInclude');
      await page.click('#verifiedDetail');await ready();
      assert.equal(bodies.at(-1).mode,'move');
      await page.keyboard.press('Escape');
      assert(!await page.isChecked('#verifiedInclude'));
      assert(await page.isDisabled('#applyVerified'));
      await page.click('#closeVerified');
    }else{
      await page.click('#pairDetail');await ready();
      await change('remove');
      await page.click('[data-region="top-left"]');
      await page.waitForSelector('#detailStatus[data-error]');
      assert.equal(await page.locator('#detailDialog img').count(),0);
      assert(await page.locator('#detailRetry').isVisible());
      await page.click('#detailClose');
    }
    assert.equal(await page.textContent('#moved'),'0');
    assert(!other.some(p=>/replace|\/undo|\/apply/.test(p)),other);
    assert.deepEqual(errors,[]);
  }finally{
    await page.close();
    if(child.exitCode===null){child.stdin.end('\n');await once(child,'exit')}
    lines.close();
  }
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true});
  try{
    const modes=process.argv.slice(2);
    for(const mode of (modes.length?modes:['pair','move','history','auto'])){
      await exercise(browser,mode);
      console.log(mode+' passed');
    }
    console.log('Selected native comparison checks passed.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
