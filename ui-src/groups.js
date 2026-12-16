// Shared membership indicators and explicit collection assignment. No polling.
(() => {
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(!root)return;
  const kind=()=> 'Set';
  const icons={
    pin:'<path d="m9 3 6 0-1 6 4 4v2H6v-2l4-4-1-6Zm3 12v6"/>',
    home:'<path d="m3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9"/>',
    link:'<path d="m10 13 4-4m-6 6-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 3 1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0"/>',
    play:'<path d="m7 4 13 8-13 8Z" fill="currentColor" stroke="none"/>'
  };
  root.naiIconSvg=name=>`<svg class="naiSmallIcon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]||icons.link}</svg>`;
  const style=document.createElement('style');
  style.textContent=`
    #naiMemberships{display:flex;gap:5px;flex-wrap:wrap;align-items:center;padding:5px 10px;font:11px system-ui}
    #naiMemberships[hidden],#naiMemberships.hidden{display:none}
    #naiMemberships button{font-size:11px;padding:4px 7px;max-width:100%;overflow-wrap:anywhere}
    .naiSmallIcon{width:14px;height:14px;display:inline-block;vertical-align:middle;flex-shrink:0;pointer-events:none;filter:drop-shadow(0 1px 2px #000) drop-shadow(0 0 1px #000)}
    .naiGroupBadge,.naiMainBadge,.naiVideoBadge{position:absolute;z-index:3;display:grid;place-items:center;width:16px;height:16px;padding:0;background:none;color:#eeeaff;line-height:1;pointer-events:none}
    /* Show the kiss from the upper-right of the approved 1050 × 1500 Duo frame. */
    .naiCardMembershipBadge{position:absolute;top:4px;right:4px;z-index:3;width:27px;height:18px;box-sizing:border-box;border:1px solid #a97576;border-radius:5px;background-color:#efdbca;background-size:105px 150px;background-position:-70px -2px;background-repeat:no-repeat;box-shadow:0 1px 3px #130912b3}
    .tile:has(>.star,>.featuredMark)>.naiCardMembershipBadge{top:25px}
    .naiDuoLightFlip{position:absolute;bottom:14px;left:50%;transform:translateX(-50%);z-index:5}
    .naiGroupBadge{bottom:4px;right:4px}.naiMainBadge{top:5px;left:27px;color:#a1e1d0}.naiVideoBadge{bottom:4px;left:4px;color:#fff}
    .tile:has(> .naiGroupBadge) > .naiReplacementBadge{bottom:24px}
    .tile:has(> .naiRecentSetCaption) > .naiGroupBadge{bottom:24px}
    .tile:has(> .naiRecentSetCaption) > .naiReplacementBadge{bottom:44px}
    .naiCollectionVideo .videoMark{display:none!important}
    .naiSetCover216,.naiSetPick .naiSetCoverBtn{display:grid!important;place-items:center!important;width:20px!important;height:20px!important;min-width:20px!important;padding:2px!important;border:0!important;background:rgba(8,10,25,.18)!important;border-radius:50%!important;color:#fff}
    .naiSetCover216:hover,.naiSetPick .naiSetCoverBtn:hover{background:rgba(8,10,25,.65)!important}
    .naiSetStack{width:18px!important;height:18px!important;padding:1px!important;background:none!important}
    .naiSetCount{font-size:9px!important}.naiSetCoverBtn[aria-pressed="true"]{color:#ffdb66}
    .naiGroupAssign{display:flex;flex-direction:column;gap:12px}
  `;
  const kissFrame = typeof naiCardEditionAssets !== 'undefined' && naiCardEditionAssets.duo?.art;
  if (kissFrame) style.textContent += '.naiCardMembershipBadge{background-image:url(' + JSON.stringify(kissFrame) + ')}';
  root.appendChild(style);
  let snapshot=null, index=new Map();
  function memberships(id,lib){
    if(lib?.sets!==snapshot){snapshot=lib?.sets;index=new Map();for(const s of lib?.sets || [])if((s.kind||'set')==='set')for(const mid of s.media_ids || []){if(!index.has(mid))index.set(mid,[]);index.get(mid).push(s);}}
    return index.get(id)||[];
  }
  root.naiPhotoSets=memberships;
  let indexedSets, cardByPhoto = new Map();
  function cardFor(id, lib) {
    if (!lib?.sets) return null;
    if (indexedSets !== lib.sets) {
      indexedSets = lib.sets;
      cardByPhoto = new Map();
      for (const group of lib.sets) {
        if ((group.kind || 'set') !== 'set' || group.in_purgatory) continue;
        const duos = [group.after_hours_duo, ...Object.values(group.after_hours_duos || {})].filter(Boolean);
        const trios = Object.values(group.after_hours_trios || {});
        if (!duos.length && !trios.length) continue;
        const members = new Set(group.media_ids);
        for (const [kind, recipes, faces] of [['Duo', duos, 2], ['Trio', trios, 3]]) {
          for (const recipe of recipes) {
            const ids = recipe?.media_ids;
            if (recipe?.version !== 1 || !Array.isArray(ids) || ids.length !== faces ||
                new Set(ids).size !== faces || !ids.every(mid => members.has(mid) && !cardByPhoto.has(mid))) continue;
            const card = { kind, ids, owner: group.character_id };
            for (const mid of ids) cardByPhoto.set(mid, card);
          }
        }
      }
    }
    const card = cardByPhoto.get(id);
    if (!card) return null;
    return card.ids.every(mid => {
      const media = root.naiFindMedia(mid, lib);
      return media && media.character_id === card.owner && (media.media_type || 'image') === 'image' &&
        !media.in_review && !media.in_purgatory && !media.flagged_for_removal;
    }) ? card : null;
  }
  function duoFor(id, lib) {
    const card = cardFor(id, lib);
    return card?.kind === 'Duo' ? card.ids : null;
  }
  root.naiDuoPartner=(id,lib)=>{
    const ids=duoFor(id,lib);
    if(!ids)return null;
    const side=id===ids[0]?1:0;
    return {id:ids[side],label:side?'View Duo back':'View Duo front'};
  };
  root.naiOrderDuos=(sorted,lib)=>{
    const visible=new Map(sorted.map(m=>[m.id,m])), emitted=new Set(), result=[];
    for(const m of sorted){
      if(emitted.has(m.id))continue;
      const pair=duoFor(m.id,lib);
      if(pair && pair.every(id=>visible.has(id))){
        result.push(visible.get(pair[0]),visible.get(pair[1]));
        pair.forEach(id=>emitted.add(id));
      }else result.push(m);
    }
    return result;
  };
  root.naiPaintGroupBadge=(tile,m,lib)=>{
    if(m.media_type==='image'&&tile.classList.contains('tile'))root.naiOldChip?.(tile,[m]);
    const groups=memberships(m.id,lib);
    if(!groups.length)return;
    const card = cardFor(m.id, lib);
    if (card) {
      const mark = document.createElement('span');
      mark.className = 'naiCardMembershipBadge ' + (card.kind === 'Duo' ? 'naiDuoBadge' : 'naiTrioBadge');
      mark.title = card.kind;
      mark.setAttribute('role', 'img');
      mark.setAttribute('aria-label', card.kind);
      tile.append(mark);
    }
    const badge=document.createElement('span');badge.className='naiGroupBadge';badge.innerHTML=root.naiIconSvg('link');
    badge.title=groups.map(s=>`${kind(s)}: ${s.name}`).join('\n');badge.setAttribute('aria-label',badge.title);tile.appendChild(badge);
  };
  root.naiRenderMemberships=(m,lib)=>{
    let panel=root.getElementById('naiMemberships');
    if(!panel){panel=document.createElement('div');panel.id='naiMemberships';root.getElementById('qualityInfo').after(panel);}
    panel.replaceChildren();panel.hidden=!m;
    if(!m)return;
    const partner=root.naiDuoPartner(m.id,lib);
    if(partner){
      const flip=document.createElement('button');
      flip.type='button';flip.textContent=partner.label;
      flip.onclick=()=>root.naiOpenDuoPartner(m.id);
      panel.append(flip);
    }
    root.naiPostHistoryButton?.(panel,m);
    for(const s of memberships(m.id,lib)){
      const b=document.createElement('button');b.innerHTML=root.naiIconSvg('link');b.append(document.createTextNode(` ${kind(s)}: ${s.name}`));b.dataset.groupId=s.id;
      b.title=`Open ${kind(s).toLowerCase()} “${s.name}”`;b.onclick=()=>root.naiOpenGroup(s.id);panel.appendChild(b);
    }
    if(root.naiViewerOnly||memberships(m.id,lib).length)return;
    const connect=document.createElement('button');connect.textContent='Add to Set…';connect.id='naiAddToSetMedia';
    connect.onclick=()=>root.naiAssignGroups([m.id]);panel.appendChild(connect);
    if(m.media_type==='image'){const find=document.createElement('button');find.textContent='Find matching Sets';find.className='naiViewerFindMatches';find.onclick=()=>root.naiAssignGroups([m.id],true);panel.appendChild(find);}
  };
  function request(path,body){return new Promise((resolve,reject)=>GM_xmlhttpRequest({method:body?'POST':'GET',url:'http://127.0.0.1:8765'+path,
    headers:{Origin:'https://novelai.net','Content-Type':'application/json'},data:body?JSON.stringify(body):null,timeout:30000,
    onload:r=>{let v;try{v=JSON.parse(r.responseText);}catch(_){reject(Error('Invalid companion response'));return;}if(r.status>=200&&r.status<300)resolve(v);else reject(Error(v.error||'Could not save collection'));},
    onerror:()=>reject(Error('Could not connect to the local companion.')),ontimeout:()=>reject(Error('The companion did not respond.'))}));}
  root.naiRemoveFromSet=async(mediaId)=>{
    if(root.naiViewerOnly)return;
    try{
      const health=await request('/api/health');
      if(!health.set_removal)throw Error('Restart the companion to enable Remove from Set.');
      const lib=await request('/api/library'),media=lib.media.find(m=>m.id===mediaId);
      const sets=(lib.sets||[]).filter(s=>(s.media_ids||[]).includes(mediaId));
      if(!media || !sets.length)throw Error('This image is no longer in a Set. Refresh the library.');
      const wrap=document.createElement('div');wrap.className='modalWrap';
      wrap.innerHTML='<div class="modal"><div class="modalHead"><div class="modalTitle">Remove from Set?</div><button data-close>×</button></div><div class="modalBody"><p id="naiRemoveSetMessage"></p><select id="naiRemoveSetChoice" aria-label="Set to remove from" style="width:100%"></select><p class="muted">The file stays in your library. If it has no other Set and is Set-only, it returns to Main. Review and Purgatory placement is preserved.</p><div id="naiRemoveSetStatus" role="status"></div></div><div class="modalFoot"><button data-close>Cancel</button><button id="naiConfirmRemoveSet" class="danger">Remove from Set</button></div></div>';
      const select=wrap.querySelector('#naiRemoveSetChoice'),confirm=wrap.querySelector('#naiConfirmRemoveSet'),status=wrap.querySelector('#naiRemoveSetStatus');
      wrap.querySelector('#naiRemoveSetMessage').textContent=sets.length===1?`Remove “${media.original_name||'this image'}” from “${sets[0].name}”?`:`“${media.original_name||'This image'}” belongs to multiple Sets. Choose which Set to remove it from.`;
      if(sets.length>1){const blank=document.createElement('option');blank.value='';blank.textContent='Choose a Set…';select.append(blank);}
      for(const s of sets){const option=document.createElement('option');option.value=s.id;option.textContent=s.name;select.append(option);}
      select.hidden=sets.length===1;confirm.disabled=!select.value;select.onchange=()=>confirm.disabled=!select.value;
      let saving=false;
      const close=()=>{if(!saving)wrap.remove();};
      wrap.querySelectorAll('[data-close]').forEach(b=>b.onclick=close);wrap.onclick=e=>{if(e.target===wrap)close();};
      wrap.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();close();}});
      confirm.onclick=async()=>{
        if(saving||!select.value)return;saving=true;confirm.disabled=true;select.disabled=true;
        try{
          await request('/api/sets/'+encodeURIComponent(select.value),{remove_media_ids:[mediaId]});
          const updated=await request('/api/library');wrap.remove();
          root.naiRenderNormalGrid(updated);root.naiSetsApplyLibrary216(updated);root.naiRefreshSelectedMetadata();
        }catch(error){status.textContent=error.message||String(error);}finally{saving=false;confirm.disabled=!select.value;select.disabled=false;}
      };
      root.getElementById('modalRoot').append(wrap);
      (sets.length>1?select:wrap.querySelector('[data-close]')).focus();
    }catch(error){alert(error.message||String(error));}
  };
  root.naiRequireCollections=async()=>{
    const health=await request('/api/health');
    if(!health.mixed_collections)throw Error('Restart the companion to install Sets support, then try again.');
  };
  root.naiAssignGroups=async(ids,findMatches=false)=>{
    try{
      await root.naiRequireCollections();
      const lib=await request('/api/library');
      const media=ids.map(id=>lib.media.find(m=>m.id===id)).filter(Boolean);
      if(!media.length)throw Error('Select saved media first.');
      const characterId=media[0].character_id;
      root.naiPrepareGroupOwner(lib,characterId);
      if(media.some(m=>m.character_id!==characterId))throw Error('Choose media from one character.');
      const wrap=document.createElement('div');wrap.className='modalWrap';
      wrap.innerHTML='<div class="modal"><div class="modalHead"><div class="modalTitle">Add to Set</div><button data-close>×</button></div><div class="modalBody naiGroupAssign"><div class="muted">Adding to a Set moves membership from any previous Set. Purgatory items leave Purgatory; files without categories stay set-only. Other main Images/Videos placement is preserved.</div><input id="naiAssignSearch" type="search" placeholder="Search sets…" aria-label="Search sets"><select id="naiAssignExisting" aria-label="Existing collection"></select><button id="naiAssignAdd" class="primary">Add to selected</button><button id="naiAssignNew">Create new and choose media…</button><div id="naiAssignStatus" role="status"></div></div></div>';
      const modal=root.getElementById('modalRoot');modal.replaceChildren(wrap);
      const select=wrap.querySelector('#naiAssignExisting'),add=wrap.querySelector('#naiAssignAdd');
      const search=wrap.querySelector('#naiAssignSearch');
      const destination=root.naiSetDestination();search.before(destination);
      root.naiMountSetPicker({search,select,destination,getSets:()=>(lib.sets||[]).filter(s=>s.character_id===characterId&&(s.kind||'set')==='set'),getLibrary:()=>lib,getMatchQueries:()=>media,onChange:()=>{add.disabled=!select.value;}});
      if(findMatches)wrap.querySelector('.naiFindMatchingSets')?.click();
      const close=()=>wrap.remove();wrap.querySelector('[data-close]').onclick=close;wrap.onclick=e=>{if(e.target===wrap)close();};
      wrap.querySelector('#naiAssignNew').onclick=()=>root.naiOpenGroupManager(null,ids,null,destination.value==='under_review');
      add.onclick=async()=>{add.disabled=true;try{
        if(destination.value==='under_review')await request('/api/review-sets/'+encodeURIComponent(select.value)+'/add',{media_ids:ids});
        else await request('/api/sets/'+encodeURIComponent(select.value),{add_media_ids:ids,preserve_placement:true});
        const updated=await request('/api/library');
        close();root.naiRenderNormalGrid(updated);root.naiSetsApplyLibrary216(updated);root.naiRefreshSelectedMetadata();
      }catch(e){wrap.querySelector('#naiAssignStatus').textContent=e.message;add.disabled=false;}};
    }catch(e){alert(e.message);}
  };
  root.naiRefreshSelectedMetadata?.();
  root.naiRefreshGrid?.();
})();
