// Run against the assembled standalone. Each browser talks only to its disposable companion.
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { createHash } = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES
  ? path.join(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES, 'playwright') : 'playwright');
const catalog = require('../assets/cards/base/catalog.json');
const art = catalog.profiles['mikayla-demaiter'];
const appOrigin = 'http://127.0.0.1:8765';
const proof = process.env.NAI_PROFILE_PROOF;

async function withFixture(browser, name, check) {
  const server = spawn(process.env.NAI_TEST_PYTHON || 'python3', ['tests/serve_battles_fixture.py'], {
    env: {...process.env, NAI_RANKS_DEMO: '1', NAI_LANDSCAPE_DEMO: '1', NAI_FIXTURE_OWNER: name, NAI_FIXTURE_PORT: '0'},
    windowsHide: true
  });
  let errors = '';
  server.stderr.on('data', data => { errors = (errors + data).slice(-2000); });
  const context = await browser.newContext({ viewport: {width: 1440, height: 1100}, serviceWorkers: 'block' });
  try {
    const port = await new Promise((resolve, reject) => {
      server.on('error', reject);
      server.on('exit', code => reject(Error('Fixture exited ' + code + ' ' + errors)));
      server.stdout.on('data', data => { const match = /READY (\d+)/.exec(data); if (match) resolve(match[1]); });
    });
    const fixture = 'http://127.0.0.1:' + port;
    const state = await (await context.request.get(fixture + '/api/library')).json();
    const main = state.characters.find(person => person.name === name).profile.photos[0];
    // Intercept the app's usual localhost address, including all writes from the crop editor.
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== appOrigin) return route.abort();
      if (process.env.NAI_CARD_PHOTO && url.pathname.startsWith('/api/media/' + main + '/')) {
        return route.fulfill({path: process.env.NAI_CARD_PHOTO, contentType: 'image/jpeg'});
      }
      const headers = {...route.request().headers(), host: '127.0.0.1:' + port};
      if (headers.origin) headers.origin = fixture;
      const response = await route.fetch({url: fixture + url.pathname + url.search, headers, timeout: 60000});
      await route.fulfill({response});
    });
    const page = await context.newPage();
    const pageErrors = [];
    page.on('pageerror', err => pageErrors.push(err.message));
    await page.goto(appOrigin + '/library/');
    await page.getByText('Local library connected', {exact: true}).waitFor();
    await page.locator('#naiProfileBtn').click();
    await page.locator('.naiProfileCard .naiProfileHero').waitFor();
    await page.locator('.naiProfileTop .naiRankBadge').first().waitFor();
    await check(page);
    assert.deepEqual(pageErrors, []);
  } finally {
    await context.unrouteAll({behavior: 'ignoreErrors'});
    await context.close();
    server.kill();
  }
}

async function checkArt(card) {
  const actual = await card.evaluate(async card => {
    const photo = card.querySelector('.naiProfileHero'), jersey = card.querySelector('.naiProfileJersey');
    await Promise.all([photo.decode(), jersey.decode()]);
    const box = photo.parentElement.getBoundingClientRect(), outer = card.getBoundingClientRect();
    const bytes = Uint8Array.from(atob(jersey.src.split(',')[1]), ch => ch.charCodeAt(0));
    const hash = await crypto.subtle.digest('SHA-256', bytes);
    return {
      hash: Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2,'0')).join(''),
      canvas: [jersey.naturalWidth, jersey.naturalHeight], ratio: outer.width / outer.height,
      placement: [(box.left-outer.left)/outer.width, (box.top-outer.top)/outer.height, box.width/outer.width, box.height/outer.height],
      clickable: getComputedStyle(jersey).pointerEvents === 'none'
    };
  });
  assert.equal(actual.hash, art.sha256);
  assert.deepEqual(actual.canvas, art.canvas);
  assert.ok(Math.abs(actual.ratio - art.canvas[0]/art.canvas[1]) < .001, 'Unexpected card ratio ' + actual.ratio);
  art.photo.forEach((n,i) => assert.ok(Math.abs(n/art.canvas[i%2] - actual.placement[i]) < .001, 'Photo registration ' + actual.placement));
  assert.ok(actual.clickable);
}

// Use the displayed image, its computed crop and the very same decoded overlay at native resolution.
async function saveProof(page, card) {
  const downloaded = page.waitForEvent('download');
  await card.evaluate(async card => {
    const photo = card.querySelector('.naiProfileHero'), jersey = card.querySelector('.naiProfileJersey');
    const bounds = card.getBoundingClientRect(), box = photo.parentElement.getBoundingClientRect(), image = photo.getBoundingClientRect();
    const canvas = document.createElement('canvas');
    canvas.width = jersey.naturalWidth; canvas.height = jersey.naturalHeight;
    const scaleX = canvas.width / bounds.width, scaleY = canvas.height / bounds.height;
    const ctx = canvas.getContext('2d');
    const coords = r => [(r.left-bounds.left)*scaleX, (r.top-bounds.top)*scaleY, r.width*scaleX, r.height*scaleY];
    ctx.save(); ctx.beginPath(); ctx.rect(...coords(box)); ctx.clip();
    ctx.fillStyle = getComputedStyle(photo.parentElement).backgroundColor; ctx.fillRect(...coords(box));
    ctx.drawImage(photo,...coords(image)); ctx.restore(); ctx.drawImage(jersey,0,0);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await new Promise(resolve => canvas.toBlob(resolve)));
    link.download = 'version-b-photo-preview.png'; link.click();
  });
  await (await downloaded).saveAs(proof);
}

async function run() {
  const approved = await fs.readFile(art.art);
  assert.equal(createHash('sha256').update(approved).digest('hex'), art.sha256);
  const browser = await chromium.launch({executablePath: process.env.NAI_CHROMIUM, headless: true});
  try {
    await withFixture(browser, 'Mikayla', async page => {
      const card = page.locator('.naiProfileCard[data-profile-art]');
      const photo = card.locator('.naiProfileHero');
      await checkArt(card);
      assert.equal(await page.locator('.naiProfileRatings > div').count(), 5);
      if (proof) await saveProof(page, card);
      const main = await photo.getAttribute('data-card-media-id');
      await photo.click();
      await page.getByRole('button', {name:'Close image'}).click();
      await page.getByRole('button',{name:'Profile photo 2',exact:true}).click();
      assert.notEqual(await photo.getAttribute('data-card-media-id'), main);
      await checkArt(card);
      await page.getByRole('button',{name:'Position image',exact:true}).click();
      const editor = page.locator('.naiCardEditPreview');
      await checkArt(editor);
      await page.getByLabel('Photo framing',{exact:true}).selectOption('fill');
      await page.getByLabel('Zoom',{exact:true}).fill('1.4');
      await page.getByRole('button',{name:'Save framing',exact:true}).click();
      await editor.waitFor({state:'detached'});
      assert.equal(await photo.getAttribute('data-photo-fit'), 'fill');
      assert.match(await photo.evaluate(im => im.style.transform), /scale\(1\.4\)/);
      await page.getByRole('button',{name:'Main profile photo',exact:true}).click();
      assert.equal(await photo.getAttribute('data-card-media-id'), main);
      assert.equal(await photo.getAttribute('data-photo-fit'), 'contain');
      await page.setViewportSize({width:390,height:844});
      await checkArt(card);
      await page.getByRole('button',{name:'Profile photo 2',exact:true}).click();
      await page.getByRole('button',{name:'Position image',exact:true}).click();
      await checkArt(editor);
      assert.equal(await page.getByLabel('Zoom',{exact:true}).inputValue(), '1.4');
    });
    await withFixture(browser, 'Mikayla Jones', async page => {
      assert.equal(await page.locator('.naiProfileJersey').count(), 0);
      await page.locator('.naiProfileCard.naiCardShell > .naiCardRail').waitFor();
      assert.equal(await page.locator('.naiProfileCard > .naiCardAttributes > div').count(), 4);
    });
    await withFixture(browser, 'Mikayla', async page => {
      for (const kind of ['images','sets']) {
        const before = await page.evaluate(async kind => {
          const root = document.querySelector('#nai-media-host').shadowRoot;
          const owner = root.querySelector('#characterSelect').value;
          const board = await root.naiOutfitRequest('/api/battles/summary',{character_id:owner,kind});
          const entry = board.entries.find(row => !row.leader && !row.duo_side);
          await root.naiCards.editEdition(entry,owner,kind);
          return {id:entry.id, leader:board.entries.find(row=>row.leader)?.edition_id};
        }, kind);
        await page.getByLabel('Add an edition trait').selectOption('demaiter-jersey');
        await page.getByRole('button',{name:'Add trait',exact:true}).click();
        await page.getByLabel('Displayed frame').selectOption('demaiter-jersey');
        const preview=page.locator('.naiEditionLivePreview [data-edition="demaiter-jersey"]');
        const result=await preview.evaluate(async card=>{
          const img=card.querySelector('.naiEditionFrame'),photo=card.querySelector('.naiFramedSource');
          await Promise.all([img.decode(),photo.decode()]);
          const box=photo.parentElement.getBoundingClientRect(), outer=card.getBoundingClientRect();
          return [img.naturalWidth,img.naturalHeight,(box.left-outer.left)/outer.width,box.height/outer.height];
        });
        assert.deepEqual(result.slice(0,2),art.canvas);
        assert.ok(Math.abs(result[2]-144/1049)<.002 && Math.abs(result[3]-1000/1500)<.002);
        await page.getByRole('button',{name:'Save changes',exact:true}).click();
        await preview.waitFor({state:'detached'});
        const after=await page.evaluate(async kind=>{
          const root=document.querySelector('#nai-media-host').shadowRoot;
          return (await root.naiOutfitRequest('/api/battles/summary',{character_id:root.querySelector('#characterSelect').value,kind})).entries;
        },kind);
        assert.equal(after.find(row=>row.id===before.id).edition_id,'demaiter-jersey');
        assert.equal(after.find(row=>row.leader)?.edition_id,before.leader);
      }
    });
  } finally { await browser.close(); }
  console.log('Passed profile artwork, photo swap, full image, crop persistence, mobile and other-owner checks.');
}
run().catch(err => { console.error(err); process.exitCode=1; });
