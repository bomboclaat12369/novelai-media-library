const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES + '/playwright');

(async () => {
 const server = spawn(process.env.NAI_PYTHON || 'python3',
  ['duplicate-review/tests/serve_organizer.py', '--likely-sets', '--likely-additions'], {stdio:['ignore','pipe','inherit']});
 let browser;
 try {
  const [line] = await Promise.race([once(createInterface({input:server.stdout}), 'line'),
   once(server,'exit').then(([code]) => {throw Error('Fixture exited '+code)})]);
  const {url,ids,gap,extras} = JSON.parse(line);
  browser = await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
  const page = await browser.newPage({viewport:{width:1440,height:900}});
  page.setDefaultTimeout(10000);
  const errors=[];page.on('pageerror', e=>errors.push(e.message));
  const idle=()=>page.waitForFunction(()=>data?.job&&view&&!busy);
  await page.goto(url);await idle();
  await page.locator('#postList button').filter({hasText:/2025-01-03.*Post 3/}).click();
  await page.locator('#order').selectOption('original');await idle();
  const tile=id=>page.locator('#grid .card[data-id="'+id+'"] [data-pick]');
  await tile(ids[12]).click();await tile(ids[14]).click({modifiers:['Shift']});
  const seeds=ids.slice(12,15);
  assert.deepEqual(new Set(await page.evaluate(()=>[...selection])),new Set(seeds));
  await page.locator('#setName').fill('Studio run');await page.locator('#save').click();
  await page.waitForFunction(()=>data.sets.some(s=>s.name==='Studio Run')&&!busy);
  const set=await page.evaluate(()=>data.sets.find(s=>s.name==='Studio Run').id);
  await tile(extras[0]).click();
  const review=page.locator('#likelyGroups'),post=review.locator('.likely-post-browser');
  await page.locator('#startedSetAdditions').click();
  await review.getByRole('heading',{name:'Additions for my Sets'}).waitFor();await idle();
  assert.equal(await review.getByRole('combobox',{name:'Destination Set'}).inputValue(),set);
  assert(await review.locator('.likely-footer .primary').isDisabled());
  assert(await post.isVisible());
  await post.getByRole('combobox',{name:'Matching post'}).selectOption('forum:repost');
  const filter=review.getByRole('checkbox',{name:'Hide photos already in Sets'});
  await post.locator('figure input[value="'+gap+'"]').waitFor();
  assert.equal(await post.locator('figure').count(),3);
  await filter.check();
  await post.getByText(/2 hidden in Sets/).waitFor();await idle();
  const members=review.locator('.set-members-strip');
  assert.deepEqual(new Set(await members.locator('[data-member-id]').evaluateAll(a=>a.map(e=>e.dataset.memberId))),new Set(seeds));
  assert((await members.boundingBox()).y<(await post.boundingBox()).y);
  await members.getByRole('button').first().click();await idle();
  assert(await page.locator('#viewerSelect').isDisabled());
  await page.locator('#viewerClose').click();
  assert.equal(await post.locator('figure').count(),1);
  assert.match(await post.locator('figure label').textContent(),/#2 /);
  const gapTile=post.locator('figure').first();
  await gapTile.locator('.match-reference').click();
  await page.locator('#matchRelated').getByRole('button',{name:'Clear reference'}).waitFor();
  await gapTile.locator('input').check();
  await page.setViewportSize({width:390,height:844});
  await review.getByRole('button',{name:'Find the rest',exact:true}).click();
  const related=page.locator('#matchRelated');
  await related.getByRole('button',{name:'Clear reference'}).click();
  const visualPick=related.locator('input[value="'+extras[1]+'"]');
  await visualPick.check();
  await related.getByRole('button',{name:'Back to group'}).click();
  assert(await gapTile.locator('input').isChecked());
  await page.setViewportSize({width:1440,height:900});
  await review.getByRole('button',{name:'Checked (2)',exact:true}).click();
  await review.locator('.likely-checked input[value="'+extras[1]+'"]').click();
  assert.deepEqual(await review.locator('.likely-checked input:checked').evaluateAll(a=>a.map(e=>e.value)),[gap]);
  await page.locator('#postsTab').click();await idle();
  assert.deepEqual(await page.evaluate(()=>[...selection]),[extras[0]]);
  assert.equal(await page.locator('#grid .card[data-id="'+ids[12]+'"]').count(),0);
  assert(await page.locator('main .hide-assigned input:visible').isChecked());
  await page.locator('#startedSetAdditions').click();await idle();
  await review.getByRole('button',{name:'Approve selected (1)',exact:true}).click();
  await page.waitForFunction(([set,gap])=>!busy&&data.sets.find(s=>s.id===set).members.includes(gap),[set,gap]);
  await page.reload();await idle();
  assert.deepEqual(new Set(await page.evaluate(id=>data.sets.find(g=>g.id===id).members,set)),new Set([...seeds,gap]));
  assert(await page.locator('main .hide-assigned input:visible').isChecked());
  await page.locator('main .hide-assigned input:visible').uncheck();await idle();
  await tile(ids[12]).waitFor();
  // Enlarge the disposable Set so the second reference page contains real members.
  await page.evaluate(async({ids,set})=>{
   const assigned=new Set(data.sets.flatMap(g=>g.members));
   const more=ids.filter(id=>!assigned.has(id)).slice(0,10);
   await mutate('save',{target:set,name:'Studio Run',ids:more});
  },{ids,set});
  await page.locator('#startedSetAdditions').click();await idle();
  const strip=review.locator('.set-members-strip');
  await strip.getByRole('button',{name:'Next photos',exact:true}).click();
  assert.equal(await strip.locator('[data-member-id]').count(),2);
  const picker=review.getByRole('combobox',{name:'Destination Set'});
  await picker.selectOption('library:existing');await idle();
  await strip.getByText(/Already in Existing shoot/i).waitFor();
  assert.deepEqual(new Set(await strip.locator('[data-member-id]').evaluateAll(a=>a.map(e=>e.dataset.memberId))),
   new Set(await page.evaluate(()=>data.sets.find(g=>g.id==='library:existing').members)));
  await picker.selectOption('');await idle();
  assert.equal(await strip.count(),0);
  assert.deepEqual(errors,[]);
  console.log('Posts run, cross-post gap, original #2, Set filter, pinned visual reference, independent checks, approval and reload passed.');
 } finally {if(browser)await browser.close();server.kill()}
})().catch(error=>{console.error(error);process.exitCode=1});
