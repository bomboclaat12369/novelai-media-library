// Run against a disposable server with one saved Trio, a rated board and an active Trio matchup.
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

async function exercise(base, channel) {
  const library = await fetch(base+'/api/library').then(r => r.json());
  const group = library.sets.find(s => Object.keys(s.after_hours_trios || {}).length);
  const owner = group.character_id, recipe = Object.values(group.after_hours_trios)[0];
  const characterName = library.characters.find(c=>c.id===owner).name;
  const summary = () => fetch(base+'/api/battles/summary', {method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({character_id:owner})
  }).then(r => r.json());
  const before = await summary();
  const entry = before.entries.find(e => e.trio_face === 0 && e.images[0] === recipe.media_ids[0]);
  assert.deepEqual(entry.images,recipe.media_ids);
  const browser = await chromium.launch({channel,headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:960}});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(base+'/library/');
    await page.locator('#characterSelect').selectOption(owner);
    await page.locator('#naiBattlesBtn').click();
    const overall = await page.evaluate(({entry,rows}) =>
      document.getElementById('nai-media-host').shadowRoot.naiCards.ovr(entry,rows), {entry,rows:before.entries});
    assert(Number.isFinite(overall));
    assert.equal(recipe.card_number,'123');
    assert(entry.position > 0);
    async function verify(scope, index, expectedOverall=overall, number='#'+entry.position) {
      const card = scope.locator('[data-trio-ready="true"][data-trio-face="'+index+'"]');
      await card.waitFor({state:'visible'});
      const canvas = card.locator('canvas.naiTrioCanvas');
      const labels = (await canvas.getAttribute('aria-label')).split(' · ');
      assert.deepEqual(labels.filter(label=>label.startsWith('#')),number ? [number] : []);
      assert(!labels.includes('123'));
      const same = await canvas.evaluate(async (canvas,{recipe,index,expectedOverall,characterName,number}) => {
        const original = new Image();
        original.src = '/api/media/'+encodeURIComponent(recipe.media_ids[index])+'/original';
        await original.decode();
        const expected = document.createElement('canvas');
        const root = document.getElementById('nai-media-host').shadowRoot;
        await root.naiDrawTrioFace(expected,recipe,index,original,expectedOverall,characterName,number);
        return expected.toDataURL() === canvas.toDataURL();
      }, {recipe,index,expectedOverall,characterName,number});
      assert(same,'Expected saved original, crop, playing-card index, number, name and shared OVR on face '+index);
    }
    const tile = page.locator('.naiBattleArena [data-entry-id="'+entry.id+'"]');
    await verify(tile,0);
    for (const [index,label] of [[1,'2♥'],[2,'3♠'],[0,'A♣']]) {
      await tile.getByRole('button',{name:'Flip to '+label,exact:true}).click();
      await verify(tile,index);
    }
    await page.getByLabel('Show MMR').uncheck();
    await verify(tile,0,null,'');
    await page.getByLabel('Show MMR').check();
    await tile.getByRole('button',{name:'View full image'}).click();
    const light = page.getByRole('dialog',{name:'Expanded card'});
    await verify(light,0);
    for (const index of [1,2,0]) {
      await light.locator('.naiExpandedCard').press('Enter');
      await verify(light,index);
    }
    await light.getByRole('button',{name:'Close image'}).click();
    await page.getByRole('button',{name:'Leaderboard',exact:true}).click();
    const row = page.locator('.naiBattleGallery [data-entry-id="'+entry.id+'"]');
    await verify(row,0);
    for (const [index,label] of [[1,'2♥'],[2,'3♠'],[0,'A♣']]) {
      await row.getByRole('button',{name:'Flip to '+label,exact:true}).click();
      await verify(row,index);
    }
    await page.getByRole('button',{name:'Back to battles',exact:true}).click();
    const preVote = await summary();
    assert.equal(preVote.votes,before.votes);
    assert.equal(preVote.session.pair.id,before.session.pair.id);
    await tile.locator('.naiBattleChoose').click();
    await page.waitForFunction(async ({owner,n}) => {
      const state=await document.getElementById('nai-media-host').shadowRoot.naiOutfitRequest('/api/battles/summary',{character_id:owner});
      return state.votes===n+1;
    },{owner,n:before.votes});
    // Change the actual leaderboard through recorded comparisons, then refresh the open UI.
    async function act(action,details) {
      const response=await fetch(base+'/api/battles/'+action,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({character_id:owner,...details})});
      assert(response.ok);
      return response.json();
    }
    let changed=await summary(), current=()=>changed.entries.find(e=>e.id===entry.id);
    for(let i=0;i<16 && current().position===entry.position;i++){
      const opponent=changed.entries.find(e=>e.id!==entry.id);
      changed=await act('challenge',{revision:changed.revision,entry_id:entry.id,opponent_id:opponent.id});
      changed=await act('vote',{revision:changed.revision,pair_id:changed.session.pair.id,
        outcome:entry.position===1?'right':'left'});
    }
    assert.notEqual(current().position,entry.position);
    const updatedOverall=await page.evaluate(({entry,rows})=>document.getElementById('nai-media-host')
      .shadowRoot.naiCards.ovr(entry,rows),{entry:current(),rows:changed.entries});
    const refreshed=page.waitForResponse(r=>r.url().endsWith('/api/battles/cards'));
    await page.getByRole('button',{name:'Refresh',exact:true}).click();
    await refreshed;
    await page.getByRole('button',{name:'Leaderboard',exact:true}).click();
    const newNumber='#'+current().position;
    for(const [index,label] of [[0,'2♥'],[1,'3♠'],[2,'A♣']]){
      await verify(row,index,updatedOverall,newNumber);
      await row.getByRole('button',{name:'Flip to '+label,exact:true}).click();
    }
    assert.deepEqual(errors,[]);
    console.log('All three native faces matched in matchup, fullscreen and leaderboard. Flips preserved the pair and vote count; one choice added one vote.');
  } finally { await browser.close(); }
}
exercise(process.argv[2],process.argv[3]||'msedge').catch(e=>{console.error(e);process.exitCode=1;});
