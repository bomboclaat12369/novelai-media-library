const assert = require('node:assert/strict');
const {chromium} = require('playwright');

async function check(base, channel) {
  const lib = await fetch(base + '/api/library').then(r => r.json());
  const group = lib.sets.find(s => s.after_hours_duo);
  const [front,back] = group.after_hours_duo.media_ids;
  const [setOnly,main] = Object.values(group.after_hours_duos)[0].media_ids;
  const name = id => lib.media.find(m => m.id === id).original_name;
  const browser = await chromium.launch({channel,headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1360,height:920}});
    page.setDefaultTimeout(7000);
    await page.goto(base+'/library/');
    await page.locator('#characterSelect').selectOption(group.character_id);
    const tiles = page.locator('#grid .tile[data-id]');
    const ids = () => tiles.evaluateAll(nodes => nodes.map(n => n.dataset.id));
    const tile = id => page.locator('#grid .tile[data-id="'+id+'"]');
    const badge = id => tile(id).locator('.naiDuoBadge');
    await badge(main).waitFor();
    for(const mode of await page.locator('#sortSelect option').evaluateAll(nodes=>nodes.map(n=>n.value))){
      await page.locator('#sortSelect').selectOption(mode);
      const direction=page.locator('#sortDirectionBtn');
      for(let pass=0;pass<2;pass++){
        if(pass && await direction.isEnabled())await direction.click();
        const entries=await ids();
        assert(entries.includes(front),mode);
        assert.equal(entries.indexOf(back),entries.indexOf(front)+1,mode);
        assert(!entries.includes(setOnly),mode);
      }
    }
    for(const id of [front,back,main]){
      assert.equal(await badge(id).getAttribute('aria-label'),'Duo');
      assert.equal(await badge(id).innerText(),'');
    }
    const search=page.locator('#search');
    await search.fill(name(back));
    await tile(front).waitFor({state:'detached'});
    assert.deepEqual(await ids(),[back]);
    await search.fill('');
    await tile(main).click();
    const light=page.locator('.lightbox');
    await page.locator('#naiMemberships').getByRole('button',{name:'View Duo front'}).click();
    async function shown(id){
      const img=light.locator('img');
      await img.waitFor();
      assert.equal(await img.getAttribute('alt'),name(id));
      await img.evaluate(im=>im.decode());
    }
    await shown(setOnly);
    await light.getByRole('button',{name:'View Duo back'}).click();
    await shown(main);
    await light.locator('.lightClose').click();
    assert(await tile(main).evaluate(n=>n.classList.contains('active')));
    assert(!(await ids()).includes(setOnly));
    await page.locator('#stage1 .naiStandaloneFullscreen').click();
    await shown(main);
    await light.getByRole('button',{name:'View Duo front'}).click();
    await shown(setOnly);
    await light.locator('.lightClose').click();
    await page.locator('#naiSetsCat').click();
    await page.locator('.naiSetTile[data-set-id="'+group.id+'"]').click();
    await badge(setOnly).waitFor();
    const entries=await ids();
    assert.equal(entries.indexOf(back),entries.indexOf(front)+1);
    assert.equal(entries.indexOf(main),entries.indexOf(setOnly)+1);
    console.log('Verified Duo icons, front-first sort order, filtered pairs and Set-only partner viewing.');
  } finally {await browser.close();}
}
check(process.argv[2],process.argv[3]).catch(e=>{console.error(e);process.exitCode=1;});
