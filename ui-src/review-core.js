// NovelAI Media Library v2.8.38: video Featured, retained queues, and per-character UI state
(() => {
  'use strict';

  const API = 'http://127.0.0.1:8765';
  const UI_STATE_KEY = 'nai-media-v1-ui';
  const host = document.getElementById('nai-media-host');
  const root = host?.shadowRoot;
  if (!root || document.documentElement.dataset.naiMediaV274 === '1') return;
  document.documentElement.dataset.naiMediaV274 = '1';

  const modalRoot = root.getElementById('modalRoot');
  const catWrap = root.getElementById('categories');
  const grid = root.getElementById('grid');
  const charSelect = root.getElementById('characterSelect');
  const searchInput = root.getElementById('search');
  const refreshBtn = root.getElementById('refreshBtn');
  const favBtn = root.getElementById('favBtn');
  const prevBtn = root.getElementById('prevBtn');
  const nextBtn = root.getElementById('nextBtn');
  const randomBtn = root.getElementById('randomBtn');
  const toolbar = root.querySelector('.toolbar');
  const counter = root.getElementById('counter');
  const stages = root.getElementById('stages');
  if (!modalRoot || !catWrap || !grid || !charSelect || !favBtn || !stages) return;

  const style = document.createElement('style');
  style.id = 'nai-media-v270-style';
  style.textContent = `
    .naiReviewCat270{white-space:nowrap}
    .naiFavVideoFilter270.active,.naiReviewVideoFilter270.active{background:#6155d9!important;border-color:#7268e5!important}
    [data-nai-review-v270].modalWrap{padding:6px!important}
    [data-nai-review-v270]>.modal.large{width:min(1500px,94vw)!important;height:min(96vh,980px)!important;max-width:none!important;max-height:none!important;box-sizing:border-box}
    [data-nai-review-v270] .reviewBody{grid-template-columns:minmax(0,1fr) minmax(240px,300px);padding:8px;gap:10px}
    [data-nai-review-v270] .reviewStage{position:relative}
    [data-nai-review-v270] .reviewStage>img,[data-nai-review-v270] .reviewStage>video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
    [data-nai-review-v270] .reviewSide{overflow:auto;min-height:0}
    [data-nai-review-v270] .modalHead,[data-nai-review-v270] .modalFoot{flex-shrink:0}
    .naiReviewVisual270{min-height:0;display:flex;flex-direction:column;gap:8px}
    .naiReviewVisual270 .reviewStage{flex:1;min-height:0}
    .naiQueueHead270{display:flex;align-items:center;gap:8px;min-height:18px;color:#a8abc4;font:600 10px system-ui}
    .naiQueueHead270 .grow{flex:1}
    .naiQueuePager289{display:flex;align-items:center;gap:6px;white-space:nowrap}
    .naiQueuePager289[hidden]{display:none!important}
    .naiQueuePager289 button{font:600 10px system-ui;padding:2px 6px;height:22px}
    .naiQueueHead270{flex-wrap:wrap;flex-shrink:0}
    .naiQueueStrip270{flex-shrink:0}
    .naiQueueStrip270{height:84px;display:flex;gap:6px;overflow:hidden;padding:2px}
    .naiQueueThumb270{position:relative;flex:0 0 74px;width:74px;height:74px;border-radius:7px;overflow:hidden;background:#0d1024;border:1px solid rgba(255,255,255,.11);cursor:pointer;padding:0!important}
    .naiQueueThumb270 img{width:100%;height:100%;object-fit:cover;display:block}
    .naiQueueThumb270.current{outline:2px solid #8278ff;outline-offset:1px}
    .naiQueueThumb270.saved:after{content:'✎';position:absolute;right:3px;top:3px;width:17px;height:17px;border-radius:999px;display:grid;place-items:center;background:rgba(30,130,72,.9);color:#fff;font:800 10px/1 system-ui}
    .naiQueueThumb270 .idx{position:absolute;left:3px;bottom:3px;padding:2px 4px;border-radius:4px;background:rgba(0,0,0,.7);color:#fff;font:700 8px/1 system-ui}
    .naiReviewSpecial270{border:1px solid rgba(142,132,255,.36)!important;background:#171b3e!important}
    .naiReviewSpecial270 span:first-of-type{font-weight:700}
    .naiReviewActions270{display:flex;gap:7px;flex-wrap:wrap;margin-top:8px}
    .naiSetQueueWrap270{position:fixed;inset:0;z-index:2147484450;background:rgba(3,4,11,.9);display:flex;align-items:center;justify-content:center;padding:22px}
    .naiSetQueueModal270{width:min(1040px,96vw);height:min(800px,92vh);display:flex;flex-direction:column;background:#171a36;border:1px solid rgba(255,255,255,.13);border-radius:12px;overflow:hidden}
    .naiSetQueueHead270,.naiSetQueueFoot270{display:flex;align-items:center;gap:8px;padding:11px 13px}.naiSetQueueHead270{border-bottom:1px solid rgba(255,255,255,.09)}.naiSetQueueFoot270{border-top:1px solid rgba(255,255,255,.09);justify-content:flex-end}
    .naiSetQueueBody270{flex:1;min-height:0;display:grid;grid-template-columns:240px minmax(0,1fr);gap:12px;padding:12px}
    .naiSetQueueSide270{overflow:auto}.naiSetQueueGallery270{min-height:0;overflow:auto;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));grid-auto-rows:max-content;gap:6px;align-content:start;padding:3px}
    .naiSetQueueCard270{position:relative;aspect-ratio:1/1;border-radius:7px;overflow:hidden;background:#0d1024;border:1px solid rgba(255,255,255,.1);cursor:pointer}
    .naiSetQueueCard270.selected{outline:2px solid #8278ff;outline-offset:1px}.naiSetQueueCard270 img{width:100%;height:100%;object-fit:cover;display:block}.naiSetQueueCard270 input{position:absolute;left:5px;top:5px;z-index:2}
    .naiSetQueueCard270 .name{position:absolute;left:0;right:0;bottom:0;padding:12px 4px 3px;background:linear-gradient(transparent,rgba(3,5,14,.94));font:600 8px/1.1 system-ui;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .naiReviewFilteredEmpty270{grid-column:1/-1;padding:36px 12px;text-align:center;color:#a7abc4;font:13px/1.5 system-ui}
  `;
  style.textContent+=`
    [data-nai-review-v270]>.modal.large{width:98vw!important}
    [data-nai-review-v270] .reviewBody{display:grid!important;grid-template-columns:minmax(220px,var(--rapid-left,43%)) 6px minmax(0,1fr)!important;min-height:0;overflow:hidden}
    [data-nai-review-v270] .reviewSide{max-height:none;flex:0 0 auto;padding:2px 0 7px;border:0;border-radius:0;overflow:visible;background:transparent}
    .naiRapidSectionTitle{font:700 12px system-ui;color:#bfc3dd;margin-bottom:7px}
    .naiRapidFlags,#reviewCats{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
    [data-nai-review-v270] .reviewCat{margin:0;padding:6px 8px;min-height:32px;box-sizing:border-box;font-size:12px;gap:6px;flex:0 0 auto;width:auto;white-space:nowrap}
    [data-nai-review-v270] .reviewCat span:first-of-type{flex:0 0 auto}
    [data-nai-review-v270] #reviewCats{margin-top:8px}
    [data-nai-review-v270] .naiReviewActions270{margin-top:8px;align-items:center}
    [data-nai-review-v270] .naiReviewActions270 button{font-size:12px;padding:6px 9px}
    [data-nai-review-v270] .reviewCat{background:#11142c!important;border:1px solid transparent!important}
    [data-nai-review-v270] .reviewCat:has(input:checked){background:#493f96!important;border-color:#8e82ec!important}
    [data-nai-review-v270] .reviewCat .key{margin-left:3px}
    [data-nai-review-v270] #reviewCats>button{padding:6px 9px;font-size:12px;height:32px}
    .naiRapidImageInfo{display:flex;gap:8px;align-items:center;min-width:0;font:11px system-ui;color:#a8abc4;flex-shrink:0}
    .naiRapidImageName{overflow:hidden;white-space:nowrap;text-overflow:ellipsis;flex:1;min-width:0}
    #naiReviewQuality284{white-space:nowrap;font-size:11px}
    [data-nai-review-v270] .reviewStage.naiRapidFullscreen{position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;z-index:2147484500;border-radius:0;background:#05060c}
    .naiRapidFullscreenClose{position:absolute;right:15px;top:15px;z-index:3;font-size:18px!important}
    [data-nai-review-v270] .reviewStage:has(img){cursor:zoom-in}
    [data-nai-review-v270] .reviewStage.naiRapidFullscreen:has(img){cursor:zoom-out}
    [data-nai-review-v270] .modalFoot{gap:7px;flex-wrap:wrap}
    @media(max-height:750px){[data-nai-review-v270] .modalHead,[data-nai-review-v270] .modalFoot{padding:8px 12px}[data-nai-review-v270] .reviewCat{min-height:28px;padding:4px 7px}.naiRapidGridPanel{gap:5px}}
    .naiRapidGridPanel{display:flex;flex-direction:column;min-width:0;min-height:0;gap:7px}
    .naiRapidTools{display:flex;align-items:center;gap:7px;flex-wrap:wrap;flex-shrink:0}.naiRapidTools input[type=range]{width:90px}
    [data-nai-review-v270] .naiQueueStrip270{display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--rapid-size,110px),1fr));grid-auto-rows:max-content;gap:7px;overflow:auto;flex:1;min-height:0;height:auto;align-content:start;padding:4px}
    [data-nai-review-v270] .naiQueueThumb270{width:100%;height:auto;aspect-ratio:1;flex:none;box-sizing:border-box}
    .naiRapidEdited{position:absolute;right:5px;top:5px;width:27px;height:27px;border-radius:50%;background:#287448;color:white;display:grid;place-items:center;font:bold 21px system-ui;z-index:3;pointer-events:none}
    .naiQueueThumb270 input{position:absolute;top:5px;left:5px;z-index:2;width:13px;height:13px}
    #naiRapidDivider{cursor:col-resize;background:#343656;border-radius:4px;touch-action:none}
    @media(max-width:850px){[data-nai-review-v270] .reviewBody{grid-template-columns:minmax(180px,40%) 5px minmax(0,1fr)!important}.naiRapidTools button{padding:5px;font-size:11px}}
  `;
  style.textContent+=`
    .naiRapidCommandArea{flex:0 1 auto;min-height:0;max-height:55%;overflow:auto;scrollbar-width:thin;padding:0 3px 0 0}
    .naiRapidSelection{gap:8px;margin-bottom:8px}.naiRapidSelection .naiRapidSectionTitle{margin:0;color:#cbd4e5;text-transform:uppercase;letter-spacing:.08em;font-size:10px}
    #naiRapidSelectedCount{font-size:12px;color:#b7c5df;font-weight:600}
    [data-nai-review-v270] .naiRapidSelection button{font-size:11px;padding:5px 9px;min-height:28px;background:transparent;border-color:#414968}
    [data-nai-review-v270] .naiRapidPrimary{gap:8px}
    [data-nai-review-v270] .naiRapidPrimary button{display:inline-flex;align-items:center;justify-content:center;gap:7px;flex:0 0 auto;width:auto;min-height:40px;padding:8px 12px;border-radius:8px;font-size:12px;font-weight:700;white-space:nowrap;box-shadow:none}
    .naiRapidPrimary button svg,.naiReviewActions270 button svg{width:17px;height:17px;flex-shrink:0}
    [data-nai-review-v270] #naiRapidNewSet{background:#5840bd;border:1px solid #9078e8;color:#fff}
    [data-nai-review-v270] #naiReviewFindMatches{background:#234f92;border:1px solid #568bd0;color:#fff}
    [data-nai-review-v270] #naiRapidBulkReview{background:#77501a;border:1px solid #bc8c42;color:#fff0d8}
    [data-nai-review-v270] .naiRapidPrimary button:hover:not(:disabled){filter:brightness(1.16)}
    [data-nai-review-v270] button:focus-visible,[data-nai-review-v270] .reviewCat:focus-within{outline:2px solid #d7d1ff;outline-offset:2px}
    .naiRapidScope{font:10px/1.4 system-ui;color:#9daec9;margin:6px 0 10px}
    [data-nai-review-v270] .reviewSide{padding:9px 0 10px;border-top:1px solid #343d55;border-bottom:1px solid #343d55}
    [data-nai-review-v270] .reviewSide .naiRapidSectionTitle{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:#b8c8df;margin-bottom:7px}
    [data-nai-review-v270] .reviewCat{min-height:33px;padding:6px 9px;gap:7px;border:1px solid #39435f!important;border-radius:7px;background:#1a2036!important;font:12px system-ui;cursor:pointer}
    [data-nai-review-v270] .reviewCat input{width:14px;height:14px;accent-color:#8a79e1;cursor:pointer;margin:0}
    [data-nai-review-v270] .reviewCat:has(input:checked){background:#363052!important;border-color:#aa97e9!important}
    [data-nai-review-v270] .reviewCat:hover{filter:brightness(1.15)}
    .naiRapidCategoryLabel{font:11px system-ui;color:#b7c4d9;margin-top:9px}
    [data-nai-review-v270] #reviewCats{margin-top:5px;gap:6px}
    [data-nai-review-v270] #reviewCats .reviewCat{border-left:3px solid var(--category-accent,#8ba3b5)!important}
    [data-nai-review-v270] #reviewCats .reviewCat:has(input:checked){background:#203b40!important;border-color:#72bbb8!important}
    [data-nai-review-v270] #reviewCats .naiRapidGhost{border-style:dashed!important}
    [data-nai-review-v270] .reviewCat .key{font:10px system-ui;padding:2px 4px;color:#a6b5cc;background:#252e45;border:1px solid #3b4862;border-radius:4px;margin-left:2px}
    [data-nai-review-v270] .naiReviewActions270{margin-top:8px;gap:8px}
    [data-nai-review-v270] .naiReviewActions270 button{min-height:32px;padding:6px 10px;background:transparent;border:1px solid #505a7c;display:inline-flex;gap:6px;align-items:center;font-size:12px}
    [data-nai-review-v270] .naiReviewActions270 button[hidden]{display:none!important}
    .naiRapidQueueHead{min-height:29px;gap:8px}.naiRapidQueueHead .naiRapidSectionTitle{margin:0;font-size:10px;letter-spacing:.08em;text-transform:uppercase}.naiRapidQueueHead #naiRapidRemaining{font-size:11px;color:#a8b6cf}.naiRapidQueueHead label{display:flex;align-items:center;gap:7px;font-size:11px;color:#b8c4d9}
    [data-nai-review-v270] .naiRapidQueueFoot{gap:6px;min-height:24px}.naiRapidQueueFoot .muted{font-size:10px}.naiRapidQueueFoot button{font-size:10px;padding:5px 8px}
    @media(max-height:780px){.naiRapidGridPanel{gap:5px}.naiRapidQueueHead{min-height:24px}.naiRapidScope{margin-bottom:6px}.naiRapidSelection{margin-bottom:6px}[data-nai-review-v270] .naiRapidPrimary button{min-height:35px;padding:6px 10px}[data-nai-review-v270] .reviewSide{padding:7px 0}[data-nai-review-v270] .reviewCat{min-height:29px;padding:4px 7px}.naiRapidCategoryLabel{margin-top:6px}}
  `;
  root.appendChild(style);

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'}[c]));
  const formatBytes = bytes => {
    const value=Number(bytes)||0;
    if (value < 1024) return `${value} B`;
    const units=['KB','MB','GB','TB']; let n=value/1024, i=0;
    while(n>=1024 && i<units.length-1){ n/=1024; i++; }
    return `${n.toFixed(n>=100 ? 0 : 1)} ${units[i]}`;
  };

  function gmRequest({method='GET', path, data=null, headers={}, responseType='text', timeout=120000}) {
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

  let library = null;
  let favVideoMode = false;
  let filterQueued = false;
  let pseudoQueued = false;

  async function refreshLibrary() {
    // Use Tampermonkey's localhost-capable request path directly. Native page fetches from
    // https://novelai.net to http://127.0.0.1 can sit in private-network/mixed-content checks
    // for seconds before failing, which made otherwise local operations feel frozen.
    library = await gmRequest({path:'/api/library', timeout:15000});
    if (!Array.isArray(library?.sets)) library.sets = [];
    return library;
  }

  // The base viewer and this layer keep separate snapshots. Allow a completed edit
  // to update this layer immediately instead of waiting for a later refresh.
  root.naiReviewApplyLibrary270 = (snapshot, refresh=true) => {
    if (!snapshot) return;
    library = snapshot;
    if (!Array.isArray(library.sets)) library.sets = [];
    if(refresh){scheduleMainFilter();queueMicrotask(updateResumeButton);}
    syncCategoryCounts();
  };

  const currentCharacterId = () => charSelect.value || '';
  const currentCharacter = () => (library?.characters || []).find(c => c.id === currentCharacterId()) || null;
  const drafts = new Map();
  root.naiReviewDrafts = drafts;
  const mediaById = id => drafts.get(id)?.media || root.naiFindMedia(id,library);
  const setById = id => (library?.sets || []).find(s => s.id === id) || null;

  function uiState() {
    try { return JSON.parse(localStorage.getItem(UI_STATE_KEY) || '{}') || {}; }
    catch (_) { return {}; }
  }

  function activeMediaId() {
    const state = uiState();
    const slot = state.activeSlot === 1 ? 1 : 0;
    const ids = Array.isArray(state.slotMediaIds) ? state.slotMediaIds : [];
    return ids[slot] || state.selectedMediaId || root.querySelector('.tile.active[data-id]')?.dataset?.id || null;
  }

  function baseCategoryButtons() {
    return [...catWrap.querySelectorAll('.cat:not(.naiSetsCat):not(.naiPurgatoryCat):not(#naiFavVideoFilter270):not(#naiReviewVideoFilter270)')];
  }

  function publishedAllCount(characterId) {
    return (library?.media || []).filter(m => {
      if (m.character_id !== characterId || m.media_type === 'video' || m.in_review) return false;
      return m.in_all !== false;
    }).length;
  }

  function setTextIfChanged(el, text) {
    if (el && el.textContent !== text) el.textContent = text;
  }

  function syncCategoryCounts() {
    if (!library) return;
    const cid = currentCharacterId();
    const c = currentCharacter();
    if (!cid || !c) return;
    const items = (library.media || []).filter(m => m.character_id === cid);
    const base = baseCategoryButtons();
    setTextIfChanged(base[0], `All ${publishedAllCount(cid)}`);
    setTextIfChanged(base[1], `★ Favorites ${items.filter(m => m.media_type !== 'video' && !m.in_review && !!m.favorite).length}`);
    setTextIfChanged(base[2], `All ${items.filter(m => m.media_type === 'video' && !m.in_review && !m.in_purgatory && m.in_videos !== false).length}`);
    [...root.querySelectorAll('#customCategories .cat[data-cat]')].forEach(button => {
      const cat = (c.categories || []).find(x => x.id === button.dataset.cat);
      if (!cat) return;
      const mediaType = cat.media_type || 'image';
      setTextIfChanged(button, `${cat.name} ${items.filter(m => m.media_type === mediaType && !m.in_review && !m.in_purgatory && (m.categories || []).includes(cat.id)).length}`);
    });
    const review = root.getElementById('naiReviewCat270');
    const favoriteVideoFilter = root.getElementById('naiFavVideoFilter270');
    setTextIfChanged(review, `Review ${items.filter(m => m.media_type === 'image' && !!m.in_review).length}`);
    const reviewVideoFilter = root.getElementById('naiReviewVideoFilter270');
    setTextIfChanged(favoriteVideoFilter, `★ Favorites ${items.filter(m => m.media_type === 'video' && !m.in_review && !m.in_purgatory && !!m.favorite).length}`);
    setTextIfChanged(reviewVideoFilter, `Review videos ${items.filter(m => m.media_type === 'video' && !!m.in_review).length}`);
    favoriteVideoFilter?.classList.toggle('active', favVideoMode);
    const videoMode = uiState().mediaMode === 'videos';
    review?.classList.toggle('hidden', videoMode);
    favoriteVideoFilter?.classList.toggle('hidden', !videoMode || !base[2]?.classList.contains('active'));
    reviewVideoFilter?.classList.toggle('hidden', !videoMode || !base[2]?.classList.contains('active'));
  }

  function ensurePseudoCategories() {
    pseudoQueued = false;
    if (!library) return;
    const base = baseCategoryButtons();
    const video = base[2];
    if (!video) return;

    let review = root.getElementById('naiReviewCat270');
    if (!review) {
      review = document.createElement('button');
      review.type = 'button';
      review.id = 'naiReviewCat270';
      // naiSetsCat keeps the v2.5.0 index-based category code from treating this as a real category.
      review.className = 'cat naiSetsCat naiReviewCat270';
      review.dataset.mediaMode = 'images';
      review.title = 'Open images that are waiting for a keep/reject decision';
      review.addEventListener('click', async event => {
        event.preventDefault();
        event.stopPropagation();
        favVideoMode = false;
        try {
          await refreshLibrary();
          const ids = reviewIdsByFilename('image');
          if (!ids.length) return alert('There are no images in Review for this character.');
          openReviewQueue(ids, 'review');
        } catch (err) { alert(err?.message || String(err)); }
      });
    }
    if (review.parentNode !== catWrap || review.nextSibling !== video) catWrap.insertBefore(review, video);

    const favoriteVideoFilter = root.getElementById('naiFavVideoFilter270');
    if (favoriteVideoFilter && !favoriteVideoFilter.dataset.naiVideoFilterWired) {
      favoriteVideoFilter.dataset.naiVideoFilterWired = '1';
      favoriteVideoFilter.title = 'Show only favorited videos while the Videos tab is active';
      favoriteVideoFilter.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        const currentVideo=baseCategoryButtons()[2];
        if (currentVideo && !currentVideo.classList.contains('active')) currentVideo.click();
        favVideoMode = !favVideoMode;
        root.naiRenderCategories?.();
        scheduleMainFilter();
        syncCategoryCounts();
      });
    }

    const reviewVideoFilter = root.getElementById('naiReviewVideoFilter270');
    if (reviewVideoFilter && !reviewVideoFilter.dataset.naiVideoReviewWired) {
      reviewVideoFilter.dataset.naiVideoReviewWired = '1';
      reviewVideoFilter.title = 'Open videos that are waiting for a keep/reject decision';
      reviewVideoFilter.addEventListener('click', async event => {
        event.preventDefault();
        event.stopPropagation();
        favVideoMode = false;
        try {
          await refreshLibrary();
          const ids = reviewIdsByFilename('video');
          if (!ids.length) return alert('There are no videos in Review for this character.');
          openReviewQueue(ids, 'video-review');
        } catch (err) { alert(err?.message || String(err)); }
      });
    }

    syncCategoryCounts();
  }
  root.naiSyncMediaMode = () => ensurePseudoCategories();

  function reviewIdsByFilename(mediaType) {
    return (library.media || [])
      .filter(m => m.character_id === currentCharacterId() && m.media_type === mediaType && !!m.in_review)
      .sort((a,b) => String(b.original_name || '').localeCompare(String(a.original_name || ''), undefined, {numeric:true, sensitivity:'base'}) || String(b.id).localeCompare(String(a.id)))
      .map(m => m.id);
  }

  function schedulePseudoSync() {
    if (pseudoQueued) return;
    pseudoQueued = true;
    queueMicrotask(ensurePseudoCategories);
  }

  function favoriteVideoItems() {
    if (!library) return [];
    const q = String(searchInput?.value || '').trim().toLowerCase();
    const items = (library.media || []).filter(m =>
      m.character_id === currentCharacterId() &&
      m.media_type === 'video' &&
      !m.in_review &&
      !m.in_purgatory &&
      !!m.favorite &&
      (!q || String(m.original_name || '').toLowerCase().includes(q))
    );
    const ui = uiState();
    if (ui.sortMode === 'imported') {
      const imported = m => Date.parse(m.created_at || '') || 0;
      const direction = ui.sortDirection === 'desc' ? -1 : 1;
      items.sort((a,b) => direction * ((imported(a) - imported(b)) || String(a.id).localeCompare(String(b.id))));
      // Keep the regular import order inside each group while surfacing Featured first.
      items.sort((a,b) => Number(!!b.featured) - Number(!!a.featured));
    }
    return root.naiApplyCombinedFilters?.(items,library) || items;
  }

  function updateFavoriteVideoCounter() {
    if (!favVideoMode || !counter) return;
    const items = favoriteVideoItems();
    const id = activeMediaId();
    const idx = items.findIndex(m => m.id === id);
    counter.textContent = `${idx >= 0 ? idx + 1 : 0} / ${items.length}`;
  }

  async function loadThumbInto(mediaId,img){
    await root.naiLoadThumbnail(mediaId,img);
    return null; // Shared cache owns URLs, not individual modal lifetimes.
  }

  function applyMainFilter() {
    filterQueued = false;
    if (!library) return;
    root.naiRefreshGrid();

    updateFavoriteVideoCounter();
    syncFavoriteButton();
    syncCategoryCounts();
  }

  root.naiFilterGridMedia = items => {
    if (!library) return items;
    const reviews=new Set(library.media.filter(m=>m.in_review).map(m=>m.id));
    const favorites=favVideoMode && baseCategoryButtons()[2]?.classList.contains('active')
      ? new Set(favoriteVideoItems().map(m=>m.id)) : null;
    return items.filter(m=>!reviews.has(m.id) && (!favorites || favorites.has(m.id)));
  };
  root.naiFavoriteVideosActive = () => favVideoMode;

  function scheduleMainFilter() {
    if (filterQueued) return;
    filterQueued = true;
    queueMicrotask(applyMainFilter);
  }

  function selectFavoriteRelative(delta, random=false) {
    const items = favoriteVideoItems();
    if (!items.length) return;
    const id = activeMediaId();
    let idx = items.findIndex(m => m.id === id);
    if (random) {
      let next = Math.floor(Math.random() * items.length);
      if (items.length > 1 && next === idx) next = (next + 1) % items.length;
      idx = next;
    } else {
      if (idx < 0) idx = delta < 0 ? 0 : -1;
      idx = (idx + delta + items.length) % items.length;
    }
    root.naiSelectMedia(items[idx].id);
    setTimeout(() => { syncFavoriteButton(); updateFavoriteVideoCounter(); }, 0);
  }

  function syncFavoriteButton() {
    if (!library) return;
    const m = mediaById(activeMediaId());
    if (m?.media_type === 'video') {
      const text = m.favorite ? '★' : '☆';
      if (favBtn.textContent !== text) favBtn.textContent = text;
      favBtn.disabled = false;
      favBtn.setAttribute('aria-pressed', String(!!m.favorite));
      favBtn.title = m.favorite ? 'Remove from Favorite Videos' : 'Add to Favorite Videos';
    }
  }

  function paintFavoriteStar(mediaId) {
    const m = mediaById(mediaId);
    const tile = grid.querySelector(`.tile[data-id="${CSS.escape(mediaId)}"]`);
    if (!m || !tile) return;
    let star = tile.querySelector('.star');
    if (m.favorite) {
      if (!star) {
        star = document.createElement('div');
        star.className = 'star';
        star.textContent = '★';
        tile.appendChild(star);
      }
    } else star?.remove();
  }

  favBtn.addEventListener('click', async event => {
    const m = mediaById(activeMediaId());
    if (!m || m.media_type !== 'video') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    try {
      const updated = await gmRequest({
        method:'POST', path:`/api/media/${encodeURIComponent(m.id)}/favorite`,
        headers:{'Content-Type':'application/json'}, data:JSON.stringify({favorite:!m.favorite}),
      });
      Object.assign(m, updated);
      root.naiApplyMediaUpdate?.(updated);
      syncFavoriteButton();
      paintFavoriteStar(m.id);
      syncCategoryCounts();
      if (favVideoMode && !m.favorite) scheduleMainFilter();
    } catch (err) { alert(err?.message || String(err)); }
  }, true);

  root.addEventListener('click', event => {
    const target = event.target?.closest?.('.cat');
    if (target && !target.classList.contains('naiReviewCat270')) {
      favVideoMode = false;
      baseCategoryButtons()[2]?.classList.remove('naiFavBase270');
      root.getElementById('naiFavVideoFilter270')?.classList.remove('active');
    }
    if (!favVideoMode) return;
    const nav = event.target?.closest?.('#prevBtn,#nextBtn,#randomBtn');
    if (!nav) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (nav === prevBtn) selectFavoriteRelative(-1);
    else if (nav === nextBtn) selectFavoriteRelative(1);
    else if (nav === randomBtn) selectFavoriteRelative(0, true);
  }, true);

  // ----- Resilient import path -------------------------------------------------
  let mirroredFiles = [];
  let importModalIdentity = null;
  let importBusy = false;
  let importCancel = false;
  let activeUploadHandle = null;

  const fileKey = file => `${file?.name || ''}::${file?.size || 0}::${file?.lastModified || 0}`;
  function syncImportModalMirror() {
    const dropZone = modalRoot.querySelector('#fileDropZone');
    if (!dropZone) {
      importModalIdentity = null;
      return null;
    }
    if (dropZone !== importModalIdentity) {
      importModalIdentity = dropZone;
      mirroredFiles = [];
      importCancel = false;
    }
    return dropZone;
  }
  function mirrorAddFiles(files) {
    const seen = new Set(mirroredFiles.map(fileKey));
    for (const file of [...(files || [])]) {
      if (!file) continue;
      if(modalRoot.querySelector('[data-image-import="true"]') && !(/^image\//.test(file.type)||/\.(jpe?g|png|gif|webp|bmp|tiff?|avif|heic|heif)$/i.test(file.name)))continue;
      const key = fileKey(file);
      if (!seen.has(key)) { mirroredFiles.push(file); seen.add(key); }
    }
  }

  function hookImportModal274() {
    const dropZone = modalRoot.querySelector('#fileDropZone');
    if (!dropZone) return;
    syncImportModalMirror();

    for (const id of ['importDirect', 'importReview']) {
      const oldButton = modalRoot.querySelector(`#${id}`);
      if (!oldButton || oldButton.dataset.naiOwnImport274 === '1') continue;
      const fresh = oldButton.cloneNode(true);
      fresh.dataset.naiOwnImport274 = '1';
      if (id === 'importReview') fresh.textContent = 'Review before saving';
      oldButton.replaceWith(fresh);
      fresh.addEventListener('click', event => {
        event.preventDefault();
        event.stopImmediatePropagation();
        runOwnImport(id === 'importReview').catch(err => {
          importBusy = false;
          activeUploadHandle = null;
          alert(err?.message || String(err));
        });
      });
    }
    setTextIfChanged(modalRoot.querySelector('#localPane > .muted'), 'Direct import saves immediately. Review before saving keeps temporary previews until you click Save. Original files are never re-encoded.');
    setTextIfChanged(modalRoot.querySelector('#urlPane > .muted'), 'Direct import saves immediately. Review before saving downloads temporary previews; only images you save join the library.');
    modalRoot.querySelectorAll('[data-close]').forEach(el => { el.disabled = false; });
  }

  const importModalObserver274 = new MutationObserver(() => queueMicrotask(hookImportModal274));
  importModalObserver274.observe(modalRoot, {childList:true, subtree:true});
  queueMicrotask(hookImportModal274);

  modalRoot.addEventListener('change', event => {
    if (event.target?.id !== 'fileInput') return;
    syncImportModalMirror();
    mirrorAddFiles(event.target.files || []);
  }, true);
  modalRoot.addEventListener('drop', event => {
    const path = event.composedPath?.() || [];
    if (!path.some(node => node?.id === 'fileDropZone')) return;
    event.preventDefault();
    syncImportModalMirror();
    mirrorAddFiles(event.dataTransfer?.files || []);
  }, true);
  // Prevent the browser's native file-drop navigation before it can start a page load.
  host.addEventListener('dragover', event => {
    const path = event.composedPath?.() || [];
    if (path.some(node => node?.id === 'fileDropZone')) event.preventDefault();
  }, true);
  host.addEventListener('drop', event => {
    const path = event.composedPath?.() || [];
    if (path.some(node => node?.id === 'fileDropZone')) event.preventDefault();
  }, true);

  async function sha256File(file) {
    if (!file || file.size > 128 * 1024 * 1024) return null;
    try {
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      return [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2, '0')).join('');
    } catch (_) { return null; }
  }

  async function nativeLibrary(timeoutMs=12000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(`${API}/api/library?cb=${Date.now()}-${Math.random()}`, {
        method:'GET',
        cache:'no-store',
        signal:controller.signal,
      });
      if (!res.ok) throw new Error(`Library request failed (${res.status})`);
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function confirmImportedFile(characterId, file, sha, beforeIds, categories, beforeItem, deadlineMs=120000) {
    const deadline = Date.now() + deadlineMs;
    await sleep(300);
    while (!importCancel && Date.now() < deadline) {
      try {
        let lib;
        try { lib = await nativeLibrary(8000); }
        catch (_) { lib = await gmRequest({path:'/api/library', timeout:8000}); }
        const item = (lib?.media || []).find(m => {
          if (m.character_id !== characterId) return false;
          if (sha) return m.sha256 === sha;
          return !beforeIds.has(m.id) && m.original_name === file.name;
        });
        if (item) {
          const duplicate = beforeIds.has(item.id);
          if (!duplicate) return {item, duplicate:false, confirmed:true};
          if (item.media_type === 'video') return {item, duplicate:true, confirmed:true};
          const required = Array.isArray(categories) ? categories : [];
          const beforeCats = Array.isArray(beforeItem?.categories) ? beforeItem.categories : [];
          const nowCats = Array.isArray(item.categories) ? item.categories : [];
          const noChangeNeeded = required.every(id => beforeCats.includes(id));
          const serverAppliedChange = required.every(id => nowCats.includes(id));
          if (noChangeNeeded || serverAppliedChange) return {item, duplicate:true, confirmed:true};
        }
      } catch (_) {}
      await sleep(450);
    }
    throw new Error(importCancel ? 'Import canceled' : 'The import could not be confirmed.');
  }

  function importToken274() {
    try { return `nai_${crypto.randomUUID().replace(/-/g, '')}`; }
    catch (_) { return `nai_${Date.now()}_${Math.random().toString(36).slice(2)}`; }
  }

  async function importJobStatus274(token) {
    // Same rule as refreshLibrary: avoid native HTTPS-page -> HTTP-localhost fetches.
    // GM_xmlhttpRequest is already authorized for this companion and does not incur the
    // browser private-network delay before every status poll.
    try {
      return await gmRequest({path:`/api/import/status/${encodeURIComponent(token)}`, timeout:5000});
    } catch (_) {
      return null;
    }
  }

  const rapidSize=()=>{try{return Math.max(75,Math.min(220,Number(localStorage.getItem('nai-rapid-thumb-size'))||110));}catch(_){return 110;}};
  function markRapidEdited(m=currentReviewMedia()){if(!m)return;m.rapid_edited=true;const tile=[...modalRoot.querySelectorAll('.naiQueueThumb270')].find(t=>t.dataset.id===m.id);if(tile&&!tile.querySelector('.naiRapidEdited')){const badge=document.createElement('span');badge.className='naiRapidEdited';badge.textContent='✎';badge.title='Edited in Rapid Review';tile.append(badge);}}
  const rapidPost=(path,body)=>gmRequest({method:'POST',path,headers:{'Content-Type':'application/json'},data:JSON.stringify(body)});
  let queueStateWrite=Promise.resolve(),queueStateTimer=null,queueObserver=null;
  function pendingMode(){return reviewSession?.mode==='pending';}
  async function persistQueueState(){
    if(!pendingMode())return;
    captureReviewChoices();
    const session=reviewSession,owner=mediaById(session.ids[0])?.character_id;if(!owner)return;
    const choices=Object.fromEntries(session.ids.map(id=>{const m=mediaById(id);return [id,{categories:m.categories||[],favorite:!!m.favorite,featured:!!m.featured,needs_replacement:!!m.needs_replacement,in_review:!!m.in_review,rapid_main:!!m.rapid_main,rapid_edited:!!m.rapid_edited,crop_top:m.crop_top||0,crop_bottom:m.crop_bottom||0}];}));
    const body={character_id:owner,choices,current_id:session.ids[session.index],selected_ids:[...(session.selected||[])],scroll_top:modalRoot.querySelector('#naiQueueStrip270')?.scrollTop ?? session.scrollTop ?? 0};
    queueStateWrite=queueStateWrite.catch(()=>{}).then(()=>rapidPost('/api/rapid-review/state',body));
    await queueStateWrite;
  }
  root.naiPersistRapidChoices=()=>{clearTimeout(queueStateTimer);queueStateTimer=setTimeout(()=>persistQueueState().catch(e=>{const el=modalRoot.querySelector('#naiRapidStatus');if(el){el.textContent='Could not save queue choices: '+e.message;el.setAttribute('role','alert');}}),250);};
  function resumeButton(){
    let button=root.getElementById('naiResumeRapid');if(button)return button;
    button=document.createElement('button');button.id='naiResumeRapid';button.textContent='Resume Rapid Review';button.disabled=true;
    root.getElementById('randomBtn')?.before(button);button.onclick=()=>resumeRapid().catch(e=>alert(e.message));return button;
  }
  async function updateResumeButton(){
    const button=resumeButton(),owner=currentCharacterId();button.hidden=!owner||owner.startsWith('__');if(button.hidden)return;
    try{const queue=await gmRequest({path:'/api/rapid-review?character_id='+encodeURIComponent(owner)});button.textContent=`Resume Rapid Review · ${queue.items.length}`;button.disabled=!queue.items.length;button.hidden=!queue.items.length;}
    catch(_){button.hidden=true;}
  }
  async function resumeRapid(){
    if(reviewSession?.busy)return;
    const owner=currentCharacterId();const queue=await gmRequest({path:'/api/rapid-review?character_id='+encodeURIComponent(owner)});
    await refreshLibrary();if(!queue.items.length){await updateResumeButton();return;}
    discardReviewDrafts();
    for(const media of queue.items)drafts.set(media.id,{media,file:null,url:`${API}/api/media/${media.id}/original`,durable:true,persistedId:null,cropDirty:false});
    const ids=queue.items.map(m=>m.id),saved=queue.state||{};
    await openReviewQueue(ids,'pending',saved);
  }
  async function resolvePending(action,ids,extra={}){
    if(!ids.length)throw Error('Select at least one image.');
    captureReviewChoices();clearTimeout(queueStateTimer);await persistQueueState();
    const owner=mediaById(ids[0]).character_id;
    const result=await rapidPost('/api/rapid-review/resolve',{character_id:owner,action,media_ids:ids,...extra});
    const removed=new Set(result.resolved_ids);for(const id of removed){drafts.delete(id);reviewSession.choices.delete(id);reviewSession.selected?.delete(id);}
    const before=reviewSession.ids,previous=reviewSession.index;
    reviewSession.ids=before.filter(id=>!removed.has(id));reviewSession.selected=new Set(reviewSession.ids);reviewSession.index=Math.max(0,Math.min(previous-before.slice(0,previous).filter(id=>removed.has(id)).length,reviewSession.ids.length-1));
    if(result.duplicate_ids?.length)alert(`${result.duplicate_ids.length} already-imported duplicate(s) removed from the queue. Their existing library images were left unchanged.`);
    await refreshLibrary();await updateResumeButton();return result;
  }
  async function bulkReview(){
    if(!reviewSession||reviewSession.busy)return;
    const ids=[...(reviewSession.selected||[])];if(!ids.length)return alert('Select at least one image.');
    reviewSession.busy=true;
    try{
      if(pendingMode())await resolvePending('review',ids);
      else{for(const id of ids){const m=mediaById(id);m.in_review=true;await persistReviewMedia(m);}reviewSession.ids=reviewSession.ids.filter(id=>!ids.includes(id));reviewSession.index=0;reviewSession.selected.clear();}
      reviewSession.busy=false;if(!reviewSession.ids.length)return finishReviewQueue();await renderReviewQueue();
    }catch(e){reviewSession.busy=false;alert(e.message);await renderReviewQueue();}
  }
  async function discardPendingQueue(){
    if(!pendingMode()||reviewSession.busy)return;
    if(!confirm(`Discard all ${reviewSession.ids.length} remaining queue items? This removes pending copies only. Original source files and saved library images are kept.`))return;
    reviewSession.busy=true;
    try{await resolvePending('discard',[...reviewSession.ids]);reviewSession.busy=false;await finishReviewQueue();}
    catch(e){reviewSession.busy=false;alert(e.message);}
  }

  let chunkUploadsAvailable = false;

  async function uploadFileChunked(file, characterId, categories, sourceUrl='', pending=false) {
    const token = importToken274();
    const chunkSize = 16 * 1024 * 1024;
    const started = performance.now();
    let canceled = false, requestHandle = null, rejectPending = null, cleanupStarted = false;
    const checkCanceled = () => { if (canceled) throw new Error('Import canceled'); };
    const cleanup = () => {
      if (cleanupStarted) return;
      cleanupStarted = true;
      gmRequest({method:'POST', path:`/api/import/chunked/${token}/cancel`,
        headers:{'Content-Type':'application/json'}, data:'{}', timeout:15000})
        .catch(() => console.warn('[NovelAI Media] Temporary upload cleanup deferred until companion restart.'));
    };
    const control = {abort() {
      if (canceled) return;
      canceled = true;
      rejectPending?.(new Error('Import canceled'));
      try { requestHandle?.abort?.(); } catch (_) {}
      cleanup();
    }};
    activeUploadHandle = control;
    let transferBar;
    const progress = (message, bytes) => {
      if (canceled || activeUploadHandle !== control) return;
      let el = modalRoot.querySelector('#naiUploadProgress253');
      if (!el) {
        const side = modalRoot.querySelector('.reviewSide');
        if (side) {
          el = document.createElement('div'); el.id = 'naiUploadProgress253';
          el.className = 'muted'; el.setAttribute('role','status');
          el.style.marginTop = '10px'; side.appendChild(el);
        } else el = modalRoot.querySelector('#importStatus');
      }
      if (!el) return;
      el.textContent = message;
      if (!transferBar) {
        transferBar = document.createElement('progress');
        transferBar.style.cssText='width:100%;min-height:10px;accent-color:#8e85ff';
        transferBar.setAttribute('aria-label','Current file upload');
        el.after(transferBar);
      }
      if (bytes == null || !file.size) transferBar.removeAttribute('value');
      else { transferBar.max=file.size; transferBar.value=bytes; }
    };
    const request = (path, body, timeout=30000) => new Promise((resolve, reject) => {
      checkCanceled();
      let settled = false;
      const finish = (err, value) => {
        if (settled) return;
        settled = true; clearTimeout(timer); rejectPending = null;
        if (err) reject(err); else resolve(value);
      };
      const timer = setTimeout(() => {
        const error = new Error('The import stopped responding. You can retry Save or use X to skip this file.');
        error.retryable = true;
        finish(error);
        try { requestHandle?.abort?.(); } catch (_) {}
      }, timeout);
      rejectPending = err => finish(err);
      const fail = message => {
        const error = new Error(message); error.retryable = true; finish(error);
      };
      try {
        requestHandle = GM_xmlhttpRequest({method:body === null ? 'GET' : 'POST', url:`${API}${path}`,
          headers:{Origin:'https://novelai.net', 'Content-Type':'application/json'},
          data:body === null ? null : JSON.stringify(body), timeout,
          onload:res => {
            let value;
            try { value = JSON.parse(res.responseText || '{}'); }
            catch (_) { fail('The companion returned an invalid upload response.'); return; }
            if (res.status >= 200 && res.status < 300) finish(null, value);
            else {
              const error = new Error(value.error || `Upload failed (${res.status})`);
              error.retryable = res.status === 0 || res.status >= 500;
              finish(error);
            }
          },
          onerror:()=>fail('Could not reach the local companion during import.'),
          ontimeout:()=>fail('The upload step timed out. Retry Save or use X to skip this file.'),
          onabort:()=>finish(new Error('Import canceled')),
        });
      } catch (err) { finish(err); }
    });
    const post = async (action, body, timeout=30000) => {
      for (let attempt=0; ; attempt++) {
        checkCanceled();
        try { return await request(`/api/import/chunked/${token}/${action}`, body, timeout); }
        catch (err) { if (canceled || !err.retryable || attempt >= 1) throw err; }
      }
    };
    try {
      progress('Preparing upload…');
      if (!chunkUploadsAvailable) {
        const health = await request('/api/health', null);
        checkCanceled();
        if (!health?.chunked_uploads) throw new Error('Restart the companion to install the update for larger file imports, then retry Save.');
        chunkUploadsAvailable = true;
      }
      const ready = await post('start', {character_id:characterId, filename:file.name || 'upload',
        size:file.size, content_type:file.type || '', categories:Array.isArray(categories) ? categories : [], source_url:sourceUrl,pending_review:pending});
      let offset = ready.offset;
      if (!Number.isSafeInteger(offset) || offset < 0 || offset > file.size) throw new Error('Invalid upload position from companion.');
      while (offset < file.size) {
        checkCanceled();
        progress(`Saving ${formatBytes(offset)} / ${formatBytes(file.size)} (${Math.floor(offset/file.size*100)}%)…`, offset);
        const bytes = new Uint8Array(await file.slice(offset, offset + chunkSize).arrayBuffer());
        checkCanceled();
        const digest = await crypto.subtle.digest('SHA-256', bytes);
        checkCanceled();
        const sha256 = [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2,'0')).join('');
        const pieces = [];
        for (let i=0; i<bytes.length; i+=32768) pieces.push(String.fromCharCode(...bytes.subarray(i,i+32768)));
        const data = btoa(pieces.join(''));
        const result = await post('chunk', {offset, data, sha256});
        if (result.offset !== offset + bytes.length) throw new Error('Companion acknowledged an unexpected upload position.');
        offset = result.offset;
      }
      checkCanceled();
      progress('Upload complete. Checking and saving file…');
      const result = await post('finish', {}, 120000);
      checkCanceled();
      if (!result?.item?.id) throw new Error('The companion did not confirm the saved file.');
      console.info(`[NovelAI Media timing] chunked import response: ${Math.round(performance.now()-started)} ms`);
      progress('File saved. Updating categories…');
      return result;
    } catch (err) {
      cleanup();
      progress(err?.message || 'Import failed.');
      throw err;
    } finally {
      transferBar?.remove();
      if (activeUploadHandle === control) activeUploadHandle = null;
    }
  }

  async function uploadFileResilient(file, characterId, categories, sourceUrl='') {
    if (file.size > 8 * 1024 * 1024) return uploadFileChunked(file, characterId, categories, sourceUrl);
    // Small files retain the single-request path; larger files must stay below the
    // browser extension message cap by using bounded, ASCII-encoded chunks.
    const form = new FormData();
    form.append('character_id', characterId);
    form.append('categories', JSON.stringify(Array.isArray(categories) ? categories : []));
    form.append('file', file, file.name || 'upload');
    if (sourceUrl) form.append('source_url', sourceUrl);
    const started = performance.now();
    return await new Promise((resolve, reject) => {
      activeUploadHandle = GM_xmlhttpRequest({
        method:'POST',
        url:`${API}/api/import/file`,
        data:form,
        // A stuck companion request must not permanently lock Rapid Review.  Users can
        // also close a save in progress, which aborts this request and restores controls.
        timeout:90000,
        headers:{Origin:'https://novelai.net'},
        onload:res => {
          activeUploadHandle = null;
          const elapsed = Math.round(performance.now() - started);
          console.info(`[NovelAI Media timing] local import response: ${elapsed} ms`);
          if (res.status >= 200 && res.status < 300) {
            try { resolve(JSON.parse(res.responseText || '{}')); }
            catch (_) { resolve(null); }
            return;
          }
          let message = `Request failed (${res.status})`;
          try { message = JSON.parse(res.responseText || '{}').error || message; } catch (_) {}
          reject(new Error(message));
        },
        onerror:()=>{
          activeUploadHandle = null;
          reject(new Error(importCancel ? 'Import canceled' : 'Could not connect to the local NovelAI Media Library program.'));
        },
        ontimeout:()=>{
          activeUploadHandle = null;
          reject(new Error(importCancel ? 'Import canceled' : 'The local media request timed out.'));
        },
        onabort:()=>{
          activeUploadHandle = null;
          reject(new Error('Import canceled'));
        },
      });
    });
  }

  async function confirmImportedUrl(characterId, url, beforeIds, categories, beforeItem, deadlineMs=120000) {
    const deadline = Date.now() + deadlineMs;
    await sleep(500);
    while (!importCancel && Date.now() < deadline) {
      try {
        const lib = await gmRequest({path:'/api/library', timeout:12000});
        const item = (lib?.media || []).find(m =>
          m.character_id === characterId &&
          (!beforeIds.has(m.id) || m.source?.url === url) &&
          m.source?.kind === 'url' && m.source?.url === url
        );
        if (item) {
          const duplicate = beforeIds.has(item.id);
          if (!duplicate) return {item, duplicate:false, confirmed:true};
          if (item.media_type === 'video') return {item, duplicate:true, confirmed:true};
          const required = Array.isArray(categories) ? categories : [];
          const beforeCats = Array.isArray(beforeItem?.categories) ? beforeItem.categories : [];
          const nowCats = Array.isArray(item.categories) ? item.categories : [];
          const noChangeNeeded = required.every(id => beforeCats.includes(id));
          const serverAppliedChange = required.every(id => nowCats.includes(id));
          if (noChangeNeeded || serverAppliedChange) return {item, duplicate:true, confirmed:true};
        }
      } catch (_) {}
      await sleep(600);
    }
    return null;
  }

  async function uploadUrlResilient(url, characterId, categories) {
    const before = library || await refreshLibrary();
    const beforeIds = new Set((before.media || []).map(m => m.id));
    const beforeItem = (before.media || []).find(m =>
      m.character_id === characterId && m.source?.kind === 'url' && m.source?.url === url
    ) || null;
    let requestReject = null;
    const requestPromise = new Promise((resolve, reject) => {
      activeUploadHandle = GM_xmlhttpRequest({
        method:'POST', url:`${API}/api/import/url`, timeout:300000,
        headers:{Origin:'https://novelai.net','Content-Type':'application/json'},
        data:JSON.stringify({character_id:characterId, categories, url}),
        onload:res => {
          activeUploadHandle = null;
          if (res.status >= 200 && res.status < 300) {
            try { resolve(JSON.parse(res.responseText || '{}')); } catch (_) { resolve(null); }
          } else {
            let message = `Request failed (${res.status})`;
            try { message = JSON.parse(res.responseText || '{}').error || message; } catch (_) {}
            reject(new Error(message));
          }
        },
        onerror:()=>{ activeUploadHandle = null; reject(new Error(importCancel ? 'Import canceled' : 'Could not connect to the local NovelAI Media Library program.')); },
        ontimeout:()=>{ activeUploadHandle = null; reject(new Error(importCancel ? 'Import canceled' : 'The local media request timed out.')); },
      });
    }).catch(err => { requestReject = err; return null; });
    const confirmPromise = confirmImportedUrl(characterId, url, beforeIds, categories, beforeItem).catch(() => null);
    while (!importCancel) {
      const winner = await Promise.race([
        requestPromise.then(value => ({source:'request', value})),
        confirmPromise.then(value => ({source:'confirm', value})),
      ]);
      if (winner.value?.item?.id) {
        if (winner.source === 'confirm' && activeUploadHandle?.abort) {
          try { activeUploadHandle.abort(); } catch (_) {}
          activeUploadHandle = null;
        }
        return winner.value;
      }
      const other = winner.source === 'request' ? await confirmPromise : await requestPromise;
      if (other?.item?.id) return other;
      break;
    }
    if (importCancel) throw new Error('Import canceled');
    throw requestReject || new Error('The URL import could not be confirmed.');
  }

  function importSelectedCategories() {
    return [...modalRoot.querySelectorAll('#importCats input[data-catid]:checked')].map(x => x.dataset.catid).filter(Boolean);
  }

  modalRoot.addEventListener('click', event => {
    if (event.target?.closest?.('#clearFiles')) {
      mirroredFiles = [];
      return;
    }
    if (!importBusy || !event.target?.closest?.('[data-close]')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    importCancel = true;
    importBusy = false;
    try { activeUploadHandle?.abort?.(); } catch (_) {}
    activeUploadHandle = null;
    mirroredFiles = [];
    modalRoot.innerHTML = '';
    refreshBtn?.click();
    schedulePseudoSync();
    scheduleMainFilter();
  }, true);

  async function runOwnImport(reviewAfter) {
    if (importBusy) return;
    const dropZone = syncImportModalMirror();
    if (!dropZone) return;
    const isUrl = !modalRoot.querySelector('#urlPane')?.classList.contains('hidden');
    const urls = isUrl ? String(modalRoot.querySelector('#urlInput')?.value || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean) : [];
    const jobs = isUrl ? urls.map(url => ({kind:'url', url})) : orderedReviewFiles(mirroredFiles).map(file => ({kind:'file', file}));
    const status = modalRoot.querySelector('#importStatus');
    const progress = modalRoot.querySelector('#importProgress');
    const bar = progress?.firstElementChild;
    if (!jobs.length) {
      if (status) { status.textContent = 'Choose at least one file or URL.'; status.classList.add('bad'); }
      return;
    }

    importBusy = true;
    importCancel = false;
    const categories = importSelectedCategories();
    const characterId = currentCharacterId();
    progress?.classList.remove('hidden','indeterminate');
    if (progress) {
      progress.setAttribute('role','progressbar');
      progress.setAttribute('aria-label','Import progress');
      progress.setAttribute('aria-valuemax',String(jobs.length));
    }
    function completed(count) {
      progress?.setAttribute('aria-valuenow',String(count));
      if (bar) bar.style.width = (100*count/jobs.length)+'%';
    }
    completed(0);
    if (reviewAfter) {
      try {
        if(status)status.textContent='Preparing Rapid Review…';
        const health=await gmRequest({path:'/api/health'});if(!health.persistent_rapid_review)throw Error('Restart the companion to enable the persistent Rapid Review queue.');
        let prepared=0;
        for (const job of jobs) {
          if(importCancel)break;
          if(status)status.textContent=`Saving queue file ${prepared+1} of ${jobs.length}…`;
          const file=job.kind==='file'?job.file:await downloadUrlPreview(job.url);
          if(importCancel)break;
          await uploadFileChunked(file,characterId,categories,job.url||'',true);prepared++;completed(prepared);
        }
        mirroredFiles=[];
        if(prepared && !importCancel)await resumeRapid();
        else await updateResumeButton();
      } catch(err){await updateResumeButton();throw Error(err.message+' Files already saved to the queue are retained. Use Resume Rapid Review.');}
      finally{progress?.classList.add('hidden');importBusy=false;activeUploadHandle=null;}
      return;
    }
    const importedIds = [];
    const errors = [];

    modalRoot.querySelectorAll('button,input,textarea').forEach(el => { if (!el.matches('[data-close]')) el.disabled = true; });
    modalRoot.querySelectorAll('[data-close]').forEach(el => { el.disabled = false; });

    const oldCancel = modalRoot.querySelector('#importCancelBtn');
    const cancel = oldCancel?.cloneNode(true);
    if (oldCancel && cancel) {
      cancel.removeAttribute('data-close');
      cancel.disabled = false;
      cancel.textContent = 'Cancel Import';
      oldCancel.replaceWith(cancel);
      cancel.addEventListener('click', event => {
        event.preventDefault();
        importCancel = true;
        try { activeUploadHandle?.abort?.(); } catch (_) {}
        activeUploadHandle = null;
        if (status) status.textContent = 'Canceling import…';
        setTimeout(() => {
          if (modalRoot.querySelector('#fileDropZone')) modalRoot.innerHTML = '';
          refreshBtn?.click();
          schedulePseudoSync();
          scheduleMainFilter();
        }, 0);
      });
    }

    if (status) {
      status.classList.remove('bad');
      status.textContent = `Starting import of ${jobs.length} item${jobs.length === 1 ? '' : 's'}…`;
    }

    try {
      // Do not refresh the entire library here. In 2.7.4 this request could stall
      // before the upload even started, producing the exact blank-status screen.
      for (let i = 0; i < jobs.length; i++) {
        if (importCancel) break;
        const job = jobs[i];
        if (status) {
          status.classList.remove('bad');
          status.textContent = `Importing ${i + 1} of ${jobs.length}… ${job.kind === 'file' ? job.file.name : job.url}`;
        }
        completed(i);
        try {
          const result = job.kind === 'file'
            ? await uploadFileResilient(job.file, characterId, categories)
            : await uploadUrlResilient(job.url, characterId, categories);
          if (result?.item?.id) {
            if (!importedIds.includes(result.item.id)) importedIds.push(result.item.id);
            if (library && Array.isArray(library.media)) {
              const existingIndex = library.media.findIndex(m => m.id === result.item.id);
              if (existingIndex >= 0) library.media[existingIndex] = result.item;
              else library.media.push(result.item);
            }
          }
        } catch (err) {
          if (importCancel) break;
          errors.push(`${job.kind === 'file' ? job.file.name : job.url}: ${err?.message || err}`);
        }
      }
      if (!importCancel) completed(jobs.length);

      if (importCancel) {
        progress?.classList.add('hidden');
        if (status) status.textContent = `Import canceled. Imported ${importedIds.length} item(s).`;
        return;
      }
      if (status) status.textContent = `Imported ${importedIds.length} item(s)${errors.length ? `; ${errors.length} failed` : ''}.`;
      if (errors.length) console.warn('[NovelAI Media] import errors', errors);

      if (reviewAfter && importedIds.length) {
        mirroredFiles = [];
        const reviewStarted = performance.now();
        modalRoot.innerHTML = '';
        await openReviewQueue(importedIds, 'import');
        console.info(`[NovelAI Media timing] Rapid Review opened: ${Math.round(performance.now() - reviewStarted)} ms`);
      } else if (importedIds.length || !errors.length) {
        mirroredFiles = [];
        setTimeout(() => {
          modalRoot.innerHTML = '';
          refreshBtn?.click();
          schedulePseudoSync();
          scheduleMainFilter();
        }, 300);
      } else {
        modalRoot.querySelectorAll('button,input,textarea').forEach(el => el.disabled = false);
        if (status) status.classList.add('bad');
      }
    } finally {
      importBusy = false;
      activeUploadHandle = null;
    }
  }

  root.addEventListener('click', event => {
    const button = event.target?.closest?.('#importReview,#importDirect');
    if (!button) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    runOwnImport(button.id === 'importReview').catch(err => {
      importBusy = false;
      activeUploadHandle = null;
      alert(err?.message || String(err));
    });
  }, true);

  function orderedReviewFiles(files) {
    // Use descending natural filename order so numbered batches remain intuitive:
    // Image_1000, Image_999, Image_998 (rather than lexicographic 998, 999, 1000).
    // Array#sort is stable in supported browsers, so identical names retain picker order.
    return [...files].sort((a, b) => String(b?.name || '').localeCompare(String(a?.name || ''), undefined, {numeric:true, sensitivity:'base'}));
  }

  async function downloadUrlPreview(url) {
    return new Promise((resolve, reject) => {
      activeUploadHandle = GM_xmlhttpRequest({
        method:'POST', url:`${API}/api/preview/url`, responseType:'blob', timeout:300000,
        headers:{Origin:'https://novelai.net','Content-Type':'application/json'}, data:JSON.stringify({url}),
        onload:async res => {
          activeUploadHandle = null;
          if (res.status >= 200 && res.status < 300) {
            const header = /(?:^|\n)x-novelai-filename:\s*([^\r\n]+)/i.exec(res.responseHeaders || '');
            const name = header ? decodeURIComponent(header[1].trim()) : 'download';
            resolve(new File([res.response], name, {type:res.response.type}));
          } else {
            let message = res.status === 404 ? 'URL previews need companion runtime 2.7.9. Let the running companion update, then try again.' : `Preview failed (${res.status})`;
            try { message = JSON.parse(await res.response.text()).error || message; } catch (_) {}
            reject(new Error(message));
          }
        },
        onerror:()=>{ activeUploadHandle = null; reject(new Error('Could not download this URL preview.')); },
        ontimeout:()=>{ activeUploadHandle = null; reject(new Error('URL preview timed out.')); },
        onabort:()=>{ activeUploadHandle = null; reject(new Error('Preview canceled.')); },
      });
    });
  }

  function addReviewDraft(file, characterId, categories, sourceUrl='') {
    const id = `draft_${importToken274()}`;
    const video = file.type.startsWith('video/') || /\.(mp4|webm|mov|m4v|avi|mkv)$/i.test(file.name);
    const media = {id, character_id:characterId, original_name:file.name, media_type:video?'video':'image',
      categories:categories.filter(id => ((library?.characters || []).find(c => c.id === characterId)?.categories || []).some(cat => cat.id === id && (cat.media_type || 'image') === (video ? 'video' : 'image'))), favorite:false, featured:false, needs_replacement:false, in_review:false, crop_top:0, crop_bottom:0};
    drafts.set(id, {media, file, sourceUrl, url:URL.createObjectURL(file), persistedId:null, setPlan:null, cropDirty:false});
    return id;
  }

  function discardReviewDrafts() {
    for (const draft of drafts.values()) URL.revokeObjectURL(draft.url);
    drafts.clear();
  }

  function captureReviewChoices() {
    const m = currentReviewMedia();
    if (!m) return;
    const before=JSON.stringify([m.categories,!!m.favorite,!!m.featured,!!m.needs_replacement,!!m.in_review,!!m.rapid_main]);
    m.rapid_main=!!modalRoot.querySelector('#naiRapidMain')?.checked;
    m.categories = [...modalRoot.querySelectorAll('#reviewCats input[data-catid]:checked')].map(x => x.dataset.catid).filter(Boolean);
    if (m.media_type === 'video') {
      m.favorite = !!modalRoot.querySelector('#naiReviewVideoFavorite270')?.checked;
      m.featured = !!modalRoot.querySelector('#naiReviewVideoFeatured270')?.checked;
      m.in_review = !!modalRoot.querySelector('#naiReviewHold270')?.checked;
    }
    else {
      m.favorite = !!modalRoot.querySelector('#naiReviewFavorite270')?.checked;
      m.featured = !!modalRoot.querySelector('#naiReviewFeatured270')?.checked;
      m.needs_replacement = !!modalRoot.querySelector('#naiReviewReplacement270')?.checked;
      m.in_review = !!modalRoot.querySelector('#naiReviewHold270')?.checked;
    }
    if(before!==JSON.stringify([m.categories,!!m.favorite,!!m.featured,!!m.needs_replacement,!!m.in_review,!!m.rapid_main])||drafts.get(m.id)?.cropDirty)markRapidEdited(m);
    reviewSession.choices?.set(m.id, {rapid_main:!!m.rapid_main,rapid_edited:!!m.rapid_edited,categories:[...(m.categories || [])], in_review:m.in_review, favorite:m.favorite, featured:!!m.featured, needs_replacement:!!m.needs_replacement});
  }

  async function applyReviewSet(plan, ids, characterId) {
    if (!plan || !ids.length) return;
    // Re-read membership before merging; saved queue items must not replace existing members.
    await refreshLibrary();
    if (plan.id) {
      const set = setById(plan.id);
      if (!set) throw new Error('The assigned set no longer exists. Choose another set.');
      const merged = [...new Set([...(set.media_ids || []), ...ids])];
      await gmRequest({method:'POST', path:`/api/sets/${encodeURIComponent(plan.id)}`, headers:{'Content-Type':'application/json'},
        data:JSON.stringify({media_ids:merged, cover_media_id:set.cover_media_id || merged[0],cover_source:set.cover_media_id?(set.cover_source || 'unknown'):'auto'})});
    } else {
      const set = await gmRequest({method:'POST', path:'/api/sets', headers:{'Content-Type':'application/json'},
        data:JSON.stringify({character_id:characterId, name:plan.name, media_ids:ids, cover_media_id:ids[0],cover_source:'auto'})});
      plan.id = set.id;
    }
  }

  // ----- Review / Rapid Review -------------------------------------------------
  let reviewSession = null;
  let queueSetOverlay = null;

  let rapidFullscreen=null;
  function closeRapidFullscreen(){
    if(!rapidFullscreen)return;const {stage,button,focus}=rapidFullscreen;rapidFullscreen=null;
    stage.classList.remove('naiRapidFullscreen');stage.removeAttribute('role');stage.removeAttribute('aria-modal');button.remove();
    if(focus?.isConnected)focus.focus({preventScroll:true});
  }
  function openRapidFullscreen(stage){
    if(rapidFullscreen||reviewSession?.busy||!stage.querySelector('img'))return;
    const focus=root.activeElement,button=document.createElement('button');button.className='naiRapidFullscreenClose';button.textContent='×';button.setAttribute('aria-label','Close fullscreen');button.title='Close fullscreen (Escape)';
    button.onclick=e=>{e.stopPropagation();closeRapidFullscreen();};stage.append(button);stage.classList.add('naiRapidFullscreen');stage.setAttribute('role','dialog');stage.setAttribute('aria-modal','true');rapidFullscreen={stage,button,focus};button.focus({preventScroll:true});
  }
  window.addEventListener('keydown',event=>{
    if(!rapidFullscreen)return;
    if(event.key==='Escape'){event.preventDefault();closeRapidFullscreen();}
    else if(event.key==='Tab'){event.preventDefault();rapidFullscreen.button.focus();}
    else if(event.key==='Enter'||event.key===' '){event.preventDefault();closeRapidFullscreen();}
    event.stopImmediatePropagation();
  },true);

  function revokeSessionUrls() {
    closeRapidFullscreen();
    if (!reviewSession) return;
    root.naiReleaseReviewCrop?.(modalRoot.querySelector('#reviewStage'));
    for (const url of reviewSession.urls || []) {
      try { URL.revokeObjectURL(url); } catch (_) {}
    }
    reviewSession.urls = [];
  }

  async function finishReviewQueue(force=false) {
    if (reviewSession?.busy && !force) return;
    if(pendingMode() && reviewSession.ids.length){try{clearTimeout(queueStateTimer);await persistQueueState();}catch(e){alert('Queue files are retained, but choices could not be saved: '+e.message);return;}}
    queueObserver?.disconnect();
    revokeSessionUrls();
    discardReviewDrafts();
    queueSetOverlay?.remove(); queueSetOverlay = null;
    reviewSession = null;
    updateResumeButton();
    modalRoot.innerHTML = '';
    try { await refreshLibrary(); } catch (_) {}
    refreshBtn?.click();
    schedulePseudoSync();
    scheduleMainFilter();
  }

  async function openReviewQueue(ids, mode='import', restored={}) {
    // Imported items are merged into the in-memory library immediately, so Rapid Review
    // can open without waiting on another /api/library round trip.
    if (mode !== 'import' && mode !== 'pending') {
      try { await refreshLibrary(); } catch (_) {}
    }
    const queue = [...new Set(ids)].filter(id => mediaById(id));
    if (!queue.length) return;
    reviewSession = {
      ids:queue,
      index:Math.max(0,queue.indexOf(restored.current_id)),
      selected:new Set(Array.isArray(restored.selected_ids)?[...restored.selected_ids.filter(id=>queue.includes(id)),...queue.filter(id=>!(restored.known_ids||queue).includes(id))]:queue),
      scrollTop:restored.scroll_top||0,
      tileSize:rapidSize(),
      mode,
      saved:new Set(),
      choices:new Map(),
      busy:false,
      urls:[],
      canceled:false,
    };
    await renderReviewQueue();
  }

  async function loadQueueThumb(id, img) {
    if (!id || !img?.isConnected) return;
    // Let the browser stream/cache the local thumbnail directly instead of waiting for
    // Tampermonkey to download the entire Blob before anything can paint.
    if(drafts.has(id))img.src=drafts.get(id).url;else await root.naiLoadThumbnail(id,img);
  }

  function currentReviewMedia() {
    if (!reviewSession) return null;
    return mediaById(reviewSession.ids[reviewSession.index]);
  }

  async function persistReviewMedia(m, keepHolding=false) {
    if (!m) return null;
    const draft = drafts.get(m.id);
    let id = draft?.persistedId || m.id;
    if (draft && !draft.persistedId) {
      const result = await uploadFileResilient(draft.file, m.character_id, m.categories, draft.sourceUrl);
      if (!result?.item?.id) throw new Error('The media item could not be saved. Please try again.');
      id = draft.persistedId = result.item.id;
      // Remember registration immediately: a later metadata failure must not re-upload on retry.
    }
    const post = async (action, data) => gmRequest({method:'POST', path:`/api/media/${encodeURIComponent(id)}/${action}`,
      headers:{'Content-Type':'application/json'}, data:JSON.stringify(data)});
    const placement={categories:m.categories,...(m.rapid_main?{[m.media_type==='video'?'in_videos':'in_all']:true}:{})};
    const categorized=await post('categories',placement);
    await post('favorite', {favorite:m.favorite});
    await post('featured', {featured:!!m.featured});
    if (m.media_type !== 'video') {
      await post('needs-replacement', {needs_replacement:!!m.needs_replacement});
      if (draft?.cropDirty) {
        await post('crop', {top:m.crop_top, bottom:m.crop_bottom});
        draft.cropDirty = false;
      }
    }
    if(m.in_review)await post('review',{in_review:true});
    else if(!keepHolding && (categorized.in_review||categorized.in_purgatory)){await post('clear-holding',{});await post('categories',placement);}
    if (draft?.setPlan) await applyReviewSet(draft.setPlan, [id], m.character_id);
    return id;
  }

  async function saveCurrentReview() {
    if (!reviewSession) return;
    captureReviewChoices();
    const m = currentReviewMedia();
    if (!m) return;
    const id = await persistReviewMedia(m);
    if (id) reviewSession.saved.add(m.id);
  }

  async function assignReviewMediaToSet(selectedIds, setId, characterId, held=false, newGroup=null) {
    if (!reviewSession || (!setId && !newGroup)) return;
    if(pendingMode()){await resolvePending(held?'review_set_add':'set',selectedIds,{set_id:setId});return;}
    const beforeIds = [...reviewSession.ids];
    const beforeIndex = reviewSession.index;
    const selected = new Set(selectedIds);
    const savedIds = [];
    for (const queueId of selectedIds) {
      const m = mediaById(queueId);
      if (!m) continue;
      Object.assign(m, reviewSession.choices?.get(queueId) || {});
      if(!held)m.in_review=false;
      const persistedId = held&&!drafts.has(queueId)&&!m.rapid_edited?m.id:await persistReviewMedia(m,held);
      if (!persistedId) throw new Error('The media item could not be saved. Please try again.');
      savedIds.push(persistedId);
    }
    if (!savedIds.length) return;
    if(newGroup)await rapidPost('/api/review-sets',{...newGroup,character_id:characterId,media_ids:savedIds});
    else if(held)await rapidPost('/api/review-sets/'+setId+'/add',{media_ids:savedIds});
    else await applyReviewSet({id:setId, name:''}, savedIds, characterId);

    // Set assignment is an explicit save action: release draft URLs and remove every
    // assigned image from the review queue, leaving only unchecked items to review.
    for (const queueId of selected) {
      const draft = drafts.get(queueId);
      if (draft) {
        try { URL.revokeObjectURL(draft.url); } catch (_) {}
        drafts.delete(queueId);
      }
      reviewSession.choices?.delete(queueId);
      reviewSession.saved.delete(queueId);reviewSession.selected?.delete(queueId);
    }
    const removedBefore = beforeIds.slice(0, beforeIndex).filter(id => selected.has(id)).length;
    reviewSession.ids = beforeIds.filter(id => !selected.has(id));
    reviewSession.index = Math.max(0, Math.min(beforeIndex - removedBefore, reviewSession.ids.length - 1));
    await refreshLibrary();
  }

  async function reviewMove(delta) {
    if (!reviewSession || reviewSession.busy) return;
    const session = reviewSession;
    session.busy = true;
    modalRoot.querySelectorAll('button,input').forEach(el => { if (el.id !== 'naiReviewClose270') el.disabled = true; });
    try {
      if(pendingMode()){
        await resolvePending('save',[session.ids[session.index]]);session.busy=false;
        if(!session.ids.length)return finishReviewQueue();await renderReviewQueue();return;
      }
      await saveCurrentReview();
      if (session.canceled || reviewSession !== session) return;
      const next = session.index + delta;
      session.busy = false;
      if (next >= session.ids.length) {
        if (session.ids.length === 1) return finishReviewQueue();
        session.index = 0;
      } else session.index = Math.max(0, next);
      await renderReviewQueue();
    } catch (err) {
      if (!session.canceled) {
        alert(err?.message || String(err));
        modalRoot.querySelectorAll('button,input').forEach(el => el.disabled = false);
      }
    } finally { if (!session.canceled) session.busy = false; }
  }

  async function cancelBusyReview() {
    const session = reviewSession;
    if (!session) return;
    session.canceled = true;
    try { activeUploadHandle?.abort?.(); } catch (_) {}
    activeUploadHandle = null;
    // Discard only the interrupted file; its remaining queue previews stay open.
    const failedId = session.ids[session.index];
    const draft = drafts.get(failedId);
    if (draft) {
      try { URL.revokeObjectURL(draft.url); } catch (_) {}
      drafts.delete(failedId);
    }
    const nextIds = session.ids.filter(id => id !== failedId);
    if (!nextIds.length) {
      session.busy = false;
      return finishReviewQueue(true);
    }
    reviewSession = {
      ...session,
      ids:nextIds,
      index:Math.min(session.index, nextIds.length - 1),
      saved:new Set([...session.saved].filter(id => id !== failedId)),
      choices:new Map([...session.choices].filter(([id]) => id !== failedId)),
      busy:false,
      canceled:false,
    };
    await renderReviewQueue();
  }

  async function reviewJump(index) {
    if (!reviewSession || reviewSession.busy || index === reviewSession.index || index < 0 || index >= reviewSession.ids.length) return;
    captureReviewChoices();
    if(pendingMode())await persistQueueState();
    reviewSession.index = index;
    root.naiPersistRapidChoices();
    await renderReviewQueue();
  }

  function queuePreviewRange(total, index, requestedPage) {
    const pageSize = 14;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    const requested = Number.isInteger(requestedPage) ? requestedPage : Math.floor(index / pageSize);
    const page = Math.max(0, Math.min(pages - 1, requested));
    const start = page * pageSize;
    return {page, pages, start, end:Math.min(total, start + pageSize)};
  }

  function setReviewQuality(mediaId, text) {
    const output=modalRoot.querySelector('#naiReviewQuality284');
    const stage=modalRoot.querySelector('#reviewStage');
    if (output && stage?.dataset.naiReviewMediaId === mediaId) output.textContent=text;
  }
  function showReviewQuality(m, element) {
    const draft=drafts.get(m.id);
    const fileBytes=draft?.file?.size ?? m.file_bytes;
    const write = (width,height) => {
      if (Number(width)>0 && Number(height)>0) {
        m.width=Number(width); m.height=Number(height);
        setReviewQuality(m.id,`Source quality: ${width} × ${height} · ${formatBytes(fileBytes)}`);
      } else if (fileBytes != null) setReviewQuality(m.id,`Source quality: ${formatBytes(fileBytes)} · Dimensions unavailable`);
    };
    if (m.width && m.height) return write(m.width,m.height);
    if (element?.tagName === 'IMG') {
      if (element.complete) write(element.naturalWidth,element.naturalHeight);
      else element.addEventListener('load',()=>write(element.naturalWidth,element.naturalHeight),{once:true});
    } else if (element?.tagName === 'VIDEO') {
      element.addEventListener('loadedmetadata',()=>write(element.videoWidth,element.videoHeight),{once:true});
    }
    if (!draft) gmRequest({path:`/api/media/${encodeURIComponent(m.id)}/quality`,timeout:15000}).then(info=>{
      if (!info) return;
      Object.assign(m,info);
      write(info.width,info.height);
    }).catch(()=>{ if (fileBytes != null) setReviewQuality(m.id,`Source quality: ${formatBytes(fileBytes)}`); });
  }

  async function renderQueueStrip() {
    if(!reviewSession)return;
    const session=reviewSession,strip=modalRoot.querySelector('#naiQueueStrip270');if(!strip)return;
    const wantedScroll=session.scrollTop||0;strip.onscroll=null;strip.style.setProperty('--rapid-size',(session.tileSize||110)+'px');
    queueObserver?.disconnect();strip.replaceChildren();
    const selected=session.selected||(session.selected=new Set(session.ids));
    const count=()=>{const el=modalRoot.querySelector('#naiRapidSelectedCount');if(el)el.textContent=`${selected.size} selected`;const remaining=modalRoot.querySelector('#naiRapidRemaining');if(remaining)remaining.textContent=`${session.ids.length} remaining`;for(const id of ['naiRapidNewSet','naiRapidBulkSet','naiRapidBulkReview']){const button=modalRoot.querySelector('#'+id);if(button)button.disabled=!selected.size;}};
    queueObserver=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){const img=entry.target;if(img.isConnected)root.naiLoadThumbnail(img.dataset.mid,img);queueObserver.unobserve(img);}},{root:strip,rootMargin:'250px'});
    for(let i=0;i<session.ids.length;i++){
      const id=session.ids[i],m=mediaById(id),tile=document.createElement('div');tile.className='naiQueueThumb270'+(i===session.index?' current':'');tile.dataset.id=id;tile.title=m?.original_name||'';
      const box=document.createElement('input');box.type='checkbox';box.checked=selected.has(id);box.setAttribute('aria-label','Select '+(m?.original_name||'image'));tile.append(box);
      box.onclick=event=>{event.stopPropagation();if(event.shiftKey&&Number.isInteger(session.selectionAnchor)){const from=Math.min(i,session.selectionAnchor),to=Math.max(i,session.selectionAnchor);for(let n=from;n<=to;n++)box.checked?selected.add(session.ids[n]):selected.delete(session.ids[n]);strip.querySelectorAll('input').forEach(b=>b.checked=selected.has(b.parentElement.dataset.id));}else box.checked?selected.add(id):selected.delete(id);session.selectionAnchor=i;count();root.naiPersistRapidChoices();};
      const img=document.createElement('img');img.alt=m?.original_name||'';img.loading='lazy';img.decoding='async';img.dataset.mid=id;img.style.opacity='0';img.onload=()=>{img.style.opacity='1';};tile.append(img);
      const label=document.createElement('span');label.className='idx';label.textContent=m?.media_type==='video'?`${i+1} · Video`:String(i+1);tile.append(label);
      tile.onclick=()=>reviewJump(i);strip.append(tile);if(m?.rapid_edited||session.saved.has(id))markRapidEdited(m);
      const draft=drafts.get(id);if(m?.media_type==='video'){img.remove();const icon=document.createElement('span');icon.textContent='▶';icon.style.cssText='position:absolute;inset:30%;font-size:30px;text-align:center';tile.append(icon);}else if(draft&&!draft.durable)img.src=draft.url;else queueObserver.observe(img);
    }
    strip.scrollTop=wantedScroll;
    requestAnimationFrame(()=>{if(!strip.isConnected||reviewSession!==session)return;strip.scrollTop=wantedScroll;session.scrollTop=strip.scrollTop;strip.onscroll=()=>{if(strip.isConnected)session.scrollTop=strip.scrollTop;};});count();
    for(const [id,on] of [['naiRapidSelectAll',true],['naiRapidUnselectAll',false]])modalRoot.querySelector('#'+id).onclick=()=>{session.selected=new Set(on?session.ids:[]);renderQueueStrip();root.naiPersistRapidChoices();};
    modalRoot.querySelector('#naiRapidBulkReview').onclick=bulkReview;
    modalRoot.querySelector('#naiRapidBulkSet').onclick=()=>openQueueSets(false).catch(e=>alert(e.message));
    modalRoot.querySelector('#naiRapidNewSet').onclick=()=>openQueueSets(false,true).catch(e=>alert(e.message));
    modalRoot.querySelector('#naiRapidDiscard').onclick=discardPendingQueue;

    const size=modalRoot.querySelector('#naiRapidSize');size.value=session.tileSize||110;strip.style.setProperty('--rapid-size',size.value+'px');size.oninput=()=>{session.tileSize=Number(size.value);try{localStorage.setItem('nai-rapid-thumb-size',size.value);}catch(_){}strip.style.setProperty('--rapid-size',size.value+'px');};
    const divider=modalRoot.querySelector('#naiRapidDivider');divider.onpointerdown=e=>{divider.setPointerCapture(e.pointerId);};divider.onpointermove=e=>{if(!divider.hasPointerCapture(e.pointerId))return;const body=divider.parentElement,rect=body.getBoundingClientRect();session.split=Math.max(25,Math.min(65,(e.clientX-rect.left)/rect.width*100));body.style.setProperty('--rapid-left',session.split+'%');};
  }

  function rapidActionIcon(kind){
    const paths={create:'M12 5v14M5 12h14',match:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',review:'M3 4h18v16H3zM3 13h5l2 3h4l2-3h5',set:'M3 6h6l2 2h10v12H3z'};
    return `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[kind]}"></path></svg>`;
  }
  async function renderReviewQueue() {
    if (!reviewSession) return;
    const previousStrip=modalRoot.querySelector('#naiQueueStrip270');if(previousStrip){reviewSession.scrollTop=previousStrip.scrollTop;previousStrip.onscroll=null;}
    // Selecting/saving an item reveals its fixed page. Paging previews alone never selects or saves.
    reviewSession.previewPage = null;
    revokeSessionUrls();
    // The queue already owns the exact imported/review media records. Refreshing the whole
    // library here added a full localhost round-trip before every image and every Back/Next.
    const m = currentReviewMedia();
    if (!m) {
      reviewSession.ids.splice(reviewSession.index, 1);
      if (!reviewSession.ids.length) return finishReviewQueue();
      if (reviewSession.index >= reviewSession.ids.length) reviewSession.index = reviewSession.ids.length - 1;
      return renderReviewQueue();
    }
    const c = (library.characters || []).find(x => x.id === m.character_id);
    const choices = reviewSession.choices?.get(m.id);
    if (choices) Object.assign(m, choices);
    const selected = [...(m.categories || [])];
    const title = reviewSession.mode === 'review' || reviewSession.mode === 'video-review' ? `Review — ${escapeHtml(c?.name || '')}` : `Rapid review — ${escapeHtml(c?.name || '')}`;

    modalRoot.innerHTML = `
      <div class="modalWrap" data-nai-review-v270>
        <div class="modal large">
          <div class="modalHead">
            <div class="modalTitle">${title}</div>
            <div class="muted">${reviewSession.index + 1} / ${reviewSession.ids.length}</div>
            <button class="icon ghost" id="naiReviewClose270">×</button>
          </div>
          <div class="reviewBody">
            <div class="naiReviewVisual270">
              <div class="reviewStage" id="reviewStage" data-nai-review-media-id="${m.id}"><div class="muted">Loading…</div></div>
            </div>
            <div id="naiRapidDivider" title="Drag to resize preview and grid"></div>
            <div class="naiRapidGridPanel">
              <div class="naiRapidCommandArea">
                <div class="naiRapidTools naiRapidSelection"><span class="naiRapidSectionTitle">Quick actions</span><strong id="naiRapidSelectedCount"></strong><span class="grow"></span><button id="naiRapidSelectAll">Select all</button><button id="naiRapidUnselectAll">Unselect all</button></div>
                <div class="naiRapidTools naiRapidPrimary"><button id="naiRapidNewSet" title="Create a set and assign selected images">${rapidActionIcon('create')}Create set + assign</button>${m.media_type==='image'?`<button id="naiReviewFindMatches" title="Find matching sets for the current image">${rapidActionIcon('match')}Find matching sets</button>`:''}<button id="naiRapidBulkReview" title="Send selected images to Review">${rapidActionIcon('review')}Add selected to Review</button></div>
                <div class="naiRapidScope">Set / Review actions use your selection · Matching uses the current image</div>
              </div>
              <div class="naiRapidTools naiRapidQueueHead"><span class="naiRapidSectionTitle">Import queue</span><span id="naiRapidRemaining"></span><span class="grow"></span><label>Size <input id="naiRapidSize" type="range" min="75" max="220" step="5" aria-label="Queue thumbnail size"></label></div>
              <div class="naiQueueStrip270" id="naiQueueStrip270"></div>
              <div class="naiRapidTools naiRapidQueueFoot"><span id="naiRapidStatus" role="status" class="muted">${pendingMode()?'Queue saved locally · Close and resume anytime':'Shift-click checkboxes to select a range'}</span><span class="grow"></span>${pendingMode()?'<button class="danger" id="naiRapidDiscard">Discard remaining queue</button>':'<button id="naiRapidDiscard" hidden></button>'}</div>
            </div>
            <div class="reviewSide">
              <div class="naiRapidSectionTitle">Current ${m.media_type==='video'?'video':'image'}</div>
              <div class="naiRapidFlags">
                <label class="reviewCat naiReviewSpecial270"><input type="checkbox" id="naiRapidMain" ${m.rapid_main?'checked':''}><span>All</span></label>
                <label class="reviewCat naiReviewSpecial270"><input type="checkbox" id="naiReviewHold270" ${m.in_review?'checked':''}><span>Review</span><span class="key">R</span></label>
                <label class="reviewCat naiReviewSpecial270"><input type="checkbox" id="${m.media_type==='video'?'naiReviewVideoFavorite270':'naiReviewFavorite270'}" ${m.favorite?'checked':''}><span>★ Favorite</span></label>
                <label class="reviewCat naiReviewSpecial270"><input type="checkbox" id="${m.media_type==='video'?'naiReviewVideoFeatured270':'naiReviewFeatured270'}" ${m.featured?'checked':''}><span>✦ Featured</span></label>
                ${m.media_type==='image'?`<label class="reviewCat naiReviewSpecial270"><input type="checkbox" id="naiReviewReplacement270" ${m.needs_replacement?'checked':''}><span>⚑ Needs replacement</span></label>`:''}
              </div>
              <div class="naiRapidCategoryLabel">Categories</div><div id="reviewCats" aria-label="Categories"></div>
              <div class="naiReviewActions270"><button id="naiRapidBulkSet" title="Assign selected images to an existing set">${rapidActionIcon('set')}Add to existing set</button><button id="naiReviewCropBtn" hidden></button>
              </div>
            </div>
          </div>
          <div class="modalFoot">
            <button id="naiReviewDelete270" class="danger">${drafts.has(m.id) && !drafts.get(m.id).persistedId ? 'Discard media' : 'Delete media'}</button>
            <div class="grow"></div>
            ${true ? '<button id="naiPurgatoryNext270" class="danger" title="Keep this media locally, but remove it from Review and normal library views">Send to Purgatory</button>' : ''}
            ${m.in_review && !pendingMode() ? '<button class="ghost" id="naiReviewClearHolding">Remove from Review</button>' : ''}
            ${m.in_review ? '<button id="naiPromoteNext270">Promote + Next</button>' : ''}
            <button id="naiReviewPrev270">← Previous</button>
            <button class="primary" id="naiReviewNext270">Save + Next →</button>
          </div>
        </div>
      </div>`;

    const body=modalRoot.querySelector('.reviewBody');body.style.setProperty('--rapid-left',(reviewSession.split||43)+'%');
    const panel=body.querySelector('.naiRapidGridPanel');panel.querySelector('.naiRapidCommandArea').append(body.querySelector('.reviewSide'));
    const info=document.createElement('div');info.className='naiRapidImageInfo';info.innerHTML=`<span class="naiRapidImageName" title="${escapeHtml(m.original_name||'')}">${escapeHtml(m.original_name||'')}</span><span id="naiReviewQuality284">Source quality: loading…</span>`;body.querySelector('.naiReviewVisual270').append(info);
    const stage = modalRoot.querySelector('#reviewStage');
    stage.onclick=event=>{if(m.media_type!=='image'||event.target.closest('button'))return;if(rapidFullscreen)closeRapidFullscreen();else if(event.target.tagName==='IMG')openRapidFullscreen(stage);};
    const reviewCats = modalRoot.querySelector('#reviewCats');
    if (reviewCats) {
      const categoryType = m.media_type === 'video' ? 'video' : 'image';
      (c?.categories || []).filter(cat => (cat.media_type || 'image') === categoryType).forEach((cat, idx) => {
        const label = document.createElement('label');
        label.className = 'reviewCat';
        label.style.setProperty('--category-accent',['#a897d9','#6aaeca','#bb8eaf','#8ba3b5','#c99391','#c5a579'][idx%6]);
        if(cat.ghost)label.classList.add('naiRapidGhost');
        label.innerHTML = `<input type="checkbox" data-catid="${cat.id}" ${selected.includes(cat.id) ? 'checked' : ''}><span>${escapeHtml(cat.name)}${cat.ghost?' · Ghost':''}</span>${idx < 9 ? `<span class="key">${idx + 1}</span>` : ''}`;
        reviewCats.appendChild(label);
      });
    }


    try {
      if (m.media_type === 'video') {
        const video = document.createElement('video');
        video.src = drafts.get(m.id)?.url || `${API}/api/media/${encodeURIComponent(m.id)}/original`;
        video.controls = true; video.loop = true; video.playsInline = true; video.volume = .08;
        stage.innerHTML = ''; stage.appendChild(video);
        showReviewQuality(m, video);
      } else {
        // Direct image source: Chrome can stream/decode immediately and use its normal cache.
        // The previous Blob path waited for the complete original to cross GM_xmlhttpRequest
        // before creating an <img>, which explains the extra 30+ second blank "Loading…".
        const img = document.createElement('img');
        img.alt = m.original_name || '';
        img.decoding = 'async';
        const imageStarted = performance.now();
        img.addEventListener('load', () => console.info(`[NovelAI Media timing] Rapid Review image loaded: ${Math.round(performance.now() - imageStarted)} ms`), {once:true});
        img.addEventListener('error', () => console.warn(`[NovelAI Media timing] Rapid Review image failed after ${Math.round(performance.now() - imageStarted)} ms`), {once:true});
        if(drafts.get(m.id)?.durable && document.documentElement.dataset.naiStandalone!=='1'){
          const blob=await gmRequest({path:`/api/media/${m.id}/original`,responseType:'blob'}),url=URL.createObjectURL(blob);reviewSession.urls.push(url);img.src=url;
        }else img.src = drafts.get(m.id)?.url || `${API}/api/media/${encodeURIComponent(m.id)}/original`;
        stage.innerHTML = '';
        stage.appendChild(img);
        showReviewQuality(m, img);
      }
    } catch (err) {
      stage.innerHTML = `<div class="muted">${escapeHtml(err?.message || String(err))}</div>`;
    }

    renderQueueStrip();
    if (m.media_type === 'image' && (m.crop_top || m.crop_bottom)) root.naiRefreshReviewCrop?.(stage, m.id);
    modalRoot.querySelector('#naiReviewClose270')?.addEventListener('click', () => reviewSession?.busy ? (pendingMode()?alert('Please wait for the current action to finish. Your queue is retained.'):cancelBusyReview()) : finishReviewQueue());
    modalRoot.querySelector('.modalWrap')?.addEventListener('click', event => { if (event.target === event.currentTarget) reviewSession?.busy ? (pendingMode()?alert('Please wait for the current action to finish. Your queue is retained.'):cancelBusyReview()) : finishReviewQueue(); });
    modalRoot.querySelector('#naiReviewPrev270')?.addEventListener('click', () => reviewJump(reviewSession.index - 1));
    modalRoot.querySelector('#naiReviewNext270')?.addEventListener('click', () => reviewMove(1));
    modalRoot.querySelector('#naiPromoteNext270')?.addEventListener('click', () => {
      const box = modalRoot.querySelector('#naiReviewHold270');
      if (box) box.checked = false;modalRoot.querySelector('#naiRapidMain').checked=true;
      reviewMove(1);
    });
    modalRoot.querySelector('#naiReviewClearHolding')?.addEventListener('click',async()=>{
      const session=reviewSession;if(!session||session.busy)return;session.busy=true;
      try{const updated=await gmRequest({method:'POST',path:'/api/media/'+encodeURIComponent(m.id)+'/clear-holding',headers:{'Content-Type':'application/json'},data:'{}'});Object.assign(m,updated);session.ids=session.ids.filter(id=>id!==m.id);session.choices.delete(m.id);session.selected?.delete(m.id);session.saved.delete(m.id);session.index=Math.min(session.index,Math.max(0,session.ids.length-1));await refreshLibrary();session.busy=false;if(!session.ids.length)return finishReviewQueue();await renderReviewQueue();}
      catch(e){session.busy=false;alert(e.message);}
    });
    modalRoot.querySelector('#naiPurgatoryNext270')?.addEventListener('click', async () => {
      if (!reviewSession || reviewSession.busy) return;
      reviewSession.busy=true;
      modalRoot.querySelectorAll('button,input').forEach(el=> { if (el.id !== 'naiReviewClose270') el.disabled=true; });
      try {
        if(pendingMode()){await resolvePending('purgatory',[m.id]);reviewSession.busy=false;if(!reviewSession.ids.length)return finishReviewQueue();await renderReviewQueue();return;}
        captureReviewChoices();
        const id=await persistReviewMedia(m);
        const updated=await gmRequest({method:'POST',path:`/api/media/${encodeURIComponent(id)}/purgatory`,headers:{'Content-Type':'application/json'},data:JSON.stringify({in_purgatory:true})});
        Object.assign(m,updated);
        const draft=drafts.get(m.id);
        if (draft) { URL.revokeObjectURL(draft.url); drafts.delete(m.id); }
        reviewSession.ids.splice(reviewSession.index,1);
        reviewSession.saved.delete(m.id);
        reviewSession.busy=false;
        if (!reviewSession.ids.length) return finishReviewQueue();
        if (reviewSession.index >= reviewSession.ids.length) reviewSession.index=reviewSession.ids.length-1;
        await renderReviewQueue();
      } catch (err) {
        reviewSession.busy=false;
        alert(err?.message || String(err));
        modalRoot.querySelectorAll('button,input').forEach(el=>el.disabled=false);
      }
    });
    modalRoot.querySelector('#naiReviewFindMatches')?.addEventListener('click',()=>openQueueSets(true).catch(err=>alert(err.message)));
    modalRoot.querySelector('#naiReviewDelete270')?.addEventListener('click', async () => {
      if (reviewSession.busy) return;
      if(pendingMode()){reviewSession.busy=true;try{await resolvePending('discard',[m.id]);reviewSession.busy=false;if(!reviewSession.ids.length)return finishReviewQueue();await renderReviewQueue();}catch(e){reviewSession.busy=false;alert(e.message);}return;}
      const draft = drafts.get(m.id);
      const persistedId = draft ? draft.persistedId : m.id;
      if (persistedId && !confirm('Delete this media item from the managed library?')) return;
      reviewSession.busy = true;
      try {
        if (persistedId) await gmRequest({method:'DELETE', path:`/api/media/${encodeURIComponent(persistedId)}`});
        if (draft) { URL.revokeObjectURL(draft.url); drafts.delete(m.id); }
        reviewSession.busy = false;
        reviewSession.ids.splice(reviewSession.index, 1);
        reviewSession.saved.delete(m.id);
        if (!reviewSession.ids.length) return finishReviewQueue();
        if (reviewSession.index >= reviewSession.ids.length) reviewSession.index = reviewSession.ids.length - 1;
        await renderReviewQueue();
      } catch (err) { reviewSession.busy = false; alert(err?.message || String(err)); }
    });
  }

  async function openQueueSets(findMatches=false,focusNew=false) {
    if (!reviewSession || reviewSession.busy || queueSetOverlay) return;
    const session = reviewSession;
    captureReviewChoices();
    try { await refreshLibrary(); } catch (_) {}
    if (reviewSession !== session || session.busy || queueSetOverlay) return;
    const queueMedia = reviewSession.ids.map(mediaById).filter(Boolean);
    if(queueMedia.some(m=>m.media_type==='video')){const health=await gmRequest({path:'/api/health'});if(!health.video_set_only)return alert('The companion is updating. Restart it if needed to enable set-only videos.');}
    if (!queueMedia.length) return alert('There are no files in this queue to add to a set.');
    const sets = (library.sets || []).filter(s => s.character_id === queueMedia[0].character_id && (s.kind || 'set') === 'set');
    const wrap = document.createElement('div');
    wrap.className = 'naiSetQueueWrap270';
    wrap.innerHTML = `
      <div class="naiSetQueueModal270">
        <div class="naiSetQueueHead270"><div style="font:700 14px system-ui;flex:1">Assign upload queue files to a set</div><button id="naiSetQueueClose270">×</button></div>
        <div class="naiSetQueueBody270">
          <div class="naiSetQueueSide270">
            <div class="muted" style="margin-bottom:8px">Assign checked files to a set. This saves them and removes them from the review queue. Files without categories stay set-only. Each file can belong to one set.</div>
            <div style="font:700 11px system-ui;margin:10px 0 5px">Assign to existing set</div>
            <input type="search" id="naiSetQueueSearch270" placeholder="Search sets…" aria-label="Search sets" style="width:100%;box-sizing:border-box;margin-bottom:6px"><select id="naiSetQueueExisting270"><option value="">Choose a set…</option>${sets.map(s => `<option value="${s.id}">${escapeHtml(s.name || 'Set')}</option>`).join('')}</select>
            <label for="naiSetQueueNew270" style="display:block;margin-top:14px">Create a new set</label>
            <input id="naiSetQueueNew270" placeholder="Set name" style="width:100%;box-sizing:border-box;margin-top:5px">
            <label style="display:block;margin-top:8px">Color(s)<input id="naiQueueSetColors" placeholder="Blue, white" style="width:100%;box-sizing:border-box"></label><button id="naiSetQueueCreate270" style="margin-top:6px;width:100%">Create Set + assign selected</button>
            <div id="naiSetQueueStatus215" role="status" class="muted" style="margin-top:6px;font-size:10px">Enter a name and create the Set with your selected files in one step.</div>
            <div class="row" style="margin-top:10px"><button id="naiSetQueueAll270">Select all</button><button id="naiSetQueueNone270">Unselect all</button></div>
          </div>
          <div class="naiSetQueueGallery270" id="naiSetQueueGallery270"></div>
        </div>
        <div class="naiSetQueueFoot270"><button id="naiSetQueueCancel270">Cancel</button><button class="primary" id="naiSetQueueSave270">Assign selected files</button></div>
      </div>`;
    root.appendChild(wrap);
    queueSetOverlay = wrap;
    const setSearch=wrap.querySelector('#naiSetQueueSearch270'),setSelect=wrap.querySelector('#naiSetQueueExisting270');
    const destination=root.naiSetDestination();
    setSearch.parentElement.prepend(destination);
    const reviewId=crypto.randomUUID().replaceAll('-','');
    const createButton=wrap.querySelector('#naiSetQueueCreate270');
    const updateLabels=()=>{
      createButton.textContent=destination.value==='under_review'?'Confirm selected files under review':'Create Set + assign selected';
    };
    destination.addEventListener('change',updateLabels);
    const picker=root.naiMountSetPicker({search:setSearch,select:setSelect,destination,getSets:()=>sets,getLibrary:()=>library,canDiscardMatch:q=>reviewSession===session&&session.ids.includes(q.id)&&drafts.has(q.id)&&!drafts.get(q.id).persistedId,onDiscardMatch:async q=>{
      const draft=drafts.get(q.id);
      if(reviewSession!==session||session.busy||!session.ids.includes(q.id)||!draft||draft.persistedId)throw Error('This image is no longer an unsaved queue item. Close matching and refresh Rapid Review.');
      const nextIndex=session.ids.indexOf(q.id);
      session.busy=true;
      try{
        if(pendingMode())await resolvePending('discard',[q.id]);
        else{
          URL.revokeObjectURL(draft.url);drafts.delete(q.id);session.choices.delete(q.id);session.selected?.delete(q.id);session.saved.delete(q.id);
          const index=session.ids.indexOf(q.id);session.ids.splice(index,1);if(index<session.index)session.index--;session.index=Math.max(0,Math.min(session.index,session.ids.length-1));
        }
        session.index=Math.max(0,Math.min(nextIndex,session.ids.length-1));session.busy=false;close();
        if(!session.ids.length)await finishReviewQueue();else await renderReviewQueue();
      }finally{session.busy=false;}
    },getMatchQueries:()=>{const checked=[...wrap.querySelectorAll('.naiSetQueueCard270 input:checked')].map(el=>el.closest('[data-id]').dataset.id);const current=session.ids[session.index];const ids=[current,...checked.filter(id=>id!==current)];return ids.map(id=>{const m=mediaById(id);return m?{...m,url:drafts.get(id)?.url}:null;});}});
    const gallery = wrap.querySelector('#naiSetQueueGallery270');
    const urls = [];
    for (const m of queueMedia) {
      const card = document.createElement('label');
      const checked=reviewSession.selected?.has(m.id) ?? true;
      card.className = 'naiSetQueueCard270'+(checked?' selected':'');
      card.dataset.id = m.id;
      card.innerHTML = `<input type="checkbox" ${checked?'checked':''}><img alt="" loading="lazy"><div class="name">${escapeHtml(m.original_name || '')}</div>`;
      gallery.appendChild(card);
      root.naiPaintGroupBadge?.(card,m,library);
      if(m.media_type==='video')card.title=`Video: ${m.original_name || ''}`;
      card.querySelector('input').addEventListener('change', event => card.classList.toggle('selected', event.target.checked));
      const draft = drafts.get(m.id);
      if (draft && m.media_type==='video'){
        card.querySelector('img').remove();const label=document.createElement('span');label.textContent='▶ VIDEO';label.style.cssText='position:absolute;inset:25% 0;text-align:center;pointer-events:none';card.appendChild(label);
      }else if (draft) {if(draft.durable)root.naiLoadThumbnail(m.id,card.querySelector('img'));else card.querySelector('img').src=draft.url;}
      else loadThumbInto(m.id, card.querySelector('img')).then(url => { if (url) { if (wrap.isConnected) urls.push(url); else URL.revokeObjectURL(url); } });
    }
    if(focusNew)queueMicrotask(()=>wrap.querySelector('#naiSetQueueNew270').focus());
    if(findMatches){const current=wrap.querySelector('.naiSetQueueCard270[data-id="'+session.ids[session.index]+'"]');if(current){current.querySelector('input').checked=true;current.classList.add('selected');}wrap.querySelector('.naiFindMatchingSets')?.click();}
    const setBusy = busy => {
      reviewSession.busy = busy;
      wrap.querySelectorAll('button,input,select').forEach(el => el.disabled = busy);
    };
    const close = () => {
      if (!queueSetOverlay || reviewSession?.busy) return;
      queueSetOverlay.remove(); queueSetOverlay = null;
      for (const url of urls) try { URL.revokeObjectURL(url); } catch (_) {}
    };
    wrap.querySelector('#naiSetQueueClose270').onclick = close;
    wrap.querySelector('#naiSetQueueCancel270').onclick = close;
    wrap.addEventListener('click', event => { if (event.target === wrap) close(); });
    wrap.querySelector('#naiSetQueueAll270').onclick = () => wrap.querySelectorAll('.naiSetQueueCard270 input').forEach(box => { box.checked = true; box.closest('.naiSetQueueCard270').classList.add('selected'); });
    wrap.querySelector('#naiSetQueueNone270').onclick = () => wrap.querySelectorAll('.naiSetQueueCard270 input').forEach(box => { box.checked = false; box.closest('.naiSetQueueCard270').classList.remove('selected'); });
    wrap.querySelector('#naiSetQueueSave270').onclick = async () => {
      if (!reviewSession || reviewSession.busy) return;
      const selected = [...wrap.querySelectorAll('.naiSetQueueCard270 input:checked')].map(box => box.closest('.naiSetQueueCard270')?.dataset.id).filter(Boolean);
      if (!selected.length) return alert('Check at least one file.');
      const existingId = wrap.querySelector('#naiSetQueueExisting270').value;
      if (!existingId) return alert('Choose an existing set. To make a new set, use Create new set.');
      const save = wrap.querySelector('#naiSetQueueSave270'); save.disabled = true; save.textContent = 'Saving selected…';
      setBusy(true);
      try {
        await assignReviewMediaToSet(selected, existingId, queueMedia[0].character_id,destination.value==='under_review');
        setBusy(false);
        close();
        if (!reviewSession.ids.length) return finishReviewQueue();
        await renderReviewQueue();
      } catch (err) {
        setBusy(false);
        alert(err?.message || String(err));
        if (save.isConnected) { save.disabled = false; save.textContent = 'Assign selected files'; }
      }
    };
    wrap.querySelector('#naiSetQueueCreate270').onclick = async () => {
      if(!reviewSession||reviewSession.busy)return;
      const input=wrap.querySelector('#naiSetQueueNew270'),name=input.value.trim();if(!name){input.focus();return;}
      const selected=[...wrap.querySelectorAll('.naiSetQueueCard270 input:checked')].map(box=>box.closest('[data-id]').dataset.id);if(!selected.length)return alert('Select at least one file.');
      const status=wrap.querySelector('#naiSetQueueStatus215');setBusy(true);status.textContent='Creating Set and assigning selected files…';
      try{
        const held=destination.value==='under_review';
        const details={name,colors:wrap.querySelector('#naiQueueSetColors').value.split(',').map(s=>s.trim()).filter(Boolean)};
        if(held)details.review_id=reviewId;
        if(pendingMode())await resolvePending(held?'new_review_set':'new_set',selected,details);
        else if(held)await assignReviewMediaToSet(selected,null,queueMedia[0].character_id,true,details);
        else{const created=await rapidPost('/api/sets',{...details,character_id:queueMedia[0].character_id,media_ids:[]});await assignReviewMediaToSet(selected,created.id,queueMedia[0].character_id);}
        setBusy(false);close();if(!reviewSession.ids.length)return finishReviewQueue();await renderReviewQueue();
      }catch(e){setBusy(false);status.textContent=e.message;}
    };
    wrap.querySelector('#naiSetQueueNew270').onkeydown=event=>{if(event.key==='Enter'){event.preventDefault();wrap.querySelector('#naiSetQueueCreate270').click();}};

  }

  document.addEventListener('keydown', event => {
    if (!reviewSession || reviewSession.busy || !modalRoot.querySelector('[data-nai-review-v270]')) return;
    if (root.querySelector('.naiCropWrap') || queueSetOverlay) return;
    if (event.target?.matches?.('input,textarea,select')) return;
    if (event.key >= '1' && event.key <= '9') {
      const boxes = [...modalRoot.querySelectorAll('#reviewCats input[data-catid]')];
      const box = boxes[Number(event.key) - 1];
      if (box) { event.preventDefault(); box.checked = !box.checked;box.dispatchEvent(new Event('change',{bubbles:true})); }
    } else if (event.key.toLowerCase() === 'r') {
      const box = modalRoot.querySelector('#naiReviewHold270');
      if (box) { event.preventDefault(); box.checked = !box.checked;box.dispatchEvent(new Event('change',{bubbles:true})); }
    } else if (event.key === 'Enter') {
      event.preventDefault(); reviewMove(1);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault(); reviewJump(reviewSession.index + 1);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault(); reviewJump(reviewSession.index - 1);
    }
  }, true);

  // Add "Move to Review" to the existing single-media editor.
  function decorateEditModal() {
    const deleteBtn = modalRoot.querySelector('#deleteCurrentImage');
    if (!deleteBtn || modalRoot.querySelector('#naiMoveReview270')) return;
    const m = mediaById(activeMediaId());
    if (!m) return;
    const button = document.createElement('button');
    button.type = 'button'; button.id = 'naiMoveReview270';
    button.textContent = m.in_review ? 'Already in Review' : 'Move to Review';
    button.disabled = !!m.in_review;
    deleteBtn.parentElement?.insertBefore(button, deleteBtn);
    button.addEventListener('click', async () => {
      try {
        button.disabled = true; button.textContent = 'Moving…';
        const updated = await gmRequest({method:'POST', path:`/api/media/${encodeURIComponent(m.id)}/review`, headers:{'Content-Type':'application/json'}, data:JSON.stringify({in_review:true})});
        Object.assign(m, updated);
        modalRoot.innerHTML = '';
        scheduleMainFilter(); syncCategoryCounts();
      } catch (err) { button.disabled = false; button.textContent = 'Move to Review'; alert(err?.message || String(err)); }
    });
  }

  function syncImportIdentityAndDecorations() {
    const zone = modalRoot.querySelector('#fileDropZone');
    if (zone && zone !== importModalIdentity) {
      importModalIdentity = zone;
      mirroredFiles = [];
    } else if (!zone) importModalIdentity = null;
    decorateEditModal();
  }

  // Narrow observers only: category row, media grid, review/import modal, and viewer stages.
  new MutationObserver(() => { schedulePseudoSync(); }).observe(catWrap, {childList:true, subtree:true});
  // Grid filtering is applied to data before windowing; scrolling must not rescan the library.
  new MutationObserver(syncImportIdentityAndDecorations).observe(modalRoot, {childList:true, subtree:true});
  new MutationObserver(() => setTimeout(syncFavoriteButton, 0)).observe(stages, {childList:true, subtree:true});

  root.addEventListener('click', event => {
    // A direct click on the active video should only start/pause playback.  Do
    // not queue the library-wide filter pass below: it needlessly delays video
    // playback while native controls never need it.
    if (event.target?.closest?.('video')) return;
    if (event.target?.closest?.('#clearFiles')) mirroredFiles = [];
    // Navigation changes the selection, not the library. No whole-grid refresh.
    if(event.target?.closest?.('.tile[data-id],#prevBtn,#nextBtn,#randomBtn'))queueMicrotask(syncFavoriteButton);
  });
  charSelect.addEventListener('change', () => {
    favVideoMode=false;root.getElementById('naiFavVideoFilter270')?.classList.remove('active');
    if(root.naiGetLibrary())root.naiReviewApplyLibrary270(root.naiGetLibrary());
  });

  modalRoot.addEventListener('change',event=>{if(reviewSession&&event.target.closest('.reviewSide')){if(event.target.matches('#reviewCats input[data-catid]:checked')){const hold=modalRoot.querySelector('#naiReviewHold270');if(hold)hold.checked=false;}markRapidEdited();captureReviewChoices();root.naiPersistRapidChoices();}});
  charSelect.addEventListener('change',updateResumeButton);
  refreshBtn?.addEventListener('click',()=>setTimeout(updateResumeButton,100));
  window.addEventListener('pagehide', discardReviewDrafts, {once:true});


  refreshLibrary().then(() => {
    ensurePseudoCategories();
    updateResumeButton();
    applyMainFilter();
    syncImportIdentityAndDecorations();
    syncFavoriteButton();
  }).catch(() => {});
})();
