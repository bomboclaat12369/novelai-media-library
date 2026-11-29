const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {join} = require('node:path');
const {createInterface} = require('node:readline');
let playwright;
try {
    playwright = require('playwright');
} catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND' || !process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES) throw error;
    playwright = require(join(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES, 'playwright'));
}
const {chromium} = playwright;

async function withFixture(run) {
    const server = spawn(process.env.NAI_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'),
        ['duplicate-review/tests/serve_finish_shoot.py']);
    const lines = createInterface({input: server.stdout})[Symbol.asyncIterator]();
    let stderr = '';
    let spawnError;
    server.on('error', error => { spawnError = error; });
    server.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-6000); });
    async function read() {
        const line = await lines.next();
        if (line.done) throw spawnError || Error('Fixture exited before replying.\n' + stderr);
        return JSON.parse(line.value);
    }
    try {
        const info = await read();
        await run(info, async () => {
            server.stdin.write('snapshot\n');
            return read();
        });
    } finally {
        if (!server.stdin.destroyed) server.stdin.end('\n');
    }
}

// Playwright's normal click scrolls the element into view. These controls must
// already respond to a real tap or click at their rendered viewport location.
async function clickInViewport(page, locator, touch) {
    await locator.waitFor();
    const hit = await locator.evaluate(node => {
        const box = node.getBoundingClientRect();
        const x = box.left + box.width / 2;
        const y = box.top + box.height / 2;
        const top = document.elementFromPoint(x, y);
        return {
            x, y, ok: !!top && node.contains(top) && !node.disabled,
            label: node.getAttribute('aria-label') || node.textContent.trim(),
            coveredBy: top?.id || top?.className || top?.tagName,
        };
    });
    assert(hit.ok, `Control was outside the viewport, covered, or disabled: ${JSON.stringify(hit)}`);
    if (touch) await page.touchscreen.tap(hit.x, hit.y);
    else await page.mouse.click(hit.x, hit.y);
}

function button(scope, name) {
    return scope.getByRole('button', {name, exact: typeof name === 'string'});
}

function photo(scope, id) {
    return scope.getByRole('tabpanel').locator(`[data-photo-id="${id}"] .shoot-preview`);
}

function galleryPhoto(page, id) {
    return page.locator(`#grid .card[data-id="${id}"]`);
}

function viewTab(review, name) {
    return review.getByRole('tab', {name, exact: typeof name === 'string'});
}

async function openPost(page, label, mobile = false) {
    const browse = button(page, 'Browse posts & Sets');
    if (mobile) await clickInViewport(page, browse, true);
    await button(page.locator('#postList'), label).click();
    await page.locator('#title').getByText(label).waitFor();
}

async function openViewer(page, id) {
    await galleryPhoto(page, id).getByRole('img').click();
    await page.locator('#viewer').waitFor();
}

function assertSourceIntegrity(snapshot, info) {
    assert.deepEqual(snapshot.selection, [info.other]);
    assert.deepEqual(snapshot.sets['Held Shoot'], info.initial['Held Shoot']);
    assert.equal(snapshot.sourceRecordsIntact, true);
    assert.equal(snapshot.orderIntact, true);
    assert.equal(snapshot.filesIntact, true);
}

async function reviewFromGallery(page, info, run) {
    const mobile = run.mobile;
    const initial = await run.snapshot();
    assert.deepEqual(initial.selection, []);
    assert.equal(initial.sets['Held Shoot'].held, true);

    await page.goto(info.url);
    await page.locator('#grid .card').first().waitFor();
    await openPost(page, /2025-01-02 · Post 2/, mobile);
    await galleryPhoto(page, info.other).getByRole('button', {name: 'Select', exact: true}).click();
    await page.locator('#selectionCount').getByText('1 selected', {exact: true}).waitFor();
    await openPost(page, new RegExp(info.largeLabel), mobile);
    assert.equal(await page.getByRole('combobox', {name: 'Image order'}).inputValue(), 'similar');
    const focus = info.ids[1500];
    assert.equal(await page.locator('#grid .card').first().getAttribute('data-id'), focus);
    const viewer = page.locator('#viewer');
    const entry = button(viewer, 'Finish this shoot');
    const review = page.getByRole('dialog', {name: 'Finish this shoot', exact: true});
    if (mobile) {
        assert.equal(await page.locator('#grid .card.selected').count(), 0);
        const launch = page.locator('#finishShootLaunch');
        await launch.getByText('Start from a photo in this post', {exact: true}).waitFor();
        await clickInViewport(page, launch.locator('#finishShootEntry'), true);
        await launch.getByText('Choose a starting photo in this post', {exact: false}).waitFor();
        const startingPhoto = button(galleryPhoto(page, focus), 'Start from Photo 1500.png');
        await clickInViewport(page, startingPhoto, true);
        const recognized = review.getByRole('tabpanel').locator('.shoot-focus[data-position="1500"]');
        await recognized.waitFor();
        assert.equal(await recognized.getAttribute('data-photo-id'), focus);
        await viewTab(review, 'Selected (1)').waitFor();
        await clickInViewport(page, button(review, 'Close'), true);
    }
    await clickInViewport(page, galleryPhoto(page, focus).getByRole('img'), mobile);
    let failed = false;
    if (!mobile) {
        // Exercise the visible retry on a failed read before collecting the approvals.
        await page.route('**/api/organizer/finish-shoot', async route => {
            if (!failed && route.request().postDataJSON()?.focus_id === focus) {
                failed = true;
                await route.fulfill({status: 503, json: {error: 'Disposable read interrupted'}});
            } else await route.fallback();
        });
    }
    await clickInViewport(page, entry, mobile);
    if (!mobile) {
        await review.getByText('Disposable read interrupted', {exact: true}).waitFor();
        await button(review, 'Retry').click();
    }
    await viewTab(review, 'Original post').waitFor();
    assert.equal(await viewTab(review, 'Original post').getAttribute('aria-selected'), 'true');
    await review.locator('[data-position="1500"].shoot-focus').waitFor();
    const focusImage = review.locator('[data-position="1500"].shoot-focus img');
    await focusImage.waitFor();
    assert.equal(await focusImage.evaluate(node => getComputedStyle(node).objectFit), 'contain');
    await focusImage.evaluate(node => node.decode());
    await review.getByText(/of 3,072/).waitFor();
    await review.getByText('Recognized photo · #1500', {exact: true}).waitFor();
    await review.getByText('Marked as a mixed post', {exact: true}).waitFor();
    if (!mobile) {
        await clickInViewport(page, viewTab(review, 'Original post'), false);
        await page.keyboard.press('ArrowRight');
        const other = viewTab(review, 'Other posts');
        assert.equal(await other.getAttribute('aria-selected'), 'true');
        assert(await other.evaluate(node => node === document.activeElement));
        await page.keyboard.press('ArrowLeft');
        assert.equal(await viewTab(review, 'Original post').getAttribute('aria-selected'), 'true');
    }

    const destination = review.getByRole('combobox', {name: /Destination Set/i});
    if (!mobile) {
        await destination.selectOption({label: 'Range Destination'});
        await button(review, /^Add to Set$/).waitFor();
        await clickInViewport(page, viewTab(review, 'Selected (1)'), mobile);
        await photo(review, focus).click();
        await review.getByRole('tabpanel').getByText(/No photos selected/).waitFor();
        assert(await button(review, /Add to Set$/).isDisabled());
        await destination.selectOption({label: 'New draft Set'});
        await button(review, /^Create Set$/).waitFor();
        await clickInViewport(page, viewTab(review, 'Original post'), mobile);
    }
    await clickInViewport(page, button(review, 'Select a range'), mobile);
    const removedPosition = mobile ? 1498 : 1499;
    const removed = info.ids[removedPosition];
    const originalName = `Photo ${removedPosition}.png`;
    const originalTile = review.getByRole('tabpanel').locator(`[data-photo-id="${removed}"]`);
    await originalTile.getByText(originalName, {exact: true}).waitFor();
    await photo(review, info.ids[1497]).click();
    const jump = review.getByRole('spinbutton', {name: /Original post photo position|Jump to photo/i});
    await jump.fill('1608');
    await button(review, /^(Go|Jump)$/).click();
    await photo(review, info.ids[1610]).click();
    const exception = info.ids[1609];
    const held = info.ids[1532], covered = info.ids[1542], droppedFirst = mobile ? null : info.ids[1497];
    const chosen = Object.entries(info.ids)
        .filter(([, id]) => ![removed, exception, held, covered, droppedFirst].includes(id))
        .map(([, id]) => id);
    await review.getByText(/#1497–#1610 · 112 included · 2 unavailable, covered, held or copies/).waitFor();
    await photo(review, exception).click();
    await review.getByText(/#1497–#1610 · 111 included.*1 removed/).waitFor();
    if (!mobile) {
        // Retain the deliberate exception when the start of the range changes.
        await button(review, 'Select a range').click();
        await button(review, 'Back to recognized photo').click();
        await photo(review, info.ids[1498]).click();
        await jump.fill('1608');
        await button(review, 'Go').click();
        await photo(review, info.ids[1610]).click();
        await review.getByText(/#1498–#1610 · 110 included.*1 removed/).waitFor();
    }
    assert.equal(await photo(review, removed).count(), 0);

    await clickInViewport(page, viewTab(review, 'Other posts'), mobile);
    await review.getByRole('heading', {name: new RegExp(info.followLabel)}).waitFor();
    const [match, decoy] = info.candidates;
    const matchPhoto = photo(review, match);
    const decoyPhoto = photo(review, decoy);
    await decoyPhoto.waitFor();
    assert.equal(await decoyPhoto.getAttribute('aria-pressed'), 'false');
    await clickInViewport(page, matchPhoto, mobile);
    assert.equal(await matchPhoto.getAttribute('aria-pressed'), 'true');
    assert.equal(await decoyPhoto.getAttribute('aria-pressed'), 'false');
    await clickInViewport(page, viewTab(review, /^Selected(?:\s|$)/), mobile);
    const offPage = photo(review, removed);
    await offPage.waitFor();
    const selectedTile = review.getByRole('tabpanel').locator(`[data-photo-id="${removed}"]`);
    await selectedTile.getByText(originalName, {exact: true}).waitFor();
    assert.equal(await selectedTile.getAttribute('data-position'), String(removedPosition));
    await clickInViewport(page, offPage, mobile);
    await offPage.waitFor({state: 'detached'});
    await viewTab(review, `Selected (${chosen.length + 1})`).waitFor();

    let setName = 'Range Destination';
    if (mobile) {
        setName = 'Mobile Range';
        const nameField = review.getByRole('textbox', {name: /New shoot Set name/i});
        await clickInViewport(page, nameField, mobile);
        await nameField.fill(setName);
    } else {
        await destination.selectOption({label: 'Range Destination'});
    }
    const sent = [];
    await page.route('**/api/organizer/finish-shoot-action', async route => {
        const body = route.request().postDataJSON();
        if (body.action !== 'add') return route.fallback();
        sent.push(body);
        if (mobile || sent.length > 1) return route.fallback();

        // The server commits successfully. Only this response is lost.
        const response = await route.fetch();
        assert.equal(response.status(), 200);
        await route.abort();
    });
    const priorMembers = mobile ? [] : info.initial[setName].members;
    const approve = button(review, mobile ? /Create Set$/ : /Add to Set$/);
    await approve.waitFor();
    await clickInViewport(page, approve, mobile);
    if (!mobile) await clickInViewport(page, button(review, 'Retry'), mobile);
    await review.getByText(new RegExp(`saved in .${setName}.`, 'i')).first().waitFor();
    assert.equal(sent.length, mobile ? 1 : 2);
    if (!mobile) assert.deepEqual(sent[0], sent[1]);

    const saved = await run.snapshot();
    assertSourceIntegrity(saved, info);
    if (mobile) assert.deepEqual(saved.sets['Range Destination'], info.initial['Range Destination']);
    else assert.equal(saved.sets[setName].id, info.initial[setName].id);
    assert.deepEqual(new Set(saved.sets[setName].members), new Set([...priorMembers, ...chosen, match]));
    assert.equal(saved.sets[setName].members.length, priorMembers.length + chosen.length + 1);

    await button(review, /Undo last shoot action|^Undo$/).click();
    await review.getByText('Undid the last shoot action.').waitFor();
    const undone = await run.snapshot();
    assertSourceIntegrity(undone, info);
    assert.deepEqual(undone.sets, info.initial);
    await button(review, 'Close').click();
    assert(await viewer.isVisible());
    await button(viewer, 'Close').click();
    await page.locator('#title').getByText(info.largeLabel, {exact: true}).waitFor();
    assert.equal(await page.locator('#selectionCount').textContent(), '1 selected');
    assert.equal(await page.locator('#setName').inputValue(), '');
    if (mobile) await verifySetEntry(page, info, run.snapshot);
    else await verifyOtherEntryPaths(page, info);
    console.log(`Finish this shoot ${mobile ? '390x844 touch' : '1280x720 desktop'}: source #1500 in 3,072 photos, exact cross-page selection, saved ${chosen.length + 1} photos, preserved sources, basket and held Set, then undid the change.`);
}

async function verifySetEntry(page, info, snapshot) {
    await clickInViewport(page, button(page, 'Browse posts & Sets'), true);
    await clickInViewport(page, button(page.locator('#shootOrganizerNav'), 'Sets'), true);
    await button(page.locator('#postList'), /^Range Destination/).click();
    await page.locator('#title').getByText('Range Destination', {exact: true}).waitFor();
    await clickInViewport(page, page.locator('#finishShootEntry'), true);
    const review = page.getByRole('dialog', {name: 'Finish this shoot', exact: true});
    const destination = review.getByRole('combobox', {name: /Destination Set/i});
    const prior = info.initial['Range Destination'];
    assert.equal(await destination.inputValue(), prior.id);
    assert.equal(await viewTab(review, 'Other posts').getAttribute('aria-selected'), 'true');
    await clickInViewport(page, viewTab(review, 'Original post'), true);
    const recognized = review.getByRole('tabpanel').locator('.shoot-focus');
    await recognized.waitFor();
    assert(prior.members.includes(await recognized.getAttribute('data-photo-id')));
    await clickInViewport(page, viewTab(review, 'Selected (0)'), true);
    await review.getByRole('tabpanel').getByText(/No photos selected/).waitFor();
    assert(await button(review, 'Add to Set').isDisabled());
    await button(review, 'Close').click();
    assertSourceIntegrity(await snapshot(), info);
}

async function verifyOtherEntryPaths(page, info) {
    const focus = info.ids[1500];
    const review = page.getByRole('dialog', {name: 'Finish this shoot', exact: true});
    const viewer = page.locator('#viewer');
    const entry = button(viewer, 'Finish this shoot');
    await galleryPhoto(page, focus).getByRole('button', {name: 'Select', exact: true}).click();
    await openPost(page, /2025-01-01 · Post 1/);
    await page.locator('#reviewSelection').click();
    const basket = page.locator('#selectedPhotos');
    await button(basket, /Inspect (?:Photo 1500|A focus)\.png/).click();
    await entry.click();
    const source = review.getByRole('combobox', {name: 'Original source post'});
    await source.waitFor();
    assert.equal(await review.locator('.shoot-focus').count(), 0);
    await source.selectOption(info.copyPost);
    await review.locator('.shoot-focus[data-position="1"]')
        .getByText('Alternate post name.png', {exact: true}).waitFor();
    await source.selectOption(info.largePost);
    await review.locator('.shoot-focus[data-position="1500"]')
        .getByText('Photo 1500.png', {exact: true}).waitFor();
    await button(review, 'Close').click();
    await button(viewer, 'Close').click();
    await button(basket, 'Back to organizer').click();

    await openPost(page, /2025-01-03 · Post 3/);
    await openViewer(page, info.member);
    await entry.click();
    const destination = review.getByRole('combobox', {name: /Destination Set/i});
    await destination.waitFor();
    assert.equal(await destination.inputValue(), info.initial['Range Destination'].id);
    await review.getByText('More actions', {exact: true}).click();
    await button(review, 'Shoot inbox').click();
    const inbox = page.getByRole('dialog', {name: 'Shoot inbox', exact: true});
    await button(inbox, /Existing Shoot/i).click();
    assert.equal(await viewTab(review, 'Other posts').getAttribute('aria-selected'), 'true');
    await clickInViewport(page, viewTab(review, 'Original post'), false);
    const inboxFocus = review.locator('.shoot-focus');
    await inboxFocus.waitFor();
    assert.notEqual(await inboxFocus.getAttribute('data-photo-id'), info.member);
    assert.equal(await destination.inputValue(), 'library:existing');
    await button(review, 'Close').click();
    await button(viewer, 'Close').click();

    await page.locator('#setName').fill('Separate active draft');
    await openViewer(page, info.member);
    await entry.click();
    await destination.waitFor();
    assert.equal(await destination.inputValue(), '');
    assert.equal(await review.getByRole('textbox', {name: /New shoot Set name/i}).inputValue(), 'Separate active draft');
    await button(review, 'Close').click();
    await button(viewer, 'Close').click();
    await page.locator('#shootInbox').click();
    await button(inbox, /Range Destination/).waitFor();
    await button(inbox, 'Close').click();
}

(async () => {
    const browser = await chromium.launch({executablePath: process.env.NAI_CHROMIUM, headless: true,
        args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', '--disable-background-networking']});
    try {
        for (const mobile of [false, true]) {
            await withFixture(async (info, snapshot) => {
                const viewport = mobile ? {width: 390, height: 844} : {width: 1280, height: 720};
                const context = await browser.newContext({viewport, isMobile: mobile, hasTouch: mobile});
                try {
                    const origin = new URL(info.url).origin;
                    await context.route('**/*', route =>
                        new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
                    const page = await context.newPage();
                    const errors = [];
                    page.on('pageerror', error => errors.push(error.message));
                    page.setDefaultTimeout(22000);
                    try {
                        await reviewFromGallery(page, info, {mobile, snapshot});
                    } catch (error) {
                        if (process.env.NAI_FINISH_SHOOT_FAILURE_SCREENSHOTS) {
                            const label = mobile ? 'mobile' : 'desktop';
                            await page.screenshot({path: join(process.env.NAI_FINISH_SHOOT_FAILURE_SCREENSHOTS, label + '.png')});
                        }
                        throw error;
                    }
                    assert.deepEqual(errors, []);
                } finally {
                    await context.close();
                }
            });
        }
    } finally {
        await browser.close();
    }
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
