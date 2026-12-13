// A temporary contact sheet in the existing viewer pane. The normal slot DOM stays mounted.
(() => {
  const root = document.getElementById('nai-media-host')?.shadowRoot;
  if (!root?.naiLibraryMenu) return;
  const viewer = root.querySelector('.panel.left');
  const pageSize = 8;
  let current = null;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  const style = element('style');
  style.textContent = `
    .setViewerPreview {position:absolute;inset:0;z-index:101;display:flex;flex-direction:column;min-width:0;background:#090c1b;color:#f1f1ff}
    .setPreviewBar {display:flex;align-items:center;gap:12px;flex-wrap:wrap;min-height:55px;box-sizing:border-box;padding:8px 12px;background:#151932}
    .setPreviewBar strong {min-width:0;flex:1 1 10em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:650 15px system-ui}
    .setPreviewBar output {color:#bbc2e3;font:12px system-ui;font-variant-numeric:tabular-nums}
    .setPreviewBar button {font:600 12px system-ui;white-space:nowrap;padding:7px 10px}
    .setPreviewBar button[hidden] {display:none}
    .setPreviewSheets {flex:1;display:flex;min-height:0;gap:4px;padding:4px}
    .setPreviewSheet {display:grid;flex:1;min-width:0;min-height:0;grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:minmax(0,1fr);gap:3px}
    .setPreviewSheet[data-count="1"],.setPreviewSheet[data-count="2"] {grid-template-columns:minmax(0,1fr)}
    .setPreviewSheet figure {position:relative;display:grid;place-items:center;min-width:0;min-height:0;margin:0;overflow:hidden;background:#111426}
    .setPreviewSheet img {width:100%;height:100%;min-height:0;object-fit:contain}
    .setPreviewSheet figcaption {position:absolute;bottom:5px;left:6px;background:#080b1bd9;color:#eceeff;border-radius:4px;padding:2px 6px;font:11px system-ui}
    .setPreviewEmpty {margin:auto;text-align:center;color:#b8bfdc}
  `;
  root.append(style);

  function close(restoreFocus = false) {
    if (!current) return;
    const { panel, controller, trigger, covered, playing } = current;
    clearTimeout(current.warmTimer);
    current = null;
    controller.abort();
    panel.remove();
    for (const node of covered) node.inert = false;
    for (const { video, source } of playing) {
      if (video.isConnected && video.currentSrc === source) video.play().catch(() => {});
    }
    if (restoreFocus && trigger.isConnected) trigger.focus({ preventScroll: true });
  }

  function previewUrl(photo, count) {
    const url = new URL('/api/media/' + encodeURIComponent(photo.id) + '/thumb', location.href);
    const width = viewer.clientWidth / (count <= 4 ? 2 : 4);
    url.searchParams.set('size', Math.max(256, Math.min(1024, Math.ceil(width * devicePixelRatio))));
    return root.naiVersionMediaUrl(url);
  }

  function draw() {
    clearTimeout(current.warmTimer);
    const { photos, start, sheets, previous, next, range } = current;
    const batch = photos.slice(start, start + pageSize);
    const end = start + batch.length;
    range.textContent = batch.length ? (batch.length === 1 ? end : (start + 1) + '–' + end) + ' of ' + photos.length : '0 photos';
    previous.disabled = start === 0;
    next.disabled = end >= photos.length;
    previous.hidden = next.hidden = photos.length <= pageSize;
    sheets.replaceChildren();
    if (!batch.length) {
      sheets.append(element('p', 'setPreviewEmpty', 'No photos to preview in this Set.'));
      return;
    }
    const split = Math.ceil(batch.length / 2);
    for (let offset = 0; offset < batch.length; offset += split) {
      const group = batch.slice(offset, offset + split);
      const sheet = element('div','setPreviewSheet');
      sheet.dataset.count = String(group.length);
      group.forEach((photo,index) => {
        const number = start + offset + index + 1;
        const figure = element('figure');
        const img = element('img');
        img.alt = photo.original_name || 'Photo ' + number;
        img.decoding = 'async';
        figure.dataset.mediaId = photo.id;
        figure.title = img.alt;
        img.onerror = () => { img.replaceWith(element('span','setPreviewEmpty','Photo unavailable')); };
        img.src = previewUrl(photo,batch.length);
        figure.append(img, element('figcaption','',String(number)));
        sheet.append(figure);
      });
      sheets.append(sheet);
    }
    // Warm two previews at low priority only after the current page settles.
    if (end < photos.length && navigator.connection?.saveData !== true) {
      current.warmTimer = setTimeout(() => {
        if (document.hidden || root.naiMediaSuspended) return;
        for (const photo of photos.slice(end,end+2)) {
          const img = new Image();
          img.fetchPriority = 'low';
          img.src = previewUrl(photo,photos.length-end);
        }
      },450);
    }
  }

  function turn(direction) {
    const start = current.start + direction * pageSize;
    if (start < 0 || start >= current.photos.length) return;
    current.start = start;
    draw();
  }

  root.naiOpenSetViewerPreview = (name, photos, trigger) => {
    if (current) {
      Object.assign(current, { photos, start: 0, trigger });
      current.title.textContent = name;
      draw();
      return;
    }
    const panel = element('section','setViewerPreview');
    panel.setAttribute('aria-label','Set preview');
    const bar = element('div','setPreviewBar');
    const title = element('strong','',name);
    const range = element('output');
    function button(label, click) {
      const node = element('button','',label);
      node.type = 'button';
      node.onclick = click;
      return node;
    }
    const previous = button('Previous', () => turn(-1));
    const next = button('Next', () => turn(1));
    const dismiss = button('Close preview', () => close(true));
    const sheets = element('div','setPreviewSheets');
    const controller = new AbortController();
    const options = { capture: true, signal: controller.signal };
    const covered = [...viewer.children].filter(node => !node.inert);
    const playing = [...viewer.querySelectorAll('video')].filter(video => !video.paused).map(video => ({ video, source: video.currentSrc }));
    for (const node of covered) node.inert = true;
    for (const { video } of playing) video.pause();
    current = { photos, start: 0, trigger, panel, title, sheets, previous, next, range, controller, covered, playing };
    bar.append(title,range,previous,next,dismiss);
    panel.append(bar,sheets);
    viewer.append(panel);
    draw();
    dismiss.focus({ preventScroll: true });

    // Capture preview navigation before the Library's document-level viewer shortcuts.
    window.addEventListener('keydown', event => {
      if (!['Escape','ArrowLeft','ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.key === 'Escape') close(true);
      else turn(event.key === 'ArrowLeft' ? -1 : 1);
    }, options);
    root.addEventListener('pointerdown', event => {
      if (panel.contains(event.target)) return;
      if (event.button === 2 && event.target.closest('.naiSetTile')) return;
      close();
    }, options);
    root.addEventListener('click', event => {
      if (!panel.contains(event.target)) close();
    }, options);
    root.getElementById('characterSelect').addEventListener('change', () => close(), options);
  };
})();
