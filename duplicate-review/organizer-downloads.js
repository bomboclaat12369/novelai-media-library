// Review archive evidence without changing the open post or the collection.
(() => {
  const open = button('Downloads…', show);
  $('collectionFolders').after(open);
  const dialog = el('dialog');
  dialog.style.cssText = 'width:min(850px,93vw);height:auto;max-height:88vh;overflow:auto';
  const title = el('h2', 'Downloads');
  const roots = el('p', '', 'muted');
  const label = el('label', 'Gallery-dl archives (one path per line)');
  const paths = el('textarea');
  paths.id = 'downloadArchives';
  paths.rows = 3;
  paths.style.cssText = 'display:block;width:100%;margin:8px 0;background:var(--panel);color:inherit';
  label.htmlFor = paths.id;
  const controls = el('div', undefined, 'row');
  const browse = button('Browse…', async () => {
    try {
      const result = await api('pick-archive', {});
      if (result.path) {
        paths.value = [...new Set([...archivePaths(), result.path])].join('\n');
        clear();
      }
    } catch (e) { status.textContent = e.message; }
  });
  const check = button('Preview archive', preview, 'primary');
  const close = button('Close', () => dialog.close());
  controls.append(browse, check, close);
  const status = el('p');
  status.setAttribute('role', 'status');
  const filter = el('select');
  filter.setAttribute('aria-label', 'Archive evidence');
  const names = {located:'Located by ID', quarantined:'In quarantine', check_file:'Check file',
    ambiguous:'Ambiguous host ID', unlocated:'Review for recovery', unmapped:'Unmapped archive format'};
  const rows = el('div');
  const more = button('Show more', showMore);
  const explanation = el('p', '', 'muted');
  const source = el('input');
  source.type = 'url';
  source.id = 'downloadSource';
  source.style.cssText = 'width:100%;margin:5px 0 8px';
  const sourceLabel = el('label', 'Forum post or thread URL');
  sourceLabel.htmlFor = source.id;
  const run = button('Test one post', async () => {
    const requested = job;
    run.disabled = true;
    try {
      const state = await api('download-test', {job, url:source.value.trim(), archives:archivePaths()});
      if (job === requested) present(state);
    } catch (e) { if (job === requested) { progress.textContent = e.message; run.disabled = !report; } }
  });
  const progress = el('p', '', 'muted');
  progress.setAttribute('role', 'status');
  const recent = el('div');
  const pilot = el('details');
  pilot.append(el('summary', 'Test a source'), el('p', 'Preview your archives first. Use your existing Desktop/SMG forum session to test up to three items from one post. A thread link starts at its first post. New files stay in a separate intake.'),
    sourceLabel, source, run, progress, recent);
  let timer;
  function present(state) {
    clearTimeout(timer);
    progress.textContent = state.message;
    run.disabled = state.running || !report || !!report.issues.length;
    recent.replaceChildren();
    if (state.intake_folder) recent.append(el('p', 'Intake folder · ' + state.intake_folder));
    const states = {complete:'Saved to intake', reused:'Already verified', failed:'Failed',
      quarantined:'In quarantine', located:'Located by archive ID', recovery:'Review for recovery',
      archive_review:'Archive entry needs review', unsupported:'Unsupported source', review_streams:'Review video without audio',
      limited:'More items remain beyond the pilot limit'};
    for (const attempt of state.attempts) {
      recent.append(el('strong', attempt.post));
      for (const item of attempt.outcomes) recent.append(el('p',
        [item.position && 'Position ' + [item.position, ...(item.child || [])].join('.'), item.key || item.source,
          states[item.status] || item.status, item.error].filter(Boolean).join(' · ')));
    }
    if (state.running && dialog.open) timer = setTimeout(refresh, 3000);
  }
  async function refresh() {
    const requested = job;
    try {
      const state = await api('download-status', {job});
      if (job === requested && dialog.open) present(state);
    } catch (e) { if (requested === job) progress.textContent = e.message; }
  }
  dialog.addEventListener('close', () => clearTimeout(timer));
  dialog.append(title, roots, label, paths, controls, status, pilot, filter, explanation, rows, more);
  document.body.append(dialog);
  let job, report, filtered = [], visible = 0;
  function archivePaths() { return paths.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean); }
  function clear() {
    report = null;
    run.disabled = true;
    rows.replaceChildren();
    filter.hidden = more.hidden = true;
    explanation.textContent = '';
  }
  function show() {
    if (!data?.job) return toast('Choose a collection first.');
    if (job !== data.job) {
      job = data.job;
      clear();
      paths.value = '';
      source.value = '';
      recent.replaceChildren();
      status.textContent = '';
    }
    roots.textContent = 'Compare archives with files in ' + data.roots.join(', ');
    dialog.showModal();
    refresh();
  }
  async function preview() {
    const archives = archivePaths();
    if (!archives.length) { paths.focus(); return; }
    const requested = job;
    clear();
    check.disabled = true;
    status.textContent = 'Checking archive IDs and collection folders…';
    try {
      const result = await api('download-preview', {job, archives});
      if (requested !== job || requested !== data?.job) return;
      report = result;
      refresh();
      status.textContent = result.archive_entries.toLocaleString() + ' distinct archive entries · ' +
        result.files.toLocaleString() + ' local media paths checked.' +
        (result.partial_streams ? ' ' + result.partial_streams + ' unfinished streams.' : '') +
        (result.issues.length ? ' Incomplete scan. ' + result.issues.join(' · ') : '');
      filter.replaceChildren();
      for (const [key, name] of Object.entries(names)) {
        filter.add(new Option(name + ' (' + result.counts[key].toLocaleString() + ')', key));
      }
      filter.hidden = false;
      filter.value = result.counts.unlocated ? 'unlocated' : 'located';
      choose();
    } catch (e) { if (requested === job) status.textContent = e.message; }
    finally { check.disabled = false; }
  }
  function choose() {
    filtered = report.rows.filter(row => row.status === filter.value);
    visible = 0;
    rows.replaceChildren();
    explanation.textContent = {
      located:'A nonempty local file carries this archive ID in its filename. Content verification comes before reuse.',
      quarantined:'These IDs have a local quarantine record. Their previous duplicate decisions stay in effect.',
      check_file:'A matching file exists but needs inspection.',
      ambiguous:'The filename could belong to more than one archived host. A source link is needed to distinguish them.',
      unlocated:'These IDs have a known filename format, but no matching file was located. Files may have moved or been renamed.',
      unmapped:'These archives need more evidence to link their IDs to local files.'
    }[filter.value];
    showMore();
  }
  function showMore() {
    for (const row of filtered.slice(visible, visible + 40)) {
      const item = el('div', undefined, 'match');
      item.style.cssText = 'display:block;overflow-wrap:anywhere';
      item.append(el('strong', row.key));
      for (const copy of row.copies) item.append(el('p', copy.path, 'muted'));
      rows.append(item);
    }
    visible += 40;
    more.hidden = visible >= filtered.length;
  }
  filter.onchange = choose;
  paths.oninput = clear;
  clear();
})();
