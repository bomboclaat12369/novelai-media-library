'use strict';
const byId = id => document.getElementById(id);
const pages = new Map();
const dialog = byId('settings');
const modeToggle = byId('mode-toggle');
const picker = byId('mode-picker');
// Keep the current host while this tab, including a background tab, is using it.
let presence;
window.addEventListener('pageshow', () => connectPresence());
window.addEventListener('pagehide', () => { presence?.close(); });
let token, selected, remember = Promise.resolve();

async function session() {
  const response = await fetch('/api/session', {headers: {'X-Suite-Request': 'session'}});
  if (!response.ok) throw Error('Could not connect to the Media Suite launcher.');
  const data = await response.json();
  if (token && data.token !== token) {
    location.reload();
    throw Error('Reopening Media Suite after the launcher update.');
  }
  token = data.token;
  return data;
}
async function request(path, data) {
  const options = {method: 'POST', headers: {'X-Suite-Request': token}};
  if (data !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data);
  }
  const response = await fetch('/api/' + path, options);
  if (response.status === 403) await session();
  if (!response.ok) {
    const message = await response.json().catch(() => ({}));
    const error = Error(message.error || 'The program could not connect. Check Locations and retry.');
    error.code = message.code;
    throw error;
  }
  if (response.status !== 204) return response.json();
}

function openBattles() {
  const battle = pages.get('Battles'), library = pages.get('Library');
  if (selected !== 'Battles' || !battle.loaded) return;
  function send(owner) {
    if (selected === 'Battles' && battle.loaded)
      battle.frame.contentWindow.postMessage({type: 'suite-battles', owner}, battle.origin);
  }
  if (!library.loaded) { send(null); return; }
  const channel = new MessageChannel();
  const timer = setTimeout(() => { channel.port1.close(); send(null); }, 750);
  channel.port1.onmessage = event => {
    clearTimeout(timer); channel.port1.close();
    send(typeof event.data === 'string' ? event.data : null);
  };
  library.frame.contentWindow.postMessage({type: 'suite-owner'}, library.origin, [channel.port2]);
}

async function connect(page) {
  if (page.busy) return;
  const attempt = Symbol();
  page.busy = attempt; page.loaded = false; page.retry.hidden = true;
  if (page.repair) page.repair.hidden = true;
  page.feedback.hidden = false; page.progress.hidden = false; page.message.textContent = 'Opening ' + page.button.textContent + '…';
  try {
    const {url} = await request('open/' + page.button.id);
    if (page.busy !== attempt) return;
    page.origin = new URL(url).origin;
    const frame = document.createElement('iframe');
    frame.title = page.button.textContent;
    frame.name = 'suite-' + page.button.id;
    frame.referrerPolicy = 'origin';
    frame.allow = 'fullscreen; autoplay; clipboard-write';
    frame.setAttribute('allowfullscreen', '');
    frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-downloads allow-modals allow-popups allow-popups-to-escape-sandbox');
    frame.hidden = true;
    frame.addEventListener('load', async () => {
      if (page.frame !== frame) return;
      page.loaded = true; page.feedback.hidden = page.progress.hidden = true; frame.hidden = false;
      if (page.restoreOwner) {
        const owner = page.restoreOwner;
        delete page.restoreOwner;
        await frameMessage(page, {type:'suite-restore-owner', owner}).catch(() => {});
      }
      if (page.button.id === 'Battles') openBattles();
    });
    frame.src = url;
    page.frame?.remove(); page.frame = frame; page.panel.append(frame);
  } catch (error) {
    if (page.busy !== attempt) return;
    if (page.repair) {
      if (page.frame) page.frame.hidden = true;
      page.repair.hidden = error.code !== 'workbench_location';
    }
    page.progress.hidden = true; page.message.textContent = error.message; page.retry.hidden = false;
  } finally { if (page.busy === attempt) page.busy = false; }
}
function select(id) {
  const page = pages.get(id);
  selected = id;
  for (const other of pages.values()) {
    const active = page === other;
    other.button.setAttribute('aria-current', active ? 'page' : 'false');
    other.panel.hidden = !active;
  }
  remember = remember.catch(() => {}).then(() => request('select/' + id)).catch(error => {
    page.message.textContent = error.message; page.feedback.hidden = false;
  });
  if (!page.frame) connect(page);
  else if (id === 'Battles') openBattles();
  document.dispatchEvent(new Event('suite-pulse'));
}

for (const button of picker.querySelectorAll('nav button')) {
  const panel = document.createElement('section');
  panel.id = 'panel-' + button.id; panel.hidden = true;
  panel.setAttribute('aria-label', button.textContent);
  button.setAttribute('aria-controls', panel.id);
  const feedback = document.createElement('div'), message = document.createElement('p'), retry = document.createElement('button');
  feedback.className = 'feedback'; message.setAttribute('role','status'); retry.textContent = 'Retry'; retry.hidden = true;
  const progress = document.createElement('progress');
  progress.hidden = true;
  progress.setAttribute('aria-label', 'Opening '+button.textContent);
  const page = {button, panel, feedback, message, progress, retry};
  retry.onclick = () => connect(page);
  feedback.append(message, progress, retry); panel.append(feedback);
  if (button.id === 'Workbench') {
    page.repair = document.createElement('button');
    page.repair.textContent = 'Choose Workbench folder…'; page.repair.hidden = true;
    page.repair.onclick = () => openLocations(true);
    retry.before(page.repair);
  }
  document.querySelector('main').append(panel); pages.set(button.id, page);
  button.onclick = () => { select(button.id); picker.close(); };
}

modeToggle.onclick = () => {
  picker.showModal();
  modeToggle.setAttribute('aria-expanded', 'true');
  (pages.get(selected)?.button || byId('Library')).focus();
};
picker.onclose = () => modeToggle.setAttribute('aria-expanded', String(picker.open));
picker.onclick = event => {
  if (event.target !== picker) return;
  const box = picker.getBoundingClientRect();
  if (event.clientX < box.left || event.clientX >= box.right || event.clientY < box.top || event.clientY >= box.bottom) picker.close();
};
picker.onkeydown = event => {
  const choices = Array.from(picker.querySelectorAll('button'));
  const index = choices.indexOf(document.activeElement), count = choices.length;
  const next = {ArrowUp: (index + count - 1) % count, ArrowDown: (index + 1) % count, Home: 0, End: count - 1}[event.key];
  if (next !== undefined) { event.preventDefault(); choices[next].focus(); }
};

const fields = Array.from(dialog.querySelectorAll('input'));
const workbenchField = byId('workbenchFolder');

byId('locations').onclick = () => openLocations(false);
async function openLocations(repairWorkbench) {
  picker.close();
  byId('settings-error').textContent = '';
  let current;
  try {
    current = await session();
  } catch (error) { byId('settings-error').textContent = error.message; }
  if (tabPreparation || dialog.open) return;
  for (const field of fields) field.value = current?.locations[field.id] || '';
  byId('save-locations').disabled = !current;
  workbenchField.required = repairWorkbench;
  dialog.showModal();
  if (repairWorkbench) workbenchField.focus();
}
for (const button of dialog.querySelectorAll('[data-for]')) button.onclick = async () => {
  const input = byId(button.dataset.for);
  button.disabled = true;
  try { const result = await request('browse', input.value); if (result.path) input.value = result.path; }
  catch (error) { byId('settings-error').textContent = error.message; }
  finally { button.disabled = false; }
};
byId('cancel').onclick = () => dialog.close();
dialog.querySelector('form').onsubmit = async event => {
  event.preventDefault();
  try {
    if (workbenchField.required && !workbenchField.value.replaceAll('"', '').trim())
      throw Error('Choose the trusted Workbench installation folder.');
    const result = await request('locations', Object.fromEntries(fields.map(field => [field.id, field.value])));
    for (const id of result.changed) {
      const affected = pages.get(id);
      affected.frame?.remove(); affected.frame = null; affected.loaded = false; affected.busy = false;
    }
    dialog.close(); const page = pages.get(selected); if (!page.loaded) connect(page);
  } catch (error) { byId('settings-error').textContent = error.message; }
};
let checking = false;
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && token) session().catch(() => {});
});
setInterval(async () => {
  const page = pages.get('Workbench');
  if (tabPreparation || selected !== 'Workbench' || !page.loaded || checking || document.hidden) return;
  checking = true;
  try { if ((await request('workbench-changed')).changed) await connect(page); }
  catch { /* Recheck after the service or browser resumes. */ }
  finally { checking = false; }
}, 2500);
document.addEventListener('DOMContentLoaded', () => session().then(data => {
  const previous = restoreUpdatedTab(data);
  select(previous || (pages.has(data.lastSection) ? data.lastSection : 'Library'));
}).catch(error => {
  const first = pages.get('Library'); first.panel.hidden = false; first.message.textContent = error.message;
  first.retry.hidden = false; first.retry.onclick = () => location.reload();
}).finally(() => { modeToggle.disabled = Boolean(tabPreparation); }));
