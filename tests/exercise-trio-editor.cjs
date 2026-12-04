const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
  const base=process.argv[2],get=()=>fetch(base+'/api/library').then(r=>r.json());
  const original=(await get()).sets[0], [slot,recipe]=Object.entries(original.after_hours_trios)[0];
  const browser=await chromium.launch({channel:process.argv[3]||'msedge',headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:920}});
    page.setDefaultTimeout(10000);
    const errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(base+'/library/');
    await page.locator('#naiSetsCat').click();
    await page.locator('.naiSetTile[data-set-id="'+original.id+'"]').click();
    await page.locator('#naiSetRenameBtn').click();
    const edit=page.locator('.naiTrioEditor'),preview=page.locator('.naiTrioPreview');
    const press=(outer,name)=>outer.getByRole('button',{name,exact:true}).click();
    async function open(){await page.getByRole('button',{name:'Edit Trio · '+recipe.name+' '+recipe.card_number,exact:true}).click();}
    const labels = [];
    await page.exposeFunction('recordTrioLabel', text => labels.push(text));
    await page.evaluate(() => {
      const fillText = CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText = function(text, ...args) {
        window.recordTrioLabel(String(text));
        return fillText.call(this, text, ...args);
      };
    });
    await open();
    const slots = edit.locator('.naiDuoSides button');
    await slots.first().waitFor();
    assert.equal(await slots.count(),3);
    assert.equal(await slots.locator('img').count(),3);
    const boxes = await Promise.all([slots.nth(0),slots.nth(1),slots.nth(2),edit.locator('.naiDuoLibrary')].map(el=>el.boundingBox()));
    assert(boxes.every((box,i)=>i===0 || box.x >= boxes[i-1].x+boxes[i-1].width-1));
    assert.equal(boxes[0].y,boxes[2].y);
    assert.equal(await edit.getByLabel('Card number').inputValue(),recipe.card_number);
    await press(edit,'Preview Trio');
    const faces=[];
    for(const index of ['A♣','2♥','3♠','A♣']){
      assert.equal(await preview.locator('[aria-live]').textContent(),index);
      faces.push(await preview.locator('canvas').evaluate(c=>c.toDataURL()));
      await press(preview,'Next Trio face');
    }
    const ownerName=(await get()).characters.find(c=>c.id===original.character_id).name;
    assert(labels.includes(ownerName.toUpperCase()) || labels.includes(ownerName));
    assert(!labels.some(text=>text.toLowerCase()===recipe.name.toLowerCase()));
    assert.equal(new Set(faces).size,3);assert.equal(faces[0],faces[3]);
    await press(preview,'Close');
    await press(edit,'Move later');
    await edit.getByText('Adjust selected face crop',{exact:true}).click();
    await edit.getByLabel('Zoom',{exact:true}).fill('2');
    await press(edit,'Save Trio');
    await edit.waitFor({state:'detached'});
    const saved=(await get()).sets[0].after_hours_trios[slot];
    assert.deepEqual(saved.media_ids,[recipe.media_ids[1],recipe.media_ids[0],recipe.media_ids[2]]);
    assert.deepEqual(saved.crops,{...recipe.crops,[recipe.media_ids[0]]:{...recipe.crops[recipe.media_ids[0]],zoom:2}});
    await open();await press(edit,'2♥');
    assert.equal(await edit.getByLabel('Zoom',{exact:true}).inputValue(),'2');
    page.once('dialog',d=>d.accept());await press(edit,'Remove Trio');await edit.waitFor({state:'detached'});
    await page.getByRole('button',{name:'Create Trio',exact:true}).click();
    await edit.getByLabel('Trio title').fill('Second deal');await edit.getByLabel('Card number').fill('018');
    for(const id of recipe.media_ids)await edit.locator('[data-photo-id="'+id+'"]').click();
    await page.setViewportSize({width:430,height:840});await press(edit,'Preview Trio');await press(preview,'Next face');
    await press(preview,'Close');await press(edit,'Save Trio');await edit.waitFor({state:'detached'});
    const [again]=Object.values((await get()).sets[0].after_hours_trios);
    assert.deepEqual(again.media_ids,recipe.media_ids);assert.equal(again.card_number,'018');
    assert.deepEqual(errors,[]);console.log('Verified shared fixture, three distinct canvases, immediate cycle, photo-bound crop, reorder, reopen, remove and create at phone width.');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
