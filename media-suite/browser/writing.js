'use strict';
const el = id => document.getElementById(id);
const make = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
const editors = new Map(), cards = new Map();
let token, state, activePage, serial = 0, fileText, generating = false;
const sections = new Map();
let pendingInsertion, refreshing = 0;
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
readerSetting('theme', ['warm','navy','light'], 'navy');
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
  const manuscript = kind === 'save' ? manuscriptEditor() : null;
  const node = make('div'), input = manuscript?.root || make('textarea'), conflict = make('div'), hint = make('p');
  const useMine = make('button', 'Save my version'), useSaved = make('button', 'Use saved version');
  if (!manuscript) {
    input.className = 'prose'; input.rows = 6;
    input.setAttribute('aria-label', 'Edit draft');
  }
  const valueOf = () => manuscript ? JSON.stringify(manuscript.read()) : input.value;
  const write = value => { if (manuscript) manuscript.write(JSON.parse(value)); else input.value = value; };
  conflict.className = 'conflict'; conflict.hidden = true;
  conflict.append(hint, useMine, useSaved); node.append(input, conflict);
  const saved = recovery(key), own = 'writing-recovery:' + key + ':' + tabKey;
  let base = saved?.hash || hash, currentHash = hash, currentText = text, timer, saving;
  const recovered = manuscript && saved && !saved.structured ? JSON.stringify({text:saved.text, blocks:[]}) : saved?.text;
  let dirty = Boolean(saved && recovered !== text);
  write(dirty ? recovered : text);
  function clearCopy(value) {
    for (const k of [own, saved?.id].filter(Boolean)) {
      try { if (JSON.parse(localStorage.getItem(k))?.text === value) localStorage.removeItem(k); } catch {}
    }
  }
  function remember() {
    localStorage.setItem(own, JSON.stringify({hash:base, text:valueOf(), structured:Boolean(manuscript), when:Date.now()}));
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
    const value = valueOf();
    saving = (async () => {
      const result = await api(kind, {page:id, id, hash:base, ...(manuscript ? JSON.parse(value) : {text:value})});
      base = currentHash = result.hash; currentText = value; dirty = valueOf() !== value;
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
  input.oninput = event => {
    if (manuscript && event.target.closest('.draft')) return;
    dirty = true; el('save-status').textContent = 'Saving…';
    try { remember(); } catch { warn('Browser recovery storage is full. Keep this page open until the edit saves.'); }
    queue();
  };
  function sync(newHash, newText) {
    if (saving) return;
    currentHash = newHash; currentText = newText;
    if (!dirty) { base = newHash; if (valueOf() !== newText) write(newText); }
    flag();
  }
  click(useMine, async () => { base = currentHash; flag(); await flush(); await refresh(true); });
  click(useSaved, async () => { clearCopy(valueOf()); dirty = false; sync(currentHash, currentText); await refresh(true); });
  const entry = {node, input, manuscript, flush, sync, hash:() => base, dirty:() => dirty || Boolean(saving), dispose:() => { clearTimeout(timer); editors.delete(key); }};
  editors.set(key, entry);
  flag(); if (dirty && conflict.hidden) queue();
  return entry;
}
async function flushAll() { for (const item of editors.values()) await item.flush(); }
function showPassage(node, text) {
  const lines = text.split(/\r?\n/).filter(line => line.trim().length);
  node.replaceChildren(...lines.map(line => make('p', line)));
  if (!lines.length && state.pages.length === 1) node.append(make('p', 'Start your story here, or import a TXT from Manuscript.'));
}
const pageEditor = (id = activePage) => editors.get('page-' + id);
el('story-editor').addEventListener('focusin', event => {
  const id = event.target.closest('[data-section]')?.dataset.section;
  if (id && !event.target.closest('.draft')) activePage = id;
});
click(el('edit'), async () => {
  el('navigation').hidePopover();
  await flushAll(); await refresh(true);
  const anchor = locationInStory();
  const reading = !el('story-editor').hidden;
  el('story-editor').hidden = reading; el('passage').hidden = !reading;
  el('edit').textContent = reading ? 'Edit story' : 'Reading mode';
  el('inline').disabled = el('mark').disabled = el('focus-editor').disabled = reading;
  await refresh(true);
  restoreLocation(anchor);
});
async function generate(id, instant = false, page = activePage) {
  if (generating) throw Error('A generation is already running.');
  generating = true;
  pendingInsertion = instant ? id : null;
  const source = pageEditor(page);
  el('save-status').textContent = 'Writing with Xialong…';
  try {
    const result = await api('generate', {id});
    if (result.error) warn(result.error);
    if (instant && result.phase === 'draft') {
      await flushAll(); await refresh(true);
      const job = state.jobs.find(j => j.id === id);
      if (!job || source !== pageEditor(page) || source.dirty() || job.base !== state.storyVersion || job.contextVersion !== state.contextVersion) {
        warn('The passage changed during generation. The response is saved as a draft.'); return;
      }
      await api('keep', {id, hash:job.hash});
      await refresh(true);
      const kept = state.jobs.find(j => j.id === id && j.phase === 'kept');
      if (kept && !source.dirty() && activePage === page) source.manuscript.focusAt({offset:kept.insertEnd, blockIndex:kept.blockIndex});
    }
  } finally {
    generating = false; pendingInsertion = null;
    if (el('save-status').textContent === 'Writing with Xialong…') el('save-status').textContent = '';
    await refresh(true);
  }
}
async function capturePoint() {
  const source = pageEditor(), point = source.manuscript.position();
  await flushAll();
  const hash = source.hash();
  await refresh(true);
  if (source !== pageEditor() || source.dirty() || hash !== sections.get(activePage)?.hash) throw Error('The story changed. Place the cursor again.');
  return {...point, page:activePage};
}
async function newGeneration(parentJob, inline = false) {
  if (generating) return;
  const point = inline ? await capturePoint() : {};
  if (!inline) { await flushAll(); await refresh(true); }
  await savePanel();
  if (!state.configured) { await openSettings(); el('api-token').focus(); return; }
  const instant = inline || Boolean(parentJob?.instant);
  if (parentJob?.offset != null) Object.assign(point, {offset:parentJob.offset, blockIndex:parentJob.blockIndex});
  const direction = el('direction').value.trim();
  const id = crypto.randomUUID().replaceAll('-', '');
  const page = parentJob?.page || point.page || state.pages.at(-1);
  await api('plan', {id, page, base:state.storyVersion, contextVersion:state.contextVersion, ...point, instant,
    intent:parentJob?.intent || 'continue', parent:parentJob?.id || null,
    direction:direction || parentJob?.direction || '', chatReview:parentJob?.chatReview || false});
  await generate(id, instant, page);
  if (!instant && !parentJob && cards.get(id)?.node.dataset.phase === 'draft')
    cards.get(id).node.scrollIntoView({block:'center'});
}
click(el('continue'), () => newGeneration());
click(el('inline'), () => newGeneration(null, true));
click(el('focus-editor'), () => {
  const view = pageEditor().manuscript;
  view.focusAt(view.position());
});
el('cursor-tool').onmousedown = e => e.preventDefault();
el('cursor-tool').onclick = () => el('inline').click();
click(el('mark'), async () => {
  const point = await capturePoint();
  await api('mark', {base:state.storyVersion, ...point});
  await refresh(true);
});
const recent = () => state.jobs.find(j => j.instant && j.phase === 'kept');
const undone = () => state.jobs.find(j => j.phase === 'undone' && j.base === state.storyVersion);
async function history(action, job) {
  if (!job || generating) return;
  await flushAll();
  await api(action, {id:job.id, hash:job.hash}); await refresh(true);
  pageEditor(job.page).manuscript.focusAt({offset:action === 'redo' ? job.insertEnd : job.offset, blockIndex:job.blockIndex});
}
click(el('undo'), () => history('undo-keep', recent()));
click(el('redo'), () => history('redo', undone()));
click(el('retry'), () => newGeneration(recent()));
document.addEventListener('keydown', e => {
  if (!state || e.isComposing || el('files-dialog').open) return;
  if (e.key === 'Escape' && !el('sidebar').hidden) { el('collapse').click(); return; }
  if (e.target.closest('#sidebar') && !e.altKey) return;
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && ['Home','End'].includes(e.key) &&
      e.target.matches('.manuscript-input > .prose')) {
    e.preventDefault();
    const end = e.key === 'End';
    const view = pageEditor(state.pages.at(end ? -1 : 0)).manuscript;
    const data = view.read();
    view.focusAt({offset:end ? data.text.length : 0, blockIndex:end ? data.blocks.length : 0});
    return;
  }
  let id;
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') id = e.shiftKey ? 'inline' : 'continue';
  else if (e.altKey && !e.ctrlKey) id = {z:'undo',y:'redo',r:'retry',l:'quick-lore',e:el('sidebar').hidden ? 'open-story' : 'collapse',s:'continue'}[e.key.toLowerCase()];
  if (id) { e.preventDefault(); if (!e.repeat) el(id).click(); }
});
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
    await flushAll(); await savePanel(); if (!state.configured) { await openSettings(); return; } await generate(j.id);
  }, true));
  if (j.phase === 'draft' && !stale) buttons.push(actionButton('Keep', () => change('keep'), true));
  if ((['draft','failed'].includes(j.phase) || (j.phase === 'planned' && stale)) && !(j.offset != null && stale))
    buttons.push(actionButton('Retry or revise', () => newGeneration(j)));
  if (['draft','failed','planned','review'].includes(j.phase)) buttons.push(actionButton('Set aside', () => change('dismiss')));
  if (j.phase.startsWith('dismissed-')) buttons.push(actionButton('Restore', () => change('restore-draft')));
  if (j.phase === 'kept') buttons.push(actionButton('Undo Keep', () => change('undo-keep')));
  actions.replaceChildren(...buttons);
}
// The journal still owns individual revisions. Only changed sections arrive
// on a refresh, preserving selection, local undo stacks and unsaved text elsewhere.
function render(next) {
  const switched = !state || state.pages.length !== next.pages.length ||
    next.pages.some((id,i) => id !== state.pages[i]);
  if (switched && state && Array.from(editors.values()).some(e => e.dirty())) {
    warn('The working copy changed. Your open edits are retained.'); return;
  }
  if (switched) {
    for (const e of editors.values()) e.dispose();
    sections.clear(); cards.clear();
    for (const id of ['drafts','story-editor','passage']) el(id).replaceChildren();
    for (const card of el('alternatives').querySelectorAll('.draft')) card.remove();
    activePage = next.pages.at(-1);
  }
  const prior = state; state = next;
  document.documentElement.dataset.link=next.websiteEnabled?next.link:'';
  if (prior?.link!==next.link || prior?.websiteEnabled!==next.websiteEnabled)
    window.parent.document.dispatchEvent(new Event('suite-pulse'));
  el('web-mode').value=next.websiteEnabled?'website':'api';
  el('web-open').hidden=!next.websiteStory;
  if(next.websiteStory)el('web-open').href=next.websiteStory;
  if(next.link && prior?.link!==next.link) {
    api('web-files').then(info=>{
      if(state?.link===next.link)showWebsiteFiles(info);
    }).catch(()=>warn('Could not update the private Edge files. Check the link in Advanced.'));
  }
  el('web-status').textContent=next.websiteEnabled?'Checking the linked copy…':'Using the NovelAI API.';
  el('api-token').closest('fieldset').hidden=next.websiteEnabled;
  el('manuscript').hidden = false; el('title').textContent = next.title;
  el('setup-note').hidden = next.configured; el('restore-import').hidden = !next.canRestore;
  for (const part of next.changes) {
    const entry = editor('page-' + part.id, 'save', part.id, part.hash, JSON.stringify({text:part.text, blocks:part.blocks}));
    let reader = sections.get(part.id)?.reader;
    if (!reader) {
      reader = make('div');
      reader.dataset.section = entry.node.dataset.section = part.id;
      el('story-editor').append(entry.node);
      el('passage').append(reader);
    }
    showPassage(reader, part.text);
    sections.set(part.id, {reader, hash:part.hash});
  }
  const visible = next.jobs.filter(j => j.id !== pendingInsertion && j.phase !== 'undone' && !(j.instant && j.phase === 'kept'));
  for (const [id, card] of cards) if (!visible.some(j => j.id === id) && !editors.get('draft-' + id)?.dirty()) {
    card.node.remove(); cards.delete(id); editors.get('draft-' + id)?.dispose();
  }
  visible.forEach(jobCard);
  for (const page of next.pages) {
    const entry = pageEditor(page);
    if (entry.dirty()) continue;
    const local = visible.filter(j => j.page === page);
    const inline = el('story-editor').hidden ? [] : local.filter(j =>
      j.offset != null && j.phase === 'draft' && j.base === next.storyVersion && j.contextVersion === next.contextVersion)
      .sort((a,b) => a.offset - b.offset);
    entry.manuscript.place(inline);
    for (const job of local) {
      if (inline.includes(job)) continue;
      const card = cards.get(job.id).node;
      const slot = job.phase.startsWith('dismissed-') ? el('alternatives') :
        el('story-editor').hidden ? el('drafts') : entry.node;
      if (card.parentElement !== slot) slot.append(card);
    }
  }
  el('alternatives').hidden = !el('alternatives').querySelector('.draft');
  el('undo').disabled = el('retry').disabled = !recent();
  el('redo').disabled = !undone();
  el('mark').textContent = next.mark ? 'Marked for chat' : 'Mark for chat';
  el('incoming').hidden = !visible.some(j => ['draft','planned','review'].includes(j.phase));
  if (switched) {
    el('direction').value = sessionStorage.getItem('writing-direction-' + next.pages.at(-1)) || '';
    openStory(next.pages[0]);
  }
}
async function refresh(force = false) {
  if (!force && refreshing) return;
  const ticket = ++serial;
  refreshing++;
  try {
    const revisions = Object.fromEntries(Array.from(sections, ([id,part]) => [id,part.hash]));
    const next = await api('snapshot', {revisions, version:force ? null : state?.version});
    if (ticket === serial && !next.unchanged) render(next);
  } finally { refreshing--; }
}
const locationKey = () => 'writing-location-' + state.pages[0];
const storyNode = id => el('story-editor').hidden ? sections.get(id)?.reader : pageEditor(id)?.node;
function locationInStory() {
  if (scrollY + innerHeight >= document.documentElement.scrollHeight - 3) return {end:true};
  const node = document.elementFromPoint((innerWidth - (el('sidebar').hidden ? 0 : 400)) / 2, 100)?.closest('[data-section]');
  if (!node) return null;
  const rect = node.getBoundingClientRect();
  return {id:node.dataset.section, fraction:(100 - rect.top) / Math.max(1,rect.height)};
}
function restoreLocation(anchor) {
  if (!anchor) return;
  const node = anchor.end ? storyNode(state.pages.at(-1)) : storyNode(anchor.id);
  if (!node) return;
  const rect = node.getBoundingClientRect();
  if (anchor.end) {
    const end = el('story-editor').hidden ? node : pageEditor(state.pages.at(-1)).input;
    window.scrollBy(0,end.getBoundingClientRect().bottom - innerHeight + 185);
  } else window.scrollBy(0,rect.top + rect.height * anchor.fraction - 100);
}
let scrollTimer, opening = false;
function saveLocation() {
  if (!state || opening || !innerHeight || backgroundMode()) return;
  const anchor = locationInStory();
  if (anchor) localStorage.setItem(locationKey(), JSON.stringify(anchor));
}
function openStory(first) {
  opening = true;
  let anchor;
  try { anchor = JSON.parse(localStorage.getItem(locationKey())); } catch {}
  if (!sections.has(anchor?.id)) anchor = {end:true};
  // Wait for the manuscript font before using the final document height.
  requestAnimationFrame(async () => {
    await document.fonts.ready;
    if (state.pages[0] !== first) return;
    restoreLocation(anchor);
    opening = false;
  });
}
window.addEventListener('scroll', () => {
  clearTimeout(scrollTimer); scrollTimer = setTimeout(saveLocation, 180);
}, {passive:true});
window.addEventListener('pagehide', saveLocation);
for (const id of ['beginning','ending']) click(el(id), () => {
  el('navigation').hidePopover();
  if (id === 'beginning') window.scrollTo(0,0);
  else restoreLocation({end:true});
});
click(el('incoming'), () => {
  const job = state.jobs.findLast(j => j.phase === 'draft') ||
    state.jobs.findLast(j => ['planned','review'].includes(j.phase));
  cards.get(job?.id)?.node.scrollIntoView({block:'center'});
});
el('direction').oninput = () => sessionStorage.setItem('writing-direction-' + state.pages.at(-1), el('direction').value);

let editContextVersion, panelDirty = false, bookEntries = [], panelSave;
const activePanel = () => el('sidebar').querySelector('dialog[open]');
function sliders() {
  el('randomness').value = el('temperature').value;
  el('length').value = '~ ' + Number(el('tokens').value) * 4 + ' Characters';
  el('top-k-value').value = el('top-k').disabled ? 'Off' : el('top-k').value;
  el('top-p-value').value = el('top-p').disabled ? 'Off' : el('top-p').value;
}
function searchLore() {
  const query = el('lore-search').value.trim().toLowerCase();
  const results = el('lore-results');
  results.replaceChildren();
  if (!query && document.activeElement !== el('lore-search')) return;
  for (const entry of bookEntries) {
    if (![entry.displayName, ...entry.keys, entry.text].join(' ').toLowerCase().includes(query)) continue;
    const details = make('details');
    details.append(make('summary', (entry.displayName || 'Untitled') + (entry.enabled === false ? ' · Disabled' : '')), make('p',entry.text));
    results.append(details);
  }
  if (!results.childElementCount) results.append(make('p','No matching entries.'));
}
el('lore-search').oninput = el('lore-search').onfocus = searchLore;
el('sidebar').oninput = e => {
  if (['theme','spacing','lore-search'].includes(e.target.id)) return;
  panelDirty = true;
  if (e.target.type === 'range') sliders();
};
async function savePanel() {
  if (panelSave) await panelSave;
  const panel = activePanel();
  if (!panel || !panelDirty) return;
  panelDirty = false;
  panelSave = (async () => {
    if (panel.id === 'context-dialog') {
      const saved = await api('save-context', {contextVersion:editContextVersion, memory:el('memory').value, authorsNote:el('authors-note').value,
        lorebook:await el('lore-file').files[0]?.text()});
      editContextVersion = saved.contextVersion;
    } else if (panel.id === 'settings-dialog') {
      await api('configure', {temperature:Number(el('temperature').value), outputTokens:Number(el('tokens').value),
        topK:el('top-k').disabled ? null : Number(el('top-k').value), topP:el('top-p').disabled ? null : Number(el('top-p').value),
        preset:await el('preset-file').files[0]?.text()});
    } else if (el('api-token').value) {
      await api('configure', {token:el('api-token').value, temperature:state.temperature, outputTokens:state.outputTokens});
      el('api-token').value = '';
    }
    await refresh(true);
  })();
  try { await panelSave; }
  catch (error) { panelDirty = true; throw error; }
  finally { panelSave = null; }
  if (panelDirty) await savePanel();
}
async function closePanel() {
  await savePanel();
  activePanel()?.close();
  el('sidebar').hidden = true;
  el('api-token').value = '';
}
async function openPanel(id) {
  await savePanel();
  if (id === 'context-dialog') {
    await flushAll();
    const [c, data] = await Promise.all([api('context',{page:state.page}), api('lorebook')]);
    editContextVersion = c.contextVersion; el('memory').value = c.memory; el('authors-note').value = c.authorsNote; el('lore-file').value = '';
    const names = c.entries.map(e => e.name);
    el('lore-summary').textContent = c.loreCount + ' entries. ' + (names.length ? 'Active here: ' + names.join(', ') : 'No entries match this passage.');
    bookEntries = data.book ? JSON.parse(data.book).entries : [];
    el('lore-search').value = ''; el('lore-results').replaceChildren();
    el('edit-preset').textContent = state.presetName;
  } else if (id === 'settings-dialog') {
    el('temperature').value = state.temperature; el('tokens').value = state.outputTokens;
    el('top-k').disabled = state.topK == null; el('top-k').value = state.topK ?? 1;
    el('top-p').disabled = state.topP == null; el('top-p').value = state.topP ?? 1;
    sliders();
    el('preset-file').value = ''; el('preset-name').textContent = state.presetName;
    el('preset-summary').textContent = 'Min-P ' + (state.minP ?? 'off') + ' · Presence ' + state.presencePenalty + ' · Frequency ' + state.frequencyPenalty;
  } else {
    el('api-token').value = ''; el('api-token').placeholder = state.tokenSaved ? 'Token saved · enter a replacement here' : 'Paste your NovelAI token';
    if(state.websiteStory)el('web-url').value=state.websiteStory;
    void webStatus();
    el('pilot-result').textContent = state.pilotAt ? 'Last connection test succeeded ' + new Date(state.pilotAt).toLocaleString() :
      'Generate one short railway-station sample to check your connection.';
  }
  activePanel()?.close();
  el('sidebar').hidden = false;
  for (const button of document.querySelectorAll('[data-panel]')) button.setAttribute('aria-pressed', button.dataset.panel === id);
  el(id).show(); el(id).scrollTop = 0;
}
function openSettings() { return openPanel('advanced-dialog'); }
let storyScript='';
function showWebsiteFiles(info){
  storyScript=info.script;el('web-folder').value=info.folder;el('web-install').hidden=false;
}
async function webStatus(presence=false){
  const link=document.documentElement.dataset.link;
  if(!link || (!presence && !el('advanced-dialog').open))return;
  try{
    let s;
    if (presence && navigator.locks?.query) {
      // The extension owns this origin-local lock. Report only its presence,
      // never lock IDs, tab titles, or the contents of the linked document.
      const locks=await navigator.locks.query();
      const linked=locks.held.some(item=>item.name==='suite-writing-'+link);
      s=await api('web-presence',{name:link,note:linked?'linked':'open'});
    } else s=await api('web-status');
    el('web-status').textContent=s.note;
    el('web-cancel').hidden=!s.active;
    el('web-resume').hidden=el('web-replace-label').hidden=s.phase!=='paused';
  }catch{el('web-status').textContent='Website disconnected. Check the linked copy.';}
}
setInterval(webStatus,1800);
el('web-mode').onchange=async()=>{
  const name=el('web-mode').value;
  if(name==='website' && !state.websiteStory){
    el('web-setup').open=true;el('web-url').focus();
    el('web-status').textContent='Prepare a dedicated working copy to switch from the API.';
    el('web-mode').value='api';return;
  }
  try{await api('web-mode',{name});await refresh(true);await webStatus();}
  catch(e){warn(e.message);el('web-mode').value=state.websiteEnabled?'website':'api';}
};
click(el('web-prepare'),async()=>{
  if(!el('web-confirm').checked)throw Error('Confirm that this is a replaceable duplicate first.');
  const info=await api('web-setup',{text:el('web-url').value.trim()});
  showWebsiteFiles(info);
  el('web-confirm').checked=false;await refresh(true);
});
click(el('web-copy'),async()=>{await navigator.clipboard.writeText(storyScript);el('web-copy').textContent='Copied · copy again';});
click(el('web-cancel'),async()=>{await api('web-cancel');await webStatus();});
click(el('web-resume'),async()=>{
  await api('web-resume',{name:el('web-replace').checked?'replace':'reviewed'});
  el('web-replace').checked=false;await webStatus();
});
for (const button of document.querySelectorAll('[data-panel]')) click(button, () => openPanel(button.dataset.panel));
for (const id of ['collapse','save-context','save-settings','save-token']) click(el(id),closePanel);
click(el('settings'), openSettings);
click(el('context'), () => openPanel('context-dialog'));
click(el('open-story'), () => openPanel('context-dialog'));
click(el('quick-lore'), async () => {
  await openPanel('context-dialog');
  el('lore-search').focus(); el('lore-search').scrollIntoView({block:'start'});
});
click(el('edit-preset'), () => openPanel('settings-dialog'));
click(el('pilot'), async () => {
  await savePanel(); el('pilot-result').textContent = 'Requesting one test passage from Xialong…';
  try { const result = await api('pilot'); el('pilot-result').textContent = 'Xialong replied. ' + result.text; }
  catch (e) { el('pilot-result').textContent = e.message; }
  await refresh(true);
});
for (const b of document.querySelectorAll('[data-close]')) click(b, () => b.closest('#sidebar') ? closePanel() : b.closest('dialog').close());
click(el('story-export'), () => el('export').click());
click(el('files'), () => { el('navigation').hidePopover(); el('files-dialog').showModal(); });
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
  await api('import', {base:state.storyVersion, name:el('import-file').files[0].name, text:fileText, lastLine:Number(el('last-line').value)});
  el('files-dialog').close(); fileText = null; el('import-file').value = ''; importPreview(); await refresh(true);
});
click(el('restore-import'), async () => {
  await flushAll(); await refresh(true);
  await api('restore-import', {base:state.storyVersion}); el('files-dialog').close(); await refresh(true);
});
window.addEventListener('beforeunload', event => {
  if (panelDirty || panelSave || [...editors.values()].some(e => e.dirty())) { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('message', async event => {
  if (event.origin !== location.origin || event.source !== parent || event.data?.type !== 'suite-prepare-update' || !event.ports[0]) return;
  const port = event.ports[0];
  try {
    if (generating || state?.jobs.some(j => j.phase === 'generating')) throw Error('Wait for the NovelAI generation before updating.');
    if (el('files-dialog').open || panelDirty || panelSave) throw Error('Finish the open writing dialog before updating.');
    await flushAll(); saveLocation(); port.postMessage({reload:true});
  } catch (e) { port.postMessage({reason:e.message}); } finally { port.close(); }
});
// A cold start in Library only needs the link. Leave the full editor and
// recovery buffers unopened until the user actually selects Writing.
function backgroundMode() {
  return Boolean(window.frameElement?.closest('#panel-Writing[inert]'));
}
let checkingLink = false, parked = backgroundMode(), pollTimer;
async function syncLink() {
  if (checkingLink) return;
  checkingLink = true;
  try {
    const {link} = await api('connection');
    if (!backgroundMode()) return;
    if (document.documentElement.dataset.link !== (link || '')) {
      document.documentElement.dataset.link = link || '';
      parent.document.dispatchEvent(new Event('suite-pulse'));
    }
  } catch { /* A later launcher pulse will retry. */ }
  finally { checkingLink = false; }
}
window.addEventListener('suite-leave-writing', () => {
  saveLocation();
  flushAll().catch(e => warn(e.message));
});
async function syncWriting() {
  if (backgroundMode()) return syncLink();
  try { await refresh(); } catch (e) { warn(e.message); }
}
const onPulse = () => {
  const inactive = backgroundMode(), resumed = parked && !inactive;
  parked = inactive;
  if (resumed) void poll();
  else if (inactive || document.hidden) void syncWriting();
  void webStatus(true);
};
if (parent!==window) {
  window.addEventListener('pageshow', () => parent.document.addEventListener('suite-pulse',onPulse));
  window.addEventListener('pagehide', () => parent.document.removeEventListener('suite-pulse',onPulse));
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) flushAll().catch(e => warn(e.message));
  else void syncWriting();
});
async function poll() {
  clearTimeout(pollTimer);
  await syncWriting();
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, document.hidden || backgroundMode() ? 30000 : 1400);
}

poll();
