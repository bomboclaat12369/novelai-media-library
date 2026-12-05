'use strict';
const el = id => document.getElementById(id);
const make = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
const editors = new Map(), cards = new Map();
let token, state, wanted = localStorage.getItem('writing-last-passage'), serial = 0, fileText, generating = false;
const tabKey = sessionStorage.getItem('writing-tab') || crypto.randomUUID();
sessionStorage.setItem('writing-tab', tabKey);

function warn(text) {
  const dialog = document.querySelector('dialog[open]');
  if (dialog) dialog.querySelector('.dialog-error').textContent = text;
  else { el('message').textContent = text; el('message').hidden = !text; }
}
function click(button, fn) {
  button.onclick = async () => {
    if (button.dataset.busy) return;
    button.dataset.busy = '1';
    try { warn(''); await fn(); }
    catch (e) { warn(e.message); }
    finally { delete button.dataset.busy; }
  };
}
async function api(action, data = {}) {
  if (!token) {
    const r = await fetch('/api/session', {headers:{'X-Suite-Request':'session'}});
    if (!r.ok) throw Error('Could not connect to the local Suite.');
    token = (await r.json()).token;
  }
  const r = await fetch('/api/writing/' + action, {method:'POST',
    headers:{'X-Suite-Request':token,'Content-Type':'application/json'}, body:JSON.stringify(data)});
  if (r.status === 403) token = null;
  const reply = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(reply.error || 'Could not complete the writing request. Your local edits are retained.');
  return reply;
}
function readerSetting(id, values, fallback) {
  const select = el(id), key = 'story-profile-reader-' + id;
  const stored = localStorage.getItem(key);
  select.value = values.includes(stored) ? stored : fallback;
  function apply() { document.documentElement.dataset[id] = select.value; }
  apply(); select.onchange = () => { apply(); localStorage.setItem(key, select.value); };
}
readerSetting('theme', ['warm','navy','light'], 'warm');
readerSetting('spacing', ['compact','roomy','extra'], 'roomy');

function recovery(key) {
  const prefix = 'writing-recovery:' + key + ':';
  const own = prefix + tabKey;
  let latest;
  for (const id of Object.keys(localStorage).filter(k => k.startsWith(prefix))) {
    try {
      const copy = {...JSON.parse(localStorage.getItem(id)), id};
      if (id === own) return copy;
      if (!latest || copy.when > latest.when) latest = copy;
    } catch {}
  }
  return latest;
}
function editor(key, kind, id, hash, text) {
  const existing = editors.get(key);
  if (existing) {
    existing.sync(hash, text);
    return existing;
  }
  const node = make('div'), input = make('textarea'), conflict = make('div'), hint = make('p');
  const useMine = make('button', 'Save my version'), useSaved = make('button', 'Use saved version');
  input.className = 'prose'; input.rows = kind === 'save' ? 16 : 6;
  input.setAttribute('aria-label', kind === 'save' ? 'Edit accepted passage' : 'Edit draft');
  conflict.className = 'conflict'; conflict.hidden = true;
  conflict.append(hint, useMine, useSaved); node.append(input, conflict);
  const saved = recovery(key), own = 'writing-recovery:' + key + ':' + tabKey;
  let base = saved?.hash || hash, currentHash = hash, currentText = text, timer, saving;
  let dirty = Boolean(saved && saved.text !== text);
  input.value = dirty ? saved.text : text;
  function clearCopy(value) {
    for (const k of [own, saved?.id].filter(Boolean)) {
      try { if (JSON.parse(localStorage.getItem(k))?.text === value) localStorage.removeItem(k); } catch {}
    }
  }
  function remember() {
    localStorage.setItem(own, JSON.stringify({hash:base, text:input.value, when:Date.now()}));
  }
  function flag() {
    conflict.hidden = !(dirty && base !== currentHash);
    if (!conflict.hidden) hint.textContent = 'Another version was saved. Your text is above. Latest saved ending: ' + currentText.slice(-280);
  }
  async function flush() {
    clearTimeout(timer);
    if (saving) await saving;
    if (!dirty) return;
    if (!conflict.hidden) throw Error('Resolve the passage edit before continuing.');
    const value = input.value;
    saving = (async () => {
      const result = await api(kind, {page:id, id, hash:base, text:value});
      base = currentHash = result.hash; currentText = value; dirty = input.value !== value;
      if (dirty) remember(); else clearCopy(value);
      el('save-status').textContent = dirty ? 'Saving…' : 'Saved on this PC';
    })();
    try { await saving; }
    catch (e) { el('save-status').textContent = 'Edit retained on this PC'; throw e; }
    finally { saving = null; }
    if (dirty) await flush();
  }
  function queue() {
    clearTimeout(timer);
    timer = setTimeout(() => flush().then(() => refresh()).catch(async e => { warn(e.message); await refresh(true).catch(() => {}); }), 650);
  }
  input.oninput = () => {
    dirty = true; el('save-status').textContent = 'Saving…';
    try { remember(); } catch { warn('Browser recovery storage is full. Keep this page open until the edit saves.'); }
    queue();
  };
  function sync(newHash, newText) {
    if (saving) return;
    currentHash = newHash; currentText = newText;
    if (!dirty) { base = newHash; if (input.value !== newText) input.value = newText; }
    flag();
  }
  click(useMine, async () => { base = currentHash; flag(); await flush(); await refresh(true); });
  click(useSaved, async () => { clearCopy(input.value); dirty = false; sync(currentHash, currentText); await refresh(true); });
  const entry = {node, input, flush, sync, hash:() => base, dirty:() => dirty || Boolean(saving), dispose:() => { clearTimeout(timer); editors.delete(key); }};
  editors.set(key, entry);
  flag(); if (dirty && conflict.hidden) queue();
  return entry;
}
async function flushAll() { for (const item of editors.values()) await item.flush(); }
function showPassage(text) {
  const lines = text.split(/\r?\n/).filter(line => line.trim().length);
  el('passage').replaceChildren(...lines.map(line => make('p', line)));
  if (!lines.length) el('passage').append(make('p', 'Start your story here, or import a TXT from Manuscript.'));
}
function showEditor() {
  const item = editor('page-' + state.page, 'save', state.page, state.hash, state.text);
  el('story-editor').replaceChildren(item.node); el('story-editor').hidden = false; el('passage').hidden = true;
  el('edit').textContent = 'Done editing'; return item;
}
click(el('edit'), async () => {
  if (el('story-editor').hidden) { showEditor().input.focus(); return; }
  await flushAll(); await refresh(true);
  el('story-editor').hidden = true; el('passage').hidden = false; el('edit').textContent = 'Edit passage';
});
async function generate(id) {
  if (generating) throw Error('A generation is already running.');
  generating = true;
  try {
    const result = await api('generate', {id});
    if (result.error) warn(result.error);
  } finally { generating = false; await refresh(true); }
}
async function newGeneration(parentJob) {
  await flushAll(); await refresh(true);
  if (!state.configured) { openSettings(); el('api-token').focus(); return; }
  const direction = el('direction').value.trim();
  const id = crypto.randomUUID().replaceAll('-', '');
  await api('plan', {id, page:state.page, base:state.storyVersion,
    intent:parentJob?.intent || 'continue', parent:parentJob?.id || null,
    direction:direction || parentJob?.direction || '', chatReview:parentJob?.chatReview || false});
  await generate(id);
}
click(el('continue'), () => newGeneration());
function actionButton(label, fn, primary = false) {
  const b = make('button', label); if (primary) b.className = 'primary'; click(b, fn); return b;
}
function jobCard(j) {
  let card = cards.get(j.id);
  if (!card) {
    const node = make('section'), heading = make('h3'), details = make('p'), slot = make('div'), note = make('p'), actions = make('div');
    node.className = 'draft'; node.dataset.job = j.id; actions.className = 'actions';
    node.append(heading, details, slot, note, actions); el('drafts').append(node);
    card = {node, heading, details, slot, note, actions}; cards.set(j.id, card);
  }
  const {node, heading, details, slot, note, actions} = card;
  const stale = j.base !== state.storyVersion || j.contextVersion !== state.contextVersion;
  const signature = JSON.stringify([j, stale, state.configured]);
  if (card.signature === signature) return;
  card.signature = signature;
  const key = 'draft-' + j.id;
  if (j.phase !== 'draft' && editors.get(key)?.dirty()) {
    note.textContent = 'This draft changed in another window. Your local edit is retained.'; return;
  }
  node.dataset.phase = j.phase;
  const titles = {planned:'Planned generation', generating:'Writing with Xialong…', review:'Awaiting chat review',
    draft:j.intent === 'revise' ? 'Proposed revision' : 'Draft continuation', kept:'Kept in the story', failed:'Generation needs attention'};
  heading.textContent = titles[j.phase] || 'Set aside';
  details.textContent = j.direction || ''; details.hidden = !j.direction;
  note.textContent = [j.error, j.note, stale && ['draft','planned'].includes(j.phase) ? 'The story or its context has changed since this request. Retry from the current passage.' : ''].filter(Boolean).join(' ');
  note.hidden = !note.textContent;
  if (j.phase === 'draft') {
    const entry = editor(key, 'save-draft', j.id, j.hash, j.text);
    if (!slot.contains(entry.node)) slot.replaceChildren(entry.node);
  } else { slot.replaceChildren(); editors.get(key)?.dispose(); }
  const buttons = [];
  const change = async action => {
    await flushAll();
    await api(action, {id:j.id, hash:editors.get(key)?.hash() || j.hash}); await refresh(true);
  };
  if (j.phase === 'planned' && !stale) buttons.push(actionButton('Generate plan', async () => {
    await flushAll(); if (!state.configured) { openSettings(); return; } await generate(j.id);
  }, true));
  if (j.phase === 'draft' && !stale) buttons.push(actionButton('Keep', () => change('keep'), true));
  if (['draft','failed'].includes(j.phase) || (j.phase === 'planned' && stale))
    buttons.push(actionButton('Retry or revise', () => newGeneration(j)));
  if (['draft','failed','planned','review'].includes(j.phase)) buttons.push(actionButton('Set aside', () => change('dismiss')));
  if (j.phase.startsWith('dismissed-')) buttons.push(actionButton('Restore', () => change('restore-draft')));
  if (j.phase === 'kept') buttons.push(actionButton('Undo Keep', () => change('undo-keep')));
  actions.replaceChildren(...buttons);
}
function render(next) {
  const switched = state?.page !== next.page;
  if (switched && state && Array.from(editors.values()).some(e => e.dirty())) {
    warn('The working copy changed. Your open edits are retained.'); return;
  }
  if (switched) {
    for (const e of editors.values()) e.dispose();
    cards.clear(); el('drafts').replaceChildren(); el('story-editor').replaceChildren();
    el('story-editor').hidden = true; el('passage').hidden = false; el('edit').textContent = 'Edit passage';
  }
  const prior = state; state = next; wanted = next.page; localStorage.setItem('writing-last-passage', wanted);
  el('manuscript').hidden = false; el('title').textContent = next.title;
  if (switched || prior.hash !== next.hash) showPassage(next.text);
  if (!el('story-editor').hidden) editors.get('page-' + next.page)?.sync(next.hash, next.text);
  else if (switched && recovery('page-' + next.page)) showEditor();
  if (switched || prior.pages.length !== next.pages.length) {
    const select = el('pages'); select.replaceChildren(...next.pages.map((id, i) => new Option('Passage ' + (i+1) + ' of ' + next.pages.length, id)));
    select.value = next.page;
  }
  const pos = next.pages.indexOf(next.page);
  el('prev').disabled = pos === 0; el('next').disabled = pos === next.pages.length - 1;
  el('setup-note').hidden = next.configured; el('restore-import').hidden = !next.canRestore;
  for (const [id, card] of cards) if (!next.jobs.some(j => j.id === id) && !editors.get('draft-' + id)?.dirty()) {
    card.node.remove(); cards.delete(id); editors.get('draft-' + id)?.dispose();
  }
  next.jobs.forEach(jobCard);
  el('incoming').hidden = !next.incomingPage && !next.jobs.some(j => j.phase === 'draft' || j.phase === 'planned' || j.phase === 'review');
  if (switched) el('direction').value = sessionStorage.getItem('writing-direction-' + wanted) || '';
}
async function refresh(force = false) {
  const ticket = ++serial;
  const next = await api('snapshot', {page:wanted, version:!force && state?.page === wanted ? state?.version : null});
  if (ticket === serial && !next.unchanged) render(next);
}
async function go(page) {
  await flushAll(); wanted = page; await refresh(true); window.scrollTo(0, 0);
}
el('pages').onchange = () => go(el('pages').value).catch(e => { el('pages').value = state.page; warn(e.message); });
click(el('prev'), () => go(state.pages[state.pages.indexOf(state.page)-1]));
click(el('next'), () => go(state.pages[state.pages.indexOf(state.page)+1]));
click(el('incoming'), async () => {
  if (state.incomingPage) await go(state.incomingPage);
  const list = el('drafts').querySelectorAll('[data-phase="draft"],[data-phase="planned"],[data-phase="review"]');
  list[list.length-1]?.scrollIntoView({block:'start'});
});
el('direction').oninput = () => sessionStorage.setItem('writing-direction-' + wanted, el('direction').value);

function openSettings() {
  el('temperature').value = state?.temperature ?? .85; el('tokens').value = state?.outputTokens ?? 192;
  el('api-token').value = ''; el('api-token').placeholder = state?.configured ? 'Token saved · enter a replacement here' : 'Paste your NovelAI token';
  el('preset-file').value = '';
  if (state) el('preset-summary').textContent = state.presetName + ' · Top-K ' + (state.topK ?? 'off') + ' · Nucleus ' + (state.topP ?? 'off')
    + ' · Min-P ' + (state.minP ?? 'off') + ' · Presence ' + state.presencePenalty + ' · Frequency ' + state.frequencyPenalty;
  el('pilot-result').textContent = state?.pilotAt ? 'Last connection test succeeded ' + new Date(state.pilotAt).toLocaleString() :
    'Generate one short railway-station sample to check your connection.';
  el('settings-dialog').showModal();
}
click(el('settings'), openSettings);
el('settings-dialog').onclose = () => { el('api-token').value = ''; };
async function configure() {
  await api('configure', {token:el('api-token').value, temperature:Number(el('temperature').value), outputTokens:Number(el('tokens').value),
    preset:await el('preset-file').files[0]?.text()});
  el('api-token').value = '';
}
click(el('save-settings'), async () => {
  await configure();
  el('settings-dialog').close(); await refresh(true);
});
click(el('pilot'), async () => {
  await configure(); el('pilot-result').textContent = 'Requesting one test passage from Xialong…';
  try { const result = await api('pilot'); el('pilot-result').textContent = 'Xialong replied. ' + result.text; }
  catch (e) { el('pilot-result').textContent = e.message; }
  await refresh(true);
});
let editContextVersion;
click(el('context'), async () => {
  const c = await api('context', {page:state.page});
  editContextVersion = c.contextVersion; el('memory').value = c.memory; el('authors-note').value = c.authorsNote; el('lore-file').value = '';
  const names = c.entries.map(e => e.name);
  el('lore-summary').textContent = c.loreCount + ' entries. ' + (names.length ? 'Active here: ' + names.join(', ') : 'No entries match this passage.');
  el('context-dialog').showModal();
});
click(el('save-context'), async () => {
  await api('save-context', {contextVersion:editContextVersion, memory:el('memory').value, authorsNote:el('authors-note').value,
    lorebook:await el('lore-file').files[0]?.text()});
  el('context-dialog').close(); await refresh(true);
});
for (const b of document.querySelectorAll('[data-close]')) b.onclick = () => b.closest('dialog').close();
click(el('files'), () => el('files-dialog').showModal());
click(el('export'), async () => {
  await flushAll();
  const file = await api('export'), url = URL.createObjectURL(new Blob([file.text], {type:'text/plain;charset=utf-8'}));
  const a = document.createElement('a'); a.href = url; a.download = file.title + '.txt'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
});
function importPreview() {
  const line = Number(el('last-line').value), lines = fileText?.replace(/\r\n?/g, '\n').split('\n') || [];
  const valid = Number.isInteger(line) && line > 0 && line <= lines.length;
  el('import').disabled = !valid; el('all-lines').disabled = !lines.length;
  el('import-preview').textContent = valid ? lines.slice(Math.max(0,line-3), line).join('\n').slice(-550) :
    (lines.length ? 'Choose an endpoint in the ' + lines.length + ' lines of this file.' : '');
}
el('import-file').onchange = async () => {
  fileText = null; el('last-line').value = '';
  try {
    const file = el('import-file').files[0];
    if (file?.size > 8*1024*1024) throw Error('Choose a TXT up to 8 MiB.');
    if (file) fileText = new TextDecoder('utf-8', {fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
  } catch (e) { warn(e.message); }
  importPreview();
};
el('last-line').oninput = importPreview;
click(el('all-lines'), () => { el('last-line').value = fileText.replace(/\r\n?/g,'\n').split('\n').length; importPreview(); });
click(el('import'), async () => {
  await flushAll(); await refresh(true);
  const result = await api('import', {base:state.storyVersion, name:el('import-file').files[0].name, text:fileText, lastLine:Number(el('last-line').value)});
  el('files-dialog').close(); fileText = null; el('import-file').value = ''; importPreview(); await go(result.page);
});
click(el('restore-import'), async () => {
  await flushAll(); await refresh(true);
  const result = await api('restore-import', {base:state.storyVersion}); el('files-dialog').close(); await go(result.page);
});
window.addEventListener('beforeunload', event => {
  if ([...editors.values()].some(e => e.dirty())) { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('message', async event => {
  if (event.origin !== location.origin || event.source !== parent || event.data?.type !== 'suite-prepare-update' || !event.ports[0]) return;
  const port = event.ports[0];
  try {
    if (generating || state?.jobs.some(j => j.phase === 'generating')) throw Error('Wait for the NovelAI generation before updating.');
    if (document.querySelector('dialog[open]')) throw Error('Finish the open writing dialog before updating.');
    await flushAll(); port.postMessage({reload:true});
  } catch (e) { port.postMessage({reason:e.message}); } finally { port.close(); }
});
async function poll() {
  try { await refresh(); } catch (e) { warn(e.message); }
  setTimeout(poll, document.hidden ? 4500 : 1400);
}
poll();
