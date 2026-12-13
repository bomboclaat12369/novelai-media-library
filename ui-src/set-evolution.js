// Standalone Set curation. Only an explicit save sends a change to the companion.
(() => {
  'use strict';
  const root = document.getElementById('nai-media-host')?.shadowRoot;
  if (!root) return;
  const make = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  function button(label, action) {
    const node = make('button', label);
    node.type = 'button';
    node.onclick = action;
    return node;
  }
  const style = make('style');
  style.textContent = `
    .naiTrioPreview .naiCollectionInner{box-sizing:border-box;width:100%;height:100%;display:flex;flex-direction:column;overflow:auto}
    .naiTrioStage canvas{width:100%;height:100%;object-fit:contain;min-height:0}
    .naiTrioEditor .naiDuoSides{grid-template-columns:repeat(3,minmax(0,1fr))}
    .naiTrioFields{display:flex;gap:10px}.naiTrioFields label{display:grid;flex:1;min-width:0}.naiTrioFields input{min-width:0;width:100%}
    .naiTrioCrop summary{cursor:pointer}.naiTrioCrop>div{display:grid;grid-template-columns:minmax(70px,1fr) 2fr;align-items:center;gap:4px 12px}
    .naiTrioCrop canvas{width:100%;height:clamp(90px,16vh,160px);object-fit:contain;grid-row:span 3}.naiTrioCrop label{display:flex;align-items:center;gap:8px}.naiTrioCrop input{min-width:0;flex:1}
    .naiTrioStage{flex:1;min-height:0}.naiTrioStage button{padding:0;width:100%;height:100%;background:none;border:0}
    .naiEvolution .naiCollectionInner{width:min(960px,100%);box-sizing:border-box}
    .naiEvolution h3{margin:16px 0 8px}
    .naiEvolutionForms,.naiEvolutionPreview{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:12px}
    .naiEvolutionForms article,.naiEvolutionPreview article{min-width:0;display:flex;flex-direction:column;gap:6px}
    .naiEvolutionForms article[draggable=true]{cursor:grab}
    .naiEvolutionForms article[data-drop-target]{outline:2px solid #a89de6;outline-offset:3px}
    .naiEvolutionForms img{width:100%;height:110px;object-fit:contain;background:#101525;border-radius:6px}
    .naiEvolutionForms small,.naiEvolutionPicker span{overflow-wrap:anywhere}
    .naiEvolutionActions{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:8px 0}
    .naiEvolutionPicker{display:grid;grid-template-columns:repeat(auto-fill,minmax(95px,1fr));gap:7px}
    .naiEvolutionPicker button{display:grid;grid-template-rows:75px auto;gap:4px;align-items:center;text-align:center;min-width:0}
    .naiEvolutionPicker img{width:100%;height:75px;object-fit:contain}
    .naiEvolutionPreview .naiTradingCard{width:100%;aspect-ratio:7/10}
    .naiEvolution .naiEvolutionState{display:block;margin:4px 0;font-weight:600}
    .naiCollectionOverlay:is(.naiDuoEditor,.naiDuoViewer){padding:clamp(8px,1.25vmin,20px);font-size:clamp(15px,1vw,19px)}
    :is(.naiDuoEditor,.naiDuoViewer) .naiCollectionInner{width:100%;height:100%;display:flex;flex-direction:column;gap:clamp(6px,1vmin,14px)}
    :is(.naiDuoEditor,.naiDuoViewer) .naiCollectionHeader{flex:none;margin:0}
    :is(.naiDuoEditor,.naiDuoViewer) .naiCollectionHeader h2{min-width:0;font-size:clamp(18px,2.5vmin,30px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    :is(.naiDuoEditor,.naiDuoViewer) .naiCollectionError:empty,.naiDuoLibrary .naiEvolutionActions:empty{display:none}
    :is(.naiDuoEditor,.naiDuoViewer) button,.naiDuoEditor input{min-height:44px}
    .naiDuoWorkspace{flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:clamp(12px,1.6vw,32px)}
    .naiDuoSelection,.naiDuoLibrary{min-width:0;min-height:0;display:flex;flex-direction:column;gap:clamp(6px,1vmin,14px)}
    .naiDuoSides{flex:1;min-height:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(6px,1vw,18px)}
    .naiDuoEditor .naiDuoSides button{display:grid;grid-template-rows:minmax(0,1fr) auto;min-width:0;min-height:0;padding:0;text-align:left;overflow:hidden;background:#101927}
    .naiDuoSides button[aria-pressed=true]{border-color:#d9ba7a;box-shadow:inset 0 0 0 1px #d9ba7a}
    .naiDuoSlotPhoto{display:grid;place-items:center;min-height:0;margin:3px;background:#0a101b}
    .naiDuoSlotPhoto:empty::before{content:'+';color:#a9b7cb;font-size:clamp(26px,4vmin,46px);font-weight:300}
    .naiDuoSlotPhoto img{display:block;width:100%;height:100%;min-height:0;object-fit:contain}
    .naiDuoSlotCaption{display:grid;padding:6px clamp(8px,1vw,16px)}
    .naiDuoSlotCaption strong{font-size:clamp(16px,1.35vw,23px)}
    .naiDuoSlotCaption small,.naiDuoLibrary .naiEvolutionPicker span,.naiDuoSideLabel{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
    .naiDuoSlotCaption small{font:inherit;font-size:.9em;color:#b6c3d4}
    .naiDuoWorkspace .naiEvolutionActions{flex:none;margin:0}
    .naiDuoLibrary h3{font-size:1.1em;margin:0}
    .naiDuoLibrary>.naiSearchField{flex:none!important}
    .naiDuoEditor .naiDuoLibrary input{width:100%}
    .naiDuoLibrary .naiEvolutionPicker{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;align-content:start;grid-auto-rows:max-content;
      grid-template-columns:repeat(auto-fill,minmax(min(100%,clamp(174px,14vw,280px)),1fr));gap:clamp(6px,1vmin,14px);padding:3px}
    .naiDuoLibrary .naiEvolutionPicker button{grid-template-rows:auto auto;padding:4px;gap:4px;align-self:start}
    .naiDuoLibrary .naiEvolutionPicker img{display:block;width:100%;height:auto;aspect-ratio:4/5;background:#0a101b}
    .naiDuoLibrary .naiEvolutionPicker span{font-size:.92em;padding:0 4px 3px}
    .naiDuoViewer .naiCollectionHeader{display:grid;grid-template-columns:auto minmax(0,1fr) auto auto;gap:8px}
    .naiDuoSideLabel{min-width:0;color:#b6c3d4}
    .naiDuoPreview{flex:1;min-height:0;display:grid;place-items:center;container-type:size;perspective:1200px}
    .naiDuoTurn{position:relative;width:min(100cqw,70cqh);aspect-ratio:7/10;transform-style:preserve-3d;transition:transform .36s ease-in-out;cursor:pointer}
    .naiDuoTurn[data-side=back]{transform:rotateY(180deg)}
    .naiDuoFace{position:absolute;inset:0;backface-visibility:hidden}
    .naiDuoFace:nth-child(2){transform:rotateY(180deg)}
    .naiDuoFace .naiTradingCard{width:100%;height:100%;aspect-ratio:7/10}
    .naiDuoFace p{position:absolute;inset:38% 0 auto;text-align:center;background:#151a29}
    @media(prefers-reduced-motion:reduce){.naiDuoTurn{transition:none}}
    @media(orientation:portrait),(max-width:800px) and (min-height:500px){
      .naiDuoWorkspace{display:flex;flex-direction:column;gap:10px}
      .naiDuoSides{flex:none;height:clamp(148px,34dvh,350px)}
      .naiDuoLibrary{flex:1}
      .naiDuoLibrary .naiEvolutionPicker{grid-template-columns:repeat(auto-fill,minmax(min(42%,190px),1fr))}
    }
    @media(max-width:600px){
      .naiDuoViewer .naiCollectionHeader{grid-template-columns:minmax(0,1fr) auto auto;gap:2px 6px}
      .naiDuoSideLabel{grid-column:1/-1;grid-row:2;font-size:.9em}
      .naiDuoEditor .naiCollectionHeader{flex-wrap:nowrap}
      .naiDuoEditor .naiEvolutionActions button{padding:6px 9px}
    }
  `;
  root.append(style);

  function setPhotos(group, library, orderedIds) {
    const members = new Set(group.media_ids || []);
    const items = orderedIds ? orderedIds.map(id => root.naiFindMedia(id, library)) : library.media;
    return new Map(items.filter(item =>
      item && members.has(item.id) && item.character_id === group.character_id && (item.media_type || 'image') === 'image'
      && !item.in_review && !item.in_purgatory && !item.flagged_for_removal
    ).map(item => [item.id, item]));
  }

  async function showOriginal(tile, item, owner, request, urls, face) {
    if (!item) { tile.append(make('p', 'Photo unavailable')); return; }
    const image = make('img');
    image.alt = item.original_name || 'Set photo';
    const id = item.id;
    const frame = owner.collection?.frames?.['image:' + id];
    if (face.side) {
      const entry = {id, images:[id], count:1, name:face.setName, tier:'Unranked', titles:[],
        duo_side:face.side, preview_ovr:face.overall};
      tile.append(root.naiCards.lightCard(entry, [entry], owner.id, image, true, id));
      root.naiCards.applyFrame(image, frame);
    } else {
      tile.append(root.naiCards.evolutionCard(image, owner.name, frame, face.current, face.total));
    }
    try {
      const blob = await request({path:'/api/media/' + encodeURIComponent(id) + '/original', responseType:'blob'});
      if (!tile.isConnected) return;
      const url = URL.createObjectURL(blob);
      urls.push(url);
      image.src = url;
    } catch (_) {
      if (tile.isConnected) tile.append(make('p', 'Original photo unavailable'));
    }
  }

  function previewForms(ids, photos, owner, request) {
    const urls = [];
    const cards = root.naiCards;
    const dialog = cards.modal('Evolution preview', () => urls.forEach(url => URL.revokeObjectURL(url)));
    dialog.wrap.classList.add('naiEvolution');
    dialog.body.className = 'naiEvolutionPreview';
    ids.forEach((id, index) => {
      const tile = make('article');
      tile.append(make('strong', index === ids.length - 1 ? 'Final form' : 'Form ' + (index + 1)));
      dialog.body.append(tile);
      showOriginal(tile, photos.get(id), owner, request, urls, {current:index+1, total:ids.length});
    });
  }

  function photoPicker(photos, choose, disabled) {
    const search = make('input');
    search.type = 'search';
    search.placeholder = 'Find a Set photo';
    search.setAttribute('aria-label', search.placeholder);
    const picker = make('div');
    picker.className = 'naiEvolutionPicker';
    const paging = make('div');
    paging.className = 'naiEvolutionActions';
    let page = 0;
    function render() {
      const query = search.value.trim().toLowerCase();
      const matches = [...photos.values()].filter(item => (item.original_name || item.id).toLowerCase().includes(query));
      const pages = Math.max(1, Math.ceil(matches.length / 24));
      page = Math.min(page, pages - 1);
      picker.replaceChildren();
      for (const item of matches.slice(page * 24, (page + 1) * 24)) {
        const name = item.original_name || item.id;
        const choice = button('', () => choose(item.id));
        choice.dataset.photoId = item.id;
        choice.setAttribute('aria-label', 'Choose ' + name);
        choice.disabled = disabled(item.id);
        const image = make('img');
        image.alt = '';
        choice.append(image, make('span', name));
        picker.append(choice);
        root.naiLoadThumbnail(item.id, image);
      }
      if (!matches.length) picker.textContent = 'No eligible photos match.';
      paging.replaceChildren();
      if (pages > 1) {
        const prev = button('Previous', () => { page--; render(); });
        const next = button('Next', () => { page++; render(); });
        prev.disabled = page === 0;
        next.disabled = page === pages - 1;
        paging.append(prev, make('span', (page + 1) + ' of ' + pages), next);
      }
    }
    search.oninput = () => { page = 0; render(); };
    return {nodes:[search, picker, paging], render, focusSearch:() => search.focus()};
  }

  root.naiEditSetEvolution = function(group, library, request, onSave) {
    const owner = library.characters.find(character => character.id === group.character_id);
    if (!owner || (group.kind || 'set') !== 'set' || root.naiViewerOnly) return;
    const expected = group.after_hours_evolution ?? null;
    const dialog = root.naiCards.modal('After Hours evolution · ' + group.name);
    dialog.wrap.classList.add('naiEvolution');
    if (Number.isInteger(expected?.version) && expected.version > 1) {
      dialog.error.textContent = 'Update the Library to edit this evolution format.';
      return;
    }
    const photos = setPhotos(group, library);
    const captain = owner.collection?.captain_schema === 2 && owner.collection.captains?.[group.id];
    // An existing candidate, including an explicitly empty one, keeps Walker's choices.
    const savedIds = Array.isArray(expected?.media_ids) ? expected.media_ids.filter(id => typeof id === 'string') : [];
    const ids = expected ? [...savedIds] : (photos.has(captain) ? [captain] : []);
    let replacing = null, edited = false, dragged = null;
    const state = make('span');
    state.className = 'naiEvolutionState';
    const forms = make('div');
    forms.className = 'naiEvolutionForms';
    const actions = make('div');
    actions.className = 'naiEvolutionActions';
    const pickerTitle = make('h3');
    const picker = photoPicker(photos, choose, id => replacing === null
      ? ids.includes(id) || ids.length >= 4 : ids[replacing] === id);
    dialog.body.append(state, forms, actions, pickerTitle, ...picker.nodes);

    async function save(status) {
      const evolution = status ? {version:1, status, media_ids:[...ids]} : null;
      let saved;
      await dialog.run(async () => {
        saved = await request({method:'POST', path:'/api/sets/' + encodeURIComponent(group.id) + '/evolution',
          headers:{'Content-Type':'application/json'}, data:JSON.stringify({expected, evolution})});
      });
      if (!saved) { render(); return; }
      dialog.close();
      try { await onSave(saved); }
      catch (error) { alert('Sequence saved. Refresh the Library to see it. ' + error.message); }
    }
    function changed() {
      edited = true;
      replacing = null;
      dialog.error.textContent = '';
      render();
    }
    function choose(id) {
      if (replacing !== null) {
        const old = ids.indexOf(id);
        if (old !== -1) ids[old] = ids[replacing];
        ids[replacing] = id;
      } else if (!ids.includes(id) && ids.length < 4) {
        // Keep the finale in its place as earlier forms are added.
        ids.splice(Math.max(0, ids.length - 1), 0, id);
      } else return;
      changed();
    }
    function move(index, to) {
      if (index < 0 || to < 0 || to >= ids.length || index === to) return;
      ids.splice(to, 0, ids.splice(index, 1)[0]);
      changed();
    }
    function render() {
      state.textContent = edited ? 'Unsaved changes' : expected?.status === 'ready' ? 'Ready for After Hours'
        : expected ? 'Candidate' : 'New candidate';
      forms.replaceChildren();
      ids.forEach((id, index) => {
        const tile = make('article');
        tile.dataset.formId = id;
        tile.draggable = true;
        tile.ondragstart = event => {
          if (event.target.closest('button')) { event.preventDefault(); return; }
          dragged = id;
          event.dataTransfer.setData('application/x-nai-evolution-form', id);
          event.dataTransfer.effectAllowed = 'move';
        };
        tile.ondragover = event => {
          if (dragged === null || dragged === id) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = 'move';
          tile.dataset.dropTarget = '';
        };
        tile.ondragleave = () => { delete tile.dataset.dropTarget; };
        tile.ondrop = event => {
          if (dragged === null) return;
          event.preventDefault();
          const from = ids.indexOf(dragged);
          dragged = null;
          move(from, index);
        };
        tile.ondragend = () => {
          dragged = null;
          forms.querySelectorAll('[data-drop-target]').forEach(node => { delete node.dataset.dropTarget; });
        };
        const final = index === ids.length - 1;
        tile.append(make('strong', 'Form ' + (index + 1) + (final ? ' · Final form' : '')));
        const item = photos.get(id);
        const image = make('img');
        image.draggable = false;
        image.alt = item?.original_name || 'Photo unavailable';
        const controls = make('div');
        controls.className = 'naiEvolutionActions';
        const earlier = button('←', () => move(index, index - 1));
        const later = button('→', () => move(index, index + 1));
        earlier.setAttribute('aria-label', 'Move form ' + (index + 1) + ' earlier');
        later.setAttribute('aria-label', 'Move form ' + (index + 1) + ' later');
        earlier.disabled = index === 0;
        later.disabled = final;
        controls.append(earlier, later, button('Change', () => { replacing = index; render(); picker.focusSearch(); }),
          button('Remove', () => { ids.splice(index, 1); changed(); }));
        tile.append(image, make('small', item?.original_name || 'Photo unavailable'), controls);
        forms.append(tile);
        if (item) root.naiLoadThumbnail(id, image);
      });
      actions.replaceChildren();
      const valid = new Set(ids).size === ids.length && ids.every(id => photos.has(id));
      const preview = button('Preview forms', () => previewForms(ids, photos, owner, request));
      preview.disabled = !ids.length;
      const candidate = button('Save candidate', () => save('candidate'));
      candidate.disabled = !valid || ids.length > 4;
      const ready = button('Mark ready', () => save('ready'));
      ready.disabled = !valid || ![3,4].includes(ids.length) || !!group.in_purgatory;
      actions.append(preview, candidate, ready);
      if (expected) actions.append(button('Unflag Set', () => save(null)));
      if (replacing !== null) {
        pickerTitle.textContent = replacing === ids.length - 1 ? 'Choose a new final photo' : 'Replace form ' + (replacing + 1);
        actions.append(button('Cancel replacement', () => { replacing = null; render(); }));
      } else {
        pickerTitle.textContent = !ids.length ? 'Choose the final photo' : ids.length < 4 ? 'Add an earlier form' : 'Set photos';
      }
      picker.render();
    }
    render();
  };

  const sides = ['Front', 'Back'];
  function faceSlots(labels, choose, accessibleName) {
    const slots = make('div');
    slots.className = 'naiDuoSides';
    const faces = labels.map((name,i) => {
      const slot = button('', () => choose(i));
      slot.setAttribute('aria-label', accessibleName(name));
      const photo = make('span');
      photo.className = 'naiDuoSlotPhoto';
      const caption = make('span');
      caption.className = 'naiDuoSlotCaption';
      const filename = make('small');
      caption.append(make('strong', name), filename);
      slot.append(photo, caption);
      slots.append(slot);
      return {slot, photo, filename};
    });
    function update(ids, photos, active) {
      faces.forEach(({slot,photo,filename},i)=>{
        const item=photos.get(ids[i]);
        slot.setAttribute('aria-pressed',String(i===active));
        if(photo.dataset.selectedId!==(item?.id || '')){
          photo.replaceChildren();
          if(item){
            const image=make('img');
            image.alt='';
            image.src=root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(item.id)+'/original',location.href));
            photo.append(image);
          }
          photo.dataset.selectedId=item?.id || '';
        }
        filename.textContent=item ? item.original_name || 'Set photo' : ids[i] ? 'Photo unavailable · choose a replacement' : 'Choose a photo';
        filename.title=filename.textContent;
      });
    }
    return {slots,faces,update};
  }
  function previewDuo(ids, photos, owner, request, setName, overall) {
    const urls = [];
    const dialog = root.naiCards.modal('Duo preview', () => urls.forEach(url => URL.revokeObjectURL(url)));
    dialog.wrap.classList.add('naiDuoViewer');
    dialog.body.className = 'naiDuoPreview';
    const label = make('strong');
    label.className = 'naiDuoSideLabel';
    label.setAttribute('aria-live', 'polite');
    const turn = make('div');
    turn.className = 'naiDuoTurn';
    turn.setAttribute('role', 'button');
    turn.tabIndex = 0;
    let side = 0;
    function turnOver() { side = 1 - side; display(); }
    const flip = button('', turnOver);
    turn.onclick = turnOver;
    turn.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        if (!event.repeat) turnOver();
      }
    };
    dialog.head.lastElementChild.before(label, flip);
    dialog.body.append(turn);
    const faces = ids.map((id, index) => {
      const face = make('div');
      face.className = 'naiDuoFace';
      turn.append(face);
      showOriginal(face, photos.get(id), owner, request, urls, {setName, overall, side:sides[index].toLowerCase()});
      return face;
    });
    function display() {
      label.textContent = sides[side] + ' · ' + (photos.get(ids[side]).original_name || 'Set photo');
      turn.dataset.side = sides[side].toLowerCase();
      faces.forEach((face, index) => face.setAttribute('aria-hidden', String(index !== side)));
      flip.textContent = 'Flip to ' + sides[1 - side].toLowerCase();
      turn.setAttribute('aria-label', flip.textContent + ' photo');
    }
    display();
    flip.focus();
  }

  function removeReservedPhotos(photos, library, groupId, kind, slot) {
    for (const group of library.sets || []) {
      const duos = [[null, group.after_hours_duo], ...Object.entries(group.after_hours_duos || {})];
      for (const [type, recipes] of [['duo', duos], ['trio', Object.entries(group.after_hours_trios || {})]]) {
        for (const [key, recipe] of recipes) {
          if (group.id === groupId && type === kind && key === slot) continue;
          if (Array.isArray(recipe?.media_ids)) for (const id of recipe.media_ids) photos.delete(id);
        }
      }
    }
  }

  // A thumbnail selection uses the same reservation and recipe rules as the editors.
  root.naiCardTargets = (ids, library, openId) => {
    if (!ids.length || ids.length > 3 || root.naiViewerOnly) return [];
    const eligible = root.naiPhotoSets(ids[0],library).filter(group =>
      !group.in_purgatory && (!openId || group.id === openId) &&
      ids.every(id => group.media_ids.includes(id)));
    if (!eligible.length) return [];
    const photos = new Map();
    for (const group of eligible) {
      for (const [id, media] of setPhotos(group,library,group.media_ids)) photos.set(id,media);
    }
    removeReservedPhotos(photos,library);
    if (ids.some(id=>!photos.has(id))) return [];
    return eligible.filter(group=>group.media_ids.filter(id=>photos.has(id)).length >= 2);
  };

  root.naiCreateThumbnailCard = async (group, ids, title, slot) => {
    const trio = ids.length === 3;
    const kind = trio ? 'trio' : 'duo';
    const recipe = {version:1,media_ids:ids};
    if (trio) {
      recipe.name = title.trim();
      recipe.crops = Object.fromEntries(ids.map(id=>[id,{x:.5,y:.5,zoom:1}]));
    }
    const suffix = trio || group.after_hours_duo ? '/' + slot : '';
    const saved = await root.naiOutfitRequest('/api/sets/'+group.id+'/'+kind+suffix, {
      expected:null, [kind]:recipe, partial:true
    });
    await root.naiApplyLibraryPatch({...saved,card_created:true});
  };

  root.naiEditSetTrio = function(group, library, request, onSave, slot) {
    const owner = library.characters.find(character => character.id === group.character_id);
    if (!owner || (group.kind || 'set') !== 'set' || root.naiViewerOnly) return;
    const expected = group.after_hours_trios?.[slot] ?? null;
    const dialog = root.naiCards.modal('Trio · ' + group.name);
    if (expected && expected.version !== 1) {
      dialog.error.textContent = 'Update the Library to edit this Trio.';
      return;
    }
    const indices = naiCardEditionAssets.trio.layout.faces.map(f => f.index);
    const ids = expected?.media_ids.slice() || [null,null,null];
    const crops = structuredClone(expected?.crops || {});
    const photos = setPhotos(group,library,root.naiCardPickerOrder(group));
    removeReservedPhotos(photos,library,group.id,'trio',slot);
    const originals = new Map();
    function loadPhoto(id) {
      if (!id || !photos.has(id)) return null;
      if (!originals.has(id)) {
        const image = new Image();
        image.src = root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(id)+'/original',location.href));
        originals.set(id,image.decode().then(()=>image).catch(error=>{ originals.delete(id); throw error; }));
      }
      return originals.get(id);
    }
    let active=0, serial=0, board=[];
    const name=make('input');
    name.maxLength=80; name.value=expected?.name ?? group.name;
    function field(label,input) {
      const wrap=make('label',label);wrap.append(input);return wrap;
    }
    const draft=()=>({version:1,name:name.value.trim(),
      media_ids:ids.slice(),crops:Object.fromEntries(ids.filter(Boolean).map(id=>[id,crops[id]]))});
    function overall() {
      const ranked=board.find(row=>row.images?.length===3 && ids.every(id=>row.images.includes(id)));
      if(ranked)return root.naiCards.ovr(ranked,board);
      const originals=board.filter(row=>ids.includes(row.id)).sort((a,b)=>b.rating-a.rating);
      return originals.length ? root.naiCards.ovr(originals[0],board) : null;
    }
    const canvas=make('canvas'), previewButton=button('Preview Trio',preview);
    const save=button('Save Trio',()=>persist(draft()));
    const faces=faceSlots(indices,i=>{active=i;refresh();},name=>name);
    const back=button('Move earlier',()=>move(-1)), forward=button('Move later',()=>move(1));
    function move(delta) {
      const to=active+delta;
      [ids[active],ids[to]]=[ids[to],ids[active]];
      active=to;refresh();
    }
    const picker=photoPicker(photos,id=>{
      ids[active]=id;
      crops[id] ??= {x:.5,y:.5,zoom:1};
      const empty=ids.indexOf(null);
      if(empty>=0)active=empty;
      refresh();
      faces.faces[active].slot.focus({preventScroll:true});
    },id=>ids.includes(id));
    const sliders=Object.entries({x:'Horizontal crop',y:'Vertical crop',zoom:'Zoom'}).map(([key,label])=>{
      const input=make('input');input.type='range';input.min=key==='zoom'?'1':'0';
      input.max=key==='zoom'?'4':'1';input.step='.01';
      input.oninput=()=>{crops[ids[active]][key]=Number(input.value);paint();};
      return {key,input,element:field(label,input)};
    });
    const crop=make('details');crop.className='naiTrioCrop';
    const cropControls=make('div');cropControls.append(canvas,...sliders.map(s=>s.element));
    crop.append(make('summary','Adjust selected face crop'),cropControls);
    crop.ontoggle=()=>{if(crop.open)paint();};
    const fields=make('div');fields.className='naiTrioFields';fields.append(field('Trio title',name));
    const actions=make('div');actions.className='naiEvolutionActions';actions.append(back,forward,previewButton,save);
    save.dataset.primary='true';
    if(expected)actions.append(button('Remove Trio',()=>{if(confirm('Remove this Trio from the Set?'))persist(null);}));
    const selection=make('div');selection.className='naiDuoSelection';selection.append(faces.slots,fields,crop,actions);
    const heading=make('h3');heading.setAttribute('aria-live','polite');
    const choices=make('div');choices.className='naiDuoLibrary';choices.append(heading,...picker.nodes);
    dialog.wrap.classList.add('naiDuoEditor','naiTrioEditor');
    dialog.body.className='naiDuoWorkspace';dialog.body.append(selection,choices);
    name.oninput=()=>refresh(false);
    async function paint() {
      const token=++serial, face=active;
      try {
        const photo=await loadPhoto(ids[face]);
        if(token!==serial || !dialog.wrap.isConnected)return;
        await root.naiDrawTrioFace(canvas,draft(),face,photo,overall() ?? '—',owner.name);
      } catch(error){ if(token===serial)dialog.error.textContent='Could not load this face: '+error.message; }
    }
    function refresh(rebuild=true) {
      const complete=ids.every(id=>photos.has(id)) && new Set(ids).size===3;
      previewButton.disabled=!complete;
      save.disabled=!complete || !name.value.trim() || group.in_purgatory;
      back.disabled=active===0;forward.disabled=active===2;
      faces.update(ids,photos,active);
      heading.textContent='Choose the '+indices[active]+' photo';
      for(const {key,input} of sliders){input.disabled=!crops[ids[active]];input.value=crops[ids[active]]?.[key] ?? (key==='zoom'?1:.5);}
      if(rebuild)picker.render();
      if(crop.open)paint();
    }
    async function preview() {
      const recipe=draft(), shared=overall() ?? '—';
      await dialog.run(async()=>{
        const faces=await Promise.all(ids.map(async(id,i)=>{
          const c=make('canvas');await root.naiDrawTrioFace(c,recipe,i,await loadPhoto(id),shared,owner.name);return c;
        }));
        const view=root.naiCards.modal(recipe.name || group.name), cycle=button('Next face',next);
        view.wrap.classList.add('naiDuoViewer','naiTrioPreview');
        const stage=button('',next);stage.setAttribute('aria-label','Next Trio face');
        const caption=make('strong');caption.className='naiDuoSideLabel';caption.setAttribute('aria-live','polite');
        let face=0;
        function show(){stage.replaceChildren(faces[face]);caption.textContent=indices[face];}
        function next(){face=(face+1)%3;show();}
        view.head.lastElementChild.before(caption,cycle);view.body.className='naiTrioStage';view.body.append(stage);show();cycle.focus();
      });
      refresh(false);
    }
    async function persist(trio) {
      let saved;
      await dialog.run(async()=>{saved=await request({method:'POST',path:'/api/sets/'+group.id+'/trio/'+slot,
        headers:{'Content-Type':'application/json'},data:JSON.stringify({expected,trio})});});
      if(saved){dialog.close();await onSave(saved);}else refresh();
    }
    refresh();
    request({method:'POST',path:'/api/battles/summary',headers:{'Content-Type':'application/json'},
      data:JSON.stringify({character_id:group.character_id,kind:'images'})})
      .then(result=>{board=result.entries || [];if(dialog.wrap.isConnected && crop.open)paint();}).catch(()=>{});
  };


  root.naiDuoSetsForPhoto = function(id, library) {
    return (library.sets || []).filter(group => {
      if ((group.kind || 'set') !== 'set' || group.in_purgatory || !group.media_ids?.includes(id)) return false;
      const photos = setPhotos(group, library, group.media_ids);
      removeReservedPhotos(photos, library);
      return photos.has(id) && photos.size >= 2;
    });
  };

  root.naiEditSetDuo = function(group, library, request, onSave, slot=null, frontId=null) {
    const owner = library.characters.find(character => character.id === group.character_id);
    if (!owner || (group.kind || 'set') !== 'set' || root.naiViewerOnly) return;
    const expected = (slot ? group.after_hours_duos?.[slot] : group.after_hours_duo) ?? null;
    const dialog = root.naiCards.modal('Duo · ' + group.name);
    dialog.wrap.classList.add('naiDuoEditor');
    if (expected !== null && expected.version !== 1) {
      dialog.error.textContent = 'Update the Library to edit this Duo format.';
      return;
    }
    const photos = setPhotos(group, library, root.naiCardPickerOrder(group));
    removeReservedPhotos(photos,library,group.id,'duo',slot);
    const ids = sides.map((_, i) => expected?.media_ids?.[i] || (i === 0 ? frontId : null));
    let side = frontId ? 1 : 0;
    const faces = faceSlots(sides, i => { side = i; render(); },
      name => 'Choose ' + name.toLowerCase() + ' photo');
    const actions = make('div');
    actions.className = 'naiEvolutionActions';
    const swap = button('Swap sides', () => { ids.reverse(); render(); });
    const preview = button('Preview flip', async () => {
      const pair = [...ids];
      let overall = null;
      if (expected?.media_ids?.length === 2 && pair.every(id => expected.media_ids.includes(id))) {
        await dialog.run(async () => {
          const board = await request({method:'POST', path:'/api/battles/summary',
            headers:{'Content-Type':'application/json'}, data:JSON.stringify({character_id:owner.id, kind:'images'})});
          const entry = board.entries.find(row => row.duo_side && pair.every(id => row.images.includes(id)));
          if (entry) overall = root.naiCards.ovr(entry, board.entries);
        });
      }
      if (dialog.wrap.isConnected) previewDuo(pair, photos, owner, request, group.name, overall);
    });
    const save = button('Save Duo', () => persist({version:1, media_ids:[...ids]}));
    save.dataset.primary = 'true';
    actions.append(swap, preview, save);
    if (expected !== null) {
      actions.append(button('Remove Duo', () => {
        if (confirm('Remove this Duo from the Set?')) persist(null);
      }));
    }
    const heading = make('h3');
    heading.setAttribute('aria-live', 'polite');
    const picker = photoPicker(photos, id => {
      ids[side] = id;
      if (!photos.has(ids[1 - side])) side = 1 - side;
      dialog.error.textContent = '';
      render();
      faces.faces[side].slot.focus({preventScroll:true});
    }, id => ids.includes(id));
    const selection = make('div');
    selection.className = 'naiDuoSelection';
    selection.append(faces.slots, actions);
    const choices = make('div');
    choices.className = 'naiDuoLibrary';
    choices.append(heading, ...picker.nodes);
    dialog.body.className = 'naiDuoWorkspace';
    dialog.body.append(selection, choices);
    if (group.in_purgatory) dialog.error.textContent = 'Restore this Set from Purgatory before saving its Duo.';
    else if (photos.size < 2) dialog.error.textContent = 'This Duo needs two available Set photos. Photos already used in another Duo are excluded.';

    async function persist(duo) {
      let saved;
      await dialog.run(async () => {
        try {
          saved = await request({method:'POST', path:'/api/sets/' + encodeURIComponent(group.id) + '/duo' + (slot ? '/' + slot : ''),
            headers:{'Content-Type':'application/json'}, data:JSON.stringify({expected, duo})});
        } catch (error) {
          // Older companions serve the updated editor but have no Duo endpoint.
          if (error.message === 'Not found' || error.message === 'Request failed (404)') {
            if (slot) throw new Error('Multiple Duos need companion 2.7.92 or later. Update and restart the companion.');
            throw new Error('Duo saves need Media Library companion 2.7.82 or later. Update and restart the companion, then try again.');
          }
          throw error;
        }
      });
      if (!saved) { render(); return; }
      dialog.close();
      try { await onSave(saved); }
      catch (error) { alert('Duo saved. Refresh the Library to see the change. ' + error.message); }
    }

    function render() {
      faces.update(ids, photos, side);
      const complete = ids[0] !== ids[1] && ids.every(id => photos.has(id));
      swap.disabled = !complete;
      preview.disabled = !complete;
      save.disabled = !complete || !!group.in_purgatory;
      heading.textContent = 'Choose the ' + sides[side].toLowerCase() + ' photo';
      picker.render();
    }
    render();
  };
})();
