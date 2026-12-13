// NovelAI Media Library v2.8.21: honor explicit per-image All membership
(() => {
  'use strict';

  const API = 'http://127.0.0.1:8765';
  const host = document.getElementById('nai-media-host');
  const root = host?.shadowRoot;
  if (!root || document.documentElement.dataset.naiMediaV2821 === '1') return;
  document.documentElement.dataset.naiMediaV2821 = '1';

  const grid = root.getElementById('grid');
  const catWrap = root.getElementById('categories');
  const charSelect = root.getElementById('characterSelect');
  const modalRoot = root.getElementById('modalRoot');
  const refreshBtn = root.getElementById('refreshBtn');
  if (!grid || !catWrap || !charSelect || !modalRoot) return;

  let library = null;
  let lastOpenedSetId = null;
  let managerEditingId = null;
  let pendingUpload = null;
  let enforcing = false;

  const style = document.createElement('style');
  style.id = 'nai-media-v251-style';
  style.textContent = `
    .naiSetUploadStatus{position:fixed;z-index:2147483647;bottom:22px;left:50%;transform:translateX(-50%);display:grid;gap:8px;background:#151932;color:#f1f2ff;padding:14px 18px;border-radius:12px;border:1px solid #545c86;box-shadow:0 5px 25px #0007;width:min(350px,80vw);font:13px system-ui;pointer-events:none}
    .naiSetUploadStatus progress{width:100%;accent-color:#8e85ff}
    #naiSetUploadBtn,
    #naiAddToOpenSetBtn {
      white-space:nowrap;
    }
    #naiSetUploadBtn.busy,
    #naiAddToOpenSetBtn.busy {
      opacity:.72;
      cursor:wait;
    }
  `;
  root.appendChild(style);

  function gmRequest({method='GET', path, data=null, headers={}, responseType='text', timeout=300000}) {
    return new Promise((resolve, reject) => GM_xmlhttpRequest({
      method,
      url:`${API}${path}`,
      data,
      headers:{Origin:'https://novelai.net', ...headers},
      responseType,
      timeout,
      onload:res => {
        if (res.status >= 200 && res.status < 300) {
          if (responseType === 'blob') return resolve(res.response);
          const text = res.responseText || '';
          if (!text) return resolve(null);
          try { return resolve(JSON.parse(text)); } catch (_) { return resolve(text); }
        }
        let message = `Request failed (${res.status})`;
        try { message = JSON.parse(res.responseText || '{}').error || message; } catch (_) {}
        reject(new Error(message));
      },
      onerror:()=>reject(new Error('Could not connect to the local NovelAI Media Library program.')),
      ontimeout:()=>reject(new Error('The local media request timed out.')),
    }));
  }

  async function refreshLibrary() {
    library = await gmRequest({path:'/api/library'});
    if (!Array.isArray(library?.sets)) library.sets = [];
    return library;
  }

  // The base viewer is the authoritative snapshot after a category edit. Keep
  // this legacy visibility layer in sync so it cannot remove a newly promoted
  // All image using an older response.
  root.naiSetVisibilityApplyLibrary281 = snapshot => {
    if (!snapshot) return;
    library = snapshot;
    if (!Array.isArray(library.sets)) library.sets = [];
    if (root.naiOpenGroupId?.()) decorateOpenSet();
    scheduleVisibility();
  };

  function currentCharacterId() {
    return charSelect.value || '';
  }

  function setsForCharacter() {
    const id = currentCharacterId();
    return (library?.sets || []).filter(set => set.character_id === id);
  }

  function mediaMap() {
    return new Map((library?.media || []).map(m => [m.id, m]));
  }

  function allButton() {
    return [...catWrap.querySelectorAll('.cat:not(.naiSetsCat)')][0] || null;
  }

  function allIsActive() {
    return !!allButton()?.classList.contains('active');
  }

  // Set-only images are hidden from All only when the runtime explicitly marks
  // that individual image as excluded. A set member can therefore be promoted
  // to All without requiring a custom category.
  function scheduleVisibility() { /* Placement is handled by the base grid. */ }

  async function uploadOne(file, characterId, reviewSetId=null) {
    const form = new FormData();
    form.append('character_id', characterId);
    form.append('categories', '[]');
    form.append('file', file, file.name);
    return await new Promise((resolve, reject) => {
      GM_xmlhttpRequest({
        method:'POST',
        url:API+(reviewSetId ? '/api/review-sets/'+encodeURIComponent(reviewSetId)+'/import-file' : '/api/import/file'),
        data:form,
        timeout:300000,
        headers:{Origin:'https://novelai.net'},
        onload:res => {
          if (res.status >= 200 && res.status < 300) {
            try { resolve(JSON.parse(res.responseText || '{}')); }
            catch (_) { resolve(null); }
            return;
          }
          let message = `Request failed (${res.status})`;
          try { message = JSON.parse(res.responseText || '{}').error || message; } catch (_) {}
          reject(new Error(message));
        },
        onerror:()=>reject(new Error('Could not connect to the local NovelAI Media Library program.')),
        ontimeout:()=>reject(new Error('The local media request timed out.')),
      });
    });
  }

  function selectedManagerIds() {
    return [...modalRoot.querySelectorAll('.naiSetPick.selected[data-media-id]')]
      .map(card => card.dataset.mediaId)
      .filter(Boolean);
  }

  function managerCoverId() {
    return modalRoot.querySelector('.naiSetPick.cover[data-media-id]')?.dataset.mediaId || null;
  }

  function managerSetIdFromActiveButton() {
    if (managerEditingId) return managerEditingId;
    const active = modalRoot.querySelector('#naiExistingSets > button.active');
    if (!active) return null;
    const buttons = [...modalRoot.querySelectorAll('#naiExistingSets > button')];
    const index = buttons.indexOf(active);
    return setsForCharacter()[index]?.id || null;
  }

  const fileInput = document.createElement('input');
  fileInput.type = 'file';
  fileInput.accept = 'image/*';
  fileInput.multiple = true;
  fileInput.style.display = 'none';
  root.appendChild(fileInput);

  function beginUpload(config) {
    pendingUpload = config;
    fileInput.value = '';
    fileInput.click();
  }

  async function saveSet(setId, name, mediaIds, coverId, kind='set', coverSource='auto') {
    const payload = {
      name,
      kind,
      media_ids:[...new Set(mediaIds)],
      cover_media_id:coverId || mediaIds[0] || null,
      cover_source:coverSource,
    };
    const path = setId ? `/api/sets/${encodeURIComponent(setId)}` : '/api/sets';
    if (!setId) payload.character_id = currentCharacterId();
    return await gmRequest({
      method:'POST',
      path,
      headers:{'Content-Type':'application/json'},
      data:JSON.stringify(payload),
    });
  }

  fileInput.addEventListener('change', async () => {
    const files = [...(fileInput.files || [])].filter(file => String(file.type || '').startsWith('image/'));
    const job = pendingUpload;
    pendingUpload = null;
    if (!job || !files.length) return;

    const button = job.button;
    const oldText = button?.textContent || '';
    const activity = document.createElement('div');
    activity.className = 'naiSetUploadStatus';
    activity.setAttribute('role','status');
    const label = document.createElement('span');
    label.textContent = 'Preparing Set import…';
    const bar = document.createElement('progress');
    bar.setAttribute('aria-label','Set photos imported');
    bar.max = files.length;
    activity.append(label,bar);
    root.append(activity);
    function importing(index) {
      label.textContent = 'Adding photo ' + (index+1) + ' of ' + files.length;
      bar.value = index;
    }
    function finishing() {
      label.textContent = 'Refreshing Set…';
      bar.removeAttribute('value');
    }
    if (button) {
      button.disabled = true;
      button.classList.add('busy');
    }

    try {
      await refreshLibrary();
      const characterId = currentCharacterId();
      if (!characterId) throw new Error('Choose a character first.');

      if(job.underReview) {
        const values={name:job.name,media_ids:job.baseMediaIds,cover_media_id:job.coverId,cover_source:job.coverSource};
        const base='/api/review-sets';
        const path=job.reviewTarget?base+'/'+job.reviewTarget+'/add':job.setId?base+'/'+job.setId:base;
        if(job.setId)values.review_revision=job.reviewRevision;
        else {values.character_id=characterId;values.review_id=job.reviewId;}
        const held=await gmRequest({method:'POST',path,headers:{'Content-Type':'application/json'},data:JSON.stringify(values)});
        try {
          for(const [index,file] of files.entries()) {
            importing(index);
            if(button)button.textContent='Adding '+(index+1)+'/'+files.length;
            await uploadOne(file,characterId,held.id);
          }
        } finally {
          modalRoot.querySelector('[data-close]')?.click();
          finishing();
          await root.naiOutfitRefreshLibrary();
          await root.naiOpenReviewSets();
        }
        return;
      }
      let setId = job.setId || null;
      let existing = setId ? (library.sets || []).find(s => s.id === setId) : null;
      let name = String(job.name || existing?.name || '').trim();
      if (!name) throw new Error('Enter a set name before adding images.');

      let ids = Array.isArray(job.baseMediaIds)
        ? [...new Set(job.baseMediaIds)]
        : [...new Set(existing?.media_ids || [])];
      let coverId = job.coverId || existing?.cover_media_id || ids[0] || null;
      let coverSource=job.coverSource || (existing?.cover_media_id ? (existing.cover_source || 'unknown') : 'auto');
      let added = 0;

      for (let i = 0; i < files.length; i++) {
        if (button) button.textContent = `Adding ${i + 1}/${files.length}`;
        importing(i);
        const result = await uploadOne(files[i], characterId);
        const item = result?.item;
        if (!item?.id || item.media_type !== 'image') continue;
        if (!ids.includes(item.id)) ids.push(item.id);
        if (!coverId) {coverId = item.id;coverSource='auto';}
        added += 1;

        // For a brand-new set, create it immediately after the first successful upload.
        // That keeps imported files grouped instead of leaving them loose in All.
        if (!setId) {
          const created = await saveSet(null, name, ids, coverId, job.kind || 'set', coverSource);
          setId = created?.id || null;
          name = created?.name || name;
          if (!setId) throw new Error('The set could not be created.');
          lastOpenedSetId = setId;
        } else {
          await saveSet(setId, name, ids, coverId, 'set', coverSource);
        }
      }

      if (!setId) throw new Error('No images were added to the set.');
      finishing();
      await refreshLibrary();
      lastOpenedSetId = setId;

      if (job.context === 'manager') {
        modalRoot.querySelector('[data-close]')?.click();
      }
      refreshBtn?.click();
      scheduleVisibility();

      if (button?.isConnected) {
        button.textContent = added === 1 ? 'Added 1' : `Added ${added}`;
        setTimeout(() => {
          if (button.isConnected) button.textContent = oldText;
        }, 900);
      }
    } catch (err) {
      alert(err?.message || String(err));
      if (button?.isConnected) button.textContent = oldText;
    } finally {
      activity.remove();
      if (button?.isConnected) {
        button.disabled = false;
        button.classList.remove('busy');
      }
      fileInput.value = '';
    }
  });

  function decorateOpenSet() {
    lastOpenedSetId = root.naiOpenGroupId?.() || null;
    const head = grid.querySelector('.naiSetBreadcrumb');
    if (!head || !head.querySelector('#naiSetEditBtn') || head.querySelector('#naiAddToOpenSetBtn')) return;
    if (!lastOpenedSetId) return;

    const edit = head.querySelector('#naiSetEditBtn');
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'naiAddToOpenSetBtn';
    button.textContent = '+ Images';
    button.title = 'Upload images directly into this set';
    button.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      beginUpload({setId:lastOpenedSetId, context:'open', button});
    });
    head.insertBefore(button, edit || null);
  }

  function decorateManager() {
    const top = modalRoot.querySelector('.naiSetEditorTop');
    if (!top || top.querySelector('#naiSetUploadBtn')) return;

    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'naiSetUploadBtn';
    button.textContent = '+ Images';
    button.title = 'Upload images directly into this set';
    const deleteBtn = top.querySelector('#naiDeleteSetBtn');
    top.insertBefore(button, deleteBtn || null);

    button.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      const name = String(modalRoot.querySelector('#naiSetNameInput')?.value || '').trim();
      const selection = root.naiGroupManagerSelection?.();
      const setId = selection ? selection.setId : managerSetIdFromActiveButton();
      if (!setId && !name) {
        alert('Enter a set name first.');
        return;
      }
      beginUpload({
        setId,
        name,
        underReview:selection?.underReview,reviewId:selection?.reviewId,reviewRevision:selection?.reviewRevision,reviewTarget:selection?.reviewTarget,
        baseMediaIds:selection?.baseMediaIds || selectedManagerIds(),
        coverId:selection?.coverId || managerCoverId(),
        coverSource:selection?.coverSource,
        kind:selection?.kind || 'set',
        context:'manager',
        button,
      });
    });
  }

  root.naiDecorateSetManager=decorateManager;
  root.naiDecorateOpenSet=decorateOpenSet;
  function scheduleDecorate() {
    [0, 35, 120].forEach(ms => setTimeout(() => {
      decorateOpenSet();
      decorateManager();
    }, ms));
  }

  // Capture set navigation so the add button always knows which set it belongs to.
  root.addEventListener('click', event => {
    const setTile = event.target.closest?.('.naiSetTile[data-set-id]');
    if (setTile) lastOpenedSetId = setTile.dataset.setId || null;

    if (event.target.closest?.('#naiManageSetsBtn')) managerEditingId = null;
    if (event.target.closest?.('#naiSetEditBtn')) managerEditingId = lastOpenedSetId;
    if (event.target.closest?.('#naiNewSetBtn')) managerEditingId = null;

    const listButton = event.target.closest?.('#naiExistingSets > button');
    if (listButton) {
      const buttons = [...modalRoot.querySelectorAll('#naiExistingSets > button')];
      const index = buttons.indexOf(listButton);
      const set = setsForCharacter()[index];
      managerEditingId = set?.id || null;
    }

    if(event.target.closest?.('.naiSetTile,#naiManageSetsBtn,#naiSetEditBtn,#naiCreateSet,#naiNewSetBtn,#naiExistingSets'))scheduleDecorate();
  }, true);

  root.addEventListener('change', () => {
    scheduleDecorate();
    scheduleVisibility();
  });
  root.addEventListener('input', () => scheduleVisibility());

  // Refresh our metadata whenever the base viewer is explicitly refreshed or the
  // character changes. No polling and no DOM-wide mutation observer are used.
  charSelect.addEventListener('change',()=>{lastOpenedSetId=null;managerEditingId=null;library=root.naiGetLibrary() || library;});

  // The base viewer supplies the initial snapshot through naiSetVisibilityApplyLibrary281.
})();
