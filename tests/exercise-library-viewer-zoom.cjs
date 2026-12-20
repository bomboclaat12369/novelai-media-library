// node tests/exercise-library-viewer-zoom.cjs URL CHARACTER_ID FIRST_ID SECOND_ID
// Use a disposable desktop Library with two Main originals, first 3840x2160,
// second with a saved vertical trim. Set TEST_DPR=2 for a high-density display.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
  const [base,owner,first,second]=process.argv.slice(2);
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'msedge',headless:true});
  try {
    const dpr=Number(process.env.TEST_DPR||1);
    const page=await browser.newPage({deviceScaleFactor:dpr,viewport:{width:1600,height:980}});
    page.setDefaultTimeout(5500);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const l=s=>page.locator(s), photo=id=>l('#grid .tile[data-id="'+id+'"]');
    const a=l('#stage1 > img[data-media-id]'),b=l('#stage2 > img[data-media-id]');
    const decoded=img=>img.evaluate(i=>i.decode());
    const bounds=img=>img.boundingBox();
    const wheel=async delta=>{
      await page.mouse.wheel(0,delta);
      await page.waitForTimeout(70);
    };
    await page.goto(base+'/library/');
    await l('#characterSelect option[value="'+owner+'"]').waitFor({state:'attached'});
    await l('#characterSelect').evaluate((el,value)=>{el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}))},owner);
    await photo(first).click();await decoded(a);
    const before=await bounds(a), x=Math.round(before.x+before.width*.65),y=Math.round(before.y+before.height*.48);
    const source=await a.evaluate(i=>[i.src,i.naturalWidth,i.naturalHeight]);
    await page.mouse.move(x,y);await wheel(-120);
    const after=await bounds(a);
    assert.ok(after.width>before.width+2,'wheel must enlarge the photo');
    assert.ok(Math.abs((x-before.x)/before.width-(x-after.x)/after.width)<.004,'anchor stays under cursor');
    assert.deepEqual(await a.evaluate(i=>[i.src,i.naturalWidth,i.naturalHeight]),source);
    console.log('PASS wheel on original, cursor anchor',source[1],source[2]);
    await page.mouse.move(before.x+before.width/2,before.y+before.height/2);
    for(let i=0;i<24;i++){
      if(await a.evaluate(i=>i.dataset.zoomPercent==='100'))break;
      await wheel(-120);
    }
    assert.equal(await a.getAttribute('data-zoom-percent'),'100');
    const native=await bounds(a);
    const unit=Math.min(native.width/source[1],native.height/source[2]);
    assert.ok(Math.abs(unit*dpr-1)<.001,'native dimensions');
    const clip={x:Math.floor(before.x+before.width/2)-80,y:Math.floor(before.y+before.height/2)-80,width:160,height:160};
    const actual=await page.screenshot({clip});
    const left=native.x,top=native.y;
    await a.evaluate(async(i,{left,top})=>{
      const img=document.createElement('img');
      img.src=i.src;
      img.id='nativeReference';
      img.style.cssText='position:fixed;z-index:2147483647;max-width:none;max-height:none;width:auto;height:auto;left:'+left+'px;top:'+top+'px';
      img.style.width=(i.naturalWidth/window.devicePixelRatio)+'px';
      img.style.height=(i.naturalHeight/window.devicePixelRatio)+'px';
      document.body.append(img);await img.decode();
    },{left,top});
    const expected=await page.screenshot({clip});
    await page.locator('#nativeReference').evaluate(i=>i.remove());
    assert.ok(expected.equals(actual),'native render must match the same region of the original');
    console.log('PASS original pixel comparison, DPR',dpr);
    await page.mouse.down();await page.mouse.move(x-80,y+55,{steps:4});await page.mouse.up();
    const moved=await bounds(a);
    assert.ok(Math.abs(native.x-moved.x)>1||Math.abs(native.y-moved.y)>1,'drag moves enlarged original');
    console.log('PASS native resolution and drag');
    await l('#stage2').click();await photo(second).click();await decoded(b);
    await page.waitForTimeout(200);
    const crop=await b.evaluate(i=>getComputedStyle(i).clipPath);
    assert.notEqual(crop,'none');
    const pane=await bounds(l('#stage2'));
    await page.mouse.move(pane.x+pane.width/2,pane.y+pane.height/2);
    const old=await bounds(b);await wheel(-120);
    assert.ok((await bounds(b)).width>old.width);
    assert.equal(await b.evaluate(i=>getComputedStyle(i).clipPath),crop);
    assert.equal((await bounds(a)).width,moved.width);
    await b.dblclick();
    const restored=await bounds(b);
    assert.ok(Math.abs(restored.width-old.width)<.1 && Math.abs(restored.y-old.y)<.1,'crop returns to the same fit');
    assert.equal(await b.evaluate(i=>getComputedStyle(i).clipPath),crop);
    console.log('PASS independent dual viewers and saved crop');
    const rails=l('.glRail');
    await rails.nth(1).locator('[aria-label^="Fullscreen"]').click();
    const full=l('.lightbox > img');await decoded(full);
    const fit=await bounds(full);
    await page.mouse.move(800,490);await wheel(-120);
    assert.ok((await bounds(full)).width>fit.width);
    await l('.lightClose').click();
    assert.equal(await full.count(),0);
    console.log('PASS fullscreen and close');
    const editor=l('.naiEditLibrary');
    for(const i of [1,0]){
      await rails.nth(i).locator('[aria-label^="Edit Library"]').click();
      await editor.waitFor();
      for(const key of ['naiWideViewer','undoBtn','featuredBtn','naiCropBtn']){
        assert.ok(await editor.locator('[data-viewer-command="'+key+'"]').isVisible(),key);
      }
      assert.equal(await editor.locator('[data-viewer-command=naiCropBtn]').innerText(),i?'Crop ✓':'Crop');
      assert.equal(await editor.locator('#deleteCurrentImage,#assignMediaGroup,#saveMediaCats').count(),3);
      if(i)await editor.locator('.modalFoot [data-close]').click();
      else await editor.locator('[data-viewer-command=splitBtn]').click();
    }
    console.log('PASS combined editor in each viewer and switch to single');
    await page.waitForTimeout(200);
    await photo(first).click();await decoded(a);
    const one=await bounds(a);await page.mouse.move(one.x+one.width/2,one.y+one.height/2);await wheel(-120);
    assert.ok((await bounds(a)).width>one.width);
    for(let i=0;i<4;i++)await wheel(230);
    assert.ok(Math.abs((await bounds(a)).width-one.width)<.5);
    assert.equal(await rails.locator('[aria-label^="Zoom"],[aria-label^="Viewer options"]').count(),0);
    await wheel(-120);await a.dblclick();
    assert.ok(Math.abs((await bounds(a)).width-one.width)<.5);
    await wheel(-120);assert.ok((await bounds(a)).width>one.width);
    await photo(second).click();
    await l('#stage1 > img[data-media-id="'+second+'"]').waitFor();
    assert.equal(await a.getAttribute('data-zoom-percent'),null);
    assert.deepEqual(errors,[]);
    console.log('PASS single viewer, fit, double-click and photo reset');
  }finally{await browser.close()}
})().catch(error=>{console.error('ERROR',error.stack.slice(0,560));process.exitCode=1});
