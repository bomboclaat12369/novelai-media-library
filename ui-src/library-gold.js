// Desktop library chrome. The native picker, filters and commands remain the source of truth.
(() => {
  'use strict';
  const host=document.getElementById('nai-media-host'),root=host?.shadowRoot;
  if(!root?.naiLibraryMenu || root.getElementById('libIdentity'))return;
  const id=name=>root.getElementById(name),q=s=>root.querySelector(s);
  const grid=id('grid'),right=q('.right'),char=id('characterSelect'),categories=id('categories');
  const library=()=>root.naiGetLibrary();
  const element=(tag,cls='',label='')=>{
    const el=document.createElement(tag);
    el.className=cls;el.textContent=label;return el;
  };
  const button=(label,action,cls='')=>{
    const el=element('button',cls,label);
    el.type='button';el.title=label;el.setAttribute('aria-label',label);el.onclick=action;
    return el;
  };
  const watch=(el,fn,options={childList:true})=>{
    const mo=new MutationObserver(fn);mo.observe(el,options);return mo;
  };
  // Bundled Lucide outline icons. Keep the license with the offline client.
  const icons={"Users":[["path",{"d":"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"}],["path",{"d":"M16 3.128a4 4 0 0 1 0 7.744"}],["path",{"d":"M22 21v-2a4 4 0 0 0-3-3.87"}],["circle",{"cx":"9","cy":"7","r":"4"}]],"Image":[["rect",{"width":"18","height":"18","x":"3","y":"3","rx":"2","ry":"2"}],["circle",{"cx":"9","cy":"9","r":"2"}],["path",{"d":"m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"}]],"Video":[["path",{"d":"m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"}],["rect",{"x":"2","y":"6","width":"14","height":"12","rx":"2"}]],"Layers":[["path",{"d":"M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"}],["path",{"d":"M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"}],["path",{"d":"M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"}]],"ChevronDown":[["path",{"d":"m6 9 6 6 6-6"}]],"ChevronLeft":[["path",{"d":"m15 18-6-6 6-6"}]],"ChevronRight":[["path",{"d":"m9 18 6-6-6-6"}]],"Search":[["path",{"d":"m21 21-4.34-4.34"}],["circle",{"cx":"11","cy":"11","r":"8"}]],"SlidersHorizontal":[["path",{"d":"M10 5H3"}],["path",{"d":"M12 19H3"}],["path",{"d":"M14 3v4"}],["path",{"d":"M16 17v4"}],["path",{"d":"M21 12h-9"}],["path",{"d":"M21 19h-5"}],["path",{"d":"M21 5h-7"}],["path",{"d":"M8 10v4"}],["path",{"d":"M8 12H3"}]],"Star":[["path",{"d":"M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"}]],"Pencil":[["path",{"d":"M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"}],["path",{"d":"m15 5 4 4"}]],"ZoomIn":[["circle",{"cx":"11","cy":"11","r":"8"}],["line",{"x1":"21","x2":"16.65","y1":"21","y2":"16.65"}],["line",{"x1":"11","x2":"11","y1":"8","y2":"14"}],["line",{"x1":"8","x2":"14","y1":"11","y2":"11"}]],"Maximize":[["path",{"d":"M8 3H5a2 2 0 0 0-2 2v3"}],["path",{"d":"M21 8V5a2 2 0 0 0-2-2h-3"}],["path",{"d":"M3 16v3a2 2 0 0 0 2 2h3"}],["path",{"d":"M16 21h3a2 2 0 0 0 2-2v-3"}]],"Ellipsis":[["circle",{"cx":"12","cy":"12","r":"1"}],["circle",{"cx":"19","cy":"12","r":"1"}],["circle",{"cx":"5","cy":"12","r":"1"}]],"ArrowLeft":[["path",{"d":"m12 19-7-7 7-7"}],["path",{"d":"M19 12H5"}]],"ArrowRight":[["path",{"d":"M5 12h14"}],["path",{"d":"m12 5 7 7-7 7"}]],"ArrowUpDown":[["path",{"d":"m21 16-4 4-4-4"}],["path",{"d":"M17 20V4"}],["path",{"d":"m3 8 4-4 4 4"}],["path",{"d":"M7 4v16"}]],"Check":[["path",{"d":"M20 6 9 17l-5-5"}]],"Copy":[["rect",{"width":"14","height":"14","x":"8","y":"8","rx":"2","ry":"2"}],["path",{"d":"M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"}]],"Menu":[["path",{"d":"M4 5h16"}],["path",{"d":"M4 12h16"}],["path",{"d":"M4 19h16"}]],"FolderOpen":[["path",{"d":"m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"}]],"X":[["path",{"d":"M18 6 6 18"}],["path",{"d":"m6 6 12 12"}]],"Plus":[["path",{"d":"M5 12h14"}],["path",{"d":"M12 5v14"}]],"Settings2":[["path",{"d":"M14 17H5"}],["path",{"d":"M19 7h-9"}],["circle",{"cx":"17","cy":"17","r":"3"}],["circle",{"cx":"7","cy":"7","r":"3"}]]};
  const license="ISC License\n\nCopyright (c) 2026 Lucide Icons and Contributors\n\nPermission to use, copy, modify, and/or distribute this software for any\npurpose with or without fee is hereby granted, provided that the above\ncopyright notice and this permission notice appear in all copies.\n\nTHE SOFTWARE IS PROVIDED \"AS IS\" AND THE AUTHOR DISCLAIMS ALL WARRANTIES\nWITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF\nMERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR\nANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES\nWHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN\nACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF\nOR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.\n\n---\n\nThe following Lucide icons are derived from the Feather project:\n\nairplay, alert-circle, alert-octagon, alert-triangle, aperture, arrow-down-circle, arrow-down-left, arrow-down-right, arrow-down, arrow-left-circle, arrow-left, arrow-right-circle, arrow-right, arrow-up-circle, arrow-up-left, arrow-up-right, arrow-up, at-sign, calendar, cast, check, chevron-down, chevron-left, chevron-right, chevron-up, chevrons-down, chevrons-left, chevrons-right, chevrons-up, circle, clipboard, clock, code, columns, command, compass, corner-down-left, corner-down-right, corner-left-down, corner-left-up, corner-right-down, corner-right-up, corner-up-left, corner-up-right, crosshair, database, divide-circle, divide-square, dollar-sign, download, external-link, feather, frown, hash, headphones, help-circle, info, italic, key, layout, life-buoy, link-2, link, loader, lock, log-in, log-out, maximize, meh, minimize, minimize-2, minus-circle, minus-square, minus, monitor, moon, more-horizontal, more-vertical, move, music, navigation-2, navigation, octagon, pause-circle, percent, plus-circle, plus-square, plus, power, radio, rss, search, server, share, shopping-bag, sidebar, smartphone, smile, square, table-2, tablet, target, terminal, trash-2, trash, triangle, tv, type, upload, x-circle, x-octagon, x-square, x, zoom-in, zoom-out\n\nThe MIT License (MIT) (for the icons listed above)\n\nCopyright (c) 2013-present Cole Bemis\n\nPermission is hereby granted, free of charge, to any person obtaining a copy\nof this software and associated documentation files (the \"Software\"), to deal\nin the Software without restriction, including without limitation the rights\nto use, copy, modify, merge, publish, distribute, sublicense, and/or sell\ncopies of the Software, and to permit persons to whom the Software is\nfurnished to do so, subject to the following conditions:\n\nThe above copyright notice and this permission notice shall be included in all\ncopies or substantial portions of the Software.\n\nTHE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR\nIMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,\nFITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE\nAUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER\nLIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,\nOUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE\nSOFTWARE.\n";
  const icon=(name)=>{
    const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
    const attrs=(el,values)=>{for(const [k,v] of Object.entries(values))if(k!=='key')el.setAttribute(k,v);};
    attrs(svg,{viewBox:'0 0 24 24',width:18,height:18,'aria-hidden':true,fill:'none',stroke:'currentColor','stroke-width':1.7,'stroke-linecap':'round','stroke-linejoin':'round'});
    for(const [tag,props] of icons[name]){
      const node=document.createElementNS(ns,tag);attrs(node,props);svg.append(node);
    }
    return svg;
  };
  const glyph=(name,label,handler)=>{
    const el=button(label,handler,'glIcon');el.replaceChildren(icon(name));return el;
  };
  const proxy=(target,label)=>{
    const el=button(label||target.textContent||target.title,()=>target.click());
    el.disabled=target.disabled;el.title=target.title||el.title;
    el.classList.toggle('active',target.matches('.active,[aria-pressed=true]'));
    return el;
  };
  const heading=text=>element('div','glHeading',text);
  const style=element('style');style.dataset.amber='';
  root.append(document.createComment(license));
  const header=q('.right .panel-head .row'),bar=q('.right .toolbar');
  const tools=id('naiLibToolsPanel'),view=id('naiLibViewPanel');
  const menu=root.naiLibraryMenu;
  const person=menu(header,'libIdentity','','Switch profile');
  const name=element('span','glName');
  person.trigger.append(icon('Users'),name);
  const lookup=element('input');lookup.type='text';lookup.placeholder='Find profile';
  lookup.setAttribute('aria-label',lookup.placeholder);lookup.autocomplete='off';
  const list=element('div','glPeople');
  const choose=opt=>{
    if(!opt||opt.disabled)return;
    if(person.popup.matches(':popover-open'))person.popup.hidePopover();
    if(char.value!==opt.value){char.value=opt.value;char.dispatchEvent(new Event('change',{bubbles:true}))}
  };
  function people(){
    const chars=new Map(library()?.characters?.map(c=>[c.id,c]));
    const portraits=new Map();
    for(const m of library()?.media||[]){
      if(m.media_type==='image'&&m.in_all!==false&&!m.in_review&&!m.in_purgatory&&!portraits.has(m.character_id))
        portraits.set(m.character_id,m.id);
    }
    list.replaceChildren();
    for(const opt of char.options){
      if(opt.hidden||!opt.value||!opt.textContent.toLowerCase().includes(lookup.value.trim().toLowerCase()))continue;
      const row=button(opt.textContent,()=>choose(opt),'glPerson');
      const initials=element('span','glInitial',opt.textContent.slice(0,1).toUpperCase());
      row.prepend(initials);
      const c=chars.get(opt.value);
      const mid=c?.profile?.photos?.[0]||portraits.get(opt.value);
      if(mid && root.naiFindMedia(mid)?.character_id===opt.value){
        const img=element('img');img.alt='';img.hidden=true;
        initials.append(img);
        img.onload=()=>{initials.firstChild?.nodeType===Node.TEXT_NODE&&initials.firstChild.remove();img.hidden=false};
        list.append(row);root.naiLoadThumbnail(mid,img);
      }else list.append(row);
      row.disabled=opt.disabled;
      if(opt.selected){row.classList.add('active');row.append(icon('Check'))}
    }
    if(!list.childElementCount)list.append(heading('No matching profiles'));
  }
  person.popup.append(lookup,list);
  person.popup.style.setProperty('left','calc(var(--nai-right-edge) + 12px)','important');
  person.popup.style.setProperty('max-width','calc(100vw - var(--nai-right-edge) - 20px)');
  lookup.oninput=people;
  lookup.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();list.querySelector('button:not(:disabled)')?.click()}};
  person.popup.addEventListener('beforetoggle',e=>{if(e.newState==='open'){lookup.value='';people()}});
  person.popup.addEventListener('toggle',()=>{if(person.popup.matches(':popover-open'))lookup.focus()});
  const summary=element('div','glSummary');
  const stats=['Image','Video','Layers'].map((symbol,i)=>{
    const field=button(['Images','Videos','Sets'][i],()=>id(['imagesModeBtn','videosModeBtn','naiSetsCat'][i])?.click());
    const count=element('strong'),unit=element('span','glUnit');
    field.replaceChildren(icon(symbol),count,unit);summary.append(field);
    return (n,label)=>{
      const title=n.toLocaleString()+' '+label+(n===1?'':'s');
      field.title=title;field.setAttribute('aria-label',title);
      count.textContent=n.toLocaleString();unit.textContent=label+(n===1?'':'s');
      field.disabled=i===2&&!id('naiSetsCat');
    };
  });
  header.append(summary);
  for(const dir of [-1,1]){
    header.append(glyph(dir<0?'ChevronLeft':'ChevronRight',dir<0?'Previous profile':'Next profile',()=>{
      const opts=Array.from(char.options).filter(o=>o.value&&!o.hidden&&!o.disabled);
      choose(opts[(opts.indexOf(char.selectedOptions[0])+dir+opts.length)%opts.length]);
    }));
  }
  const move=(target,ids)=>ids.forEach(key=>{if(id(key))target.append(id(key))});
  move(person.popup,['naiProfileBtn','naiCharacterStats','addCharacterBtn']);
  id('addCharacterBtn').textContent='Add profile';
  id('refreshBtn').textContent='Refresh library';
  const commands=element('div','glCommands');
  tools.prepend(commands);
  commands.append(heading('Library'));
  move(commands,['addMediaBtn','randomBtn','naiBattlesBtn','naiResumeRapid','refreshBtn']);
  // Embed the original view panel in Tools, retaining the live controls and their grouping.
  view.removeAttribute('popover');
  view.classList.add('glCommands');
  tools.append(heading('View'),view);
  id('naiLibView').hidden=true;

  // Dual-view proportions are independent of thumbnail density and Single/Wide.
  const layoutKey='nai-standalone-dual-layout';
  const layoutLabel=element('label','','Layout');
  const layout=element('select');
  layout.id='naiDualLayout';
  layout.title='Size of the two viewers and the thumbnail panel';
  layout.setAttribute('aria-label','Dual viewer layout');
  layout.append(new Option('Large viewers','viewers'),new Option('Balanced','balanced'),
    new Option('Large thumbnails','thumbnails'));
  let stored;
  try{stored=localStorage.getItem(layoutKey)}catch{}
  layout.value=['balanced','thumbnails'].includes(stored)?stored:'viewers';
  host.dataset.dualLayout=layout.value;
  layout.addEventListener('change',()=>{
    root.naiVirtualGrid.resizePane(()=>{host.dataset.dualLayout=layout.value});
    try{localStorage.setItem(layoutKey,layout.value)}catch{}
  });
  layoutLabel.append(layout);
  view.prepend(layoutLabel);
  const filters=menu(bar,'libFilters','','Filters, categories and sorting');
  filters.trigger.append(icon('SlidersHorizontal'));
  bar.querySelector('.naiSearchField').after(filters.trigger);
  // Expand the existing grid in place. The viewer nodes and their selections stay mounted.
  const viewers=q('.panel.left');
  const paused=new WeakMap();
  function pauseHidden(video){
    if(!video.paused){
      paused.set(video,video.currentSrc);
      video.pause();
    }
  }
  viewers.addEventListener('play',event=>{
    if(host.hasAttribute('data-library-browse')&&event.target.matches('video'))pauseHidden(event.target);
  },true);

  let comparePosition;
  function switchPane(wide){
    const virtual=root.naiVirtualGrid;
    const width=grid.clientWidth, top=grid.scrollTop;
    const gridY=grid.getBoundingClientRect().top;
    // A gap between tiles is fixed in pixels, even when a row triples in height.
    const first=wide&&top&&[...grid.querySelectorAll('.tile,.naiSetTile')].find(t=>t.getBoundingClientRect().bottom>gridY);
    const gap=first&&first.getBoundingClientRect().top-gridY;
    virtual.resizePane(()=>host.toggleAttribute('data-library-browse',wide));
    if(wide){
      if(first?.isConnected&&gap>=0&&gap<=parseFloat(getComputedStyle(grid).rowGap)){
        grid.scrollTop+=Math.round(first.getBoundingClientRect().top-gridY-gap);
      }
      comparePosition={key:virtual.key,width,top,fullTop:grid.scrollTop,count:virtual.mediaCount};
    }else if(comparePosition?.key===virtual.key&&comparePosition.width===grid.clientWidth&&
             comparePosition.count===virtual.mediaCount&&comparePosition.fullTop===top){
      virtual.restoreScroll(comparePosition.top);
    }
  }
  const browse=button('Browse',()=>{
    const wide=!host.hasAttribute('data-library-browse');
    for(const video of viewers.querySelectorAll('video')){
      if(wide)pauseHidden(video);
      else if(paused.has(video)){
        if(video.currentSrc===paused.get(video))video.play().catch(()=>{});
        paused.delete(video);
      }
    }
    switchPane(wide);
    browse.textContent=wide?'Compare':'Browse';
    browse.setAttribute('aria-label',browse.textContent);
    browse.title=wide?'Compare in the viewers':'Browse the Library at full width';
  });
  browse.id='naiBrowseMode';
  browse.textContent='Browse';
  browse.title='Browse the Library at full width';
  filters.trigger.after(browse);
  const searchField=bar.querySelector('.naiSearchField');
  searchField.prepend(icon('Search'));
  const choices=element('div','glChoices');
  filters.popup.append(heading('Browse'));
  move(filters.popup,['mediaModes','naiCombinedFilters','featuredFavoritesFilter','featuredVideoFilter']);
  const sort=element('div','glSort');
  move(sort,['sortSelect','sortDirectionBtn']);
  const scope=element('label','','Search in');
  scope.append(id('naiSearchScope'));
  filters.popup.append(scope,sort,choices);
  const mainTabs='[data-cat="all"],[data-cat="videos"],[data-cat="favorites"],[data-cat="favorite_videos"],#naiReviewCat270,#naiReviewVideoFilter270,#naiSetsCat';
  const extra=()=>[...categories.querySelectorAll('button.cat'),...id('customCategories').querySelectorAll('button.cat')]
    .filter(el=>!el.matches(mainTabs+',.hidden,[hidden]'));
  filters.popup.addEventListener('beforetoggle',e=>{
    if(e.newState!=='open')return;
    choices.replaceChildren();
    for(const section of ['More views','Categories']){
      const entries=extra().filter(el=>!!el.closest('#customCategories')===(section==='Categories'));
      if(entries.length)choices.append(heading(section),...entries.map(el=>proxy(el)));
    }
  });
  // Keep All first in category order for keyboard and programmatic navigation.
  bar.after(categories,id('customCategories'));
  const context=element('div','glContext');categories.after(context);
  let lastData,lastRev,lastOwner;
  function updateHeader(){
    const data=library(),owner=char.value;
    name.textContent=char.selectedOptions[0]?.textContent||'Profiles';
    person.trigger.title=name.textContent;
    const setActive=!!root.naiOpenGroupId?.()||root.naiSetBrowserActive?.();
    const alias=extra().find(el=>el.classList.contains('active'));
    context.replaceChildren();
    if(alias&&!setActive){
      const clear=button(alias.textContent,()=>categories.querySelector('[data-cat="all"]:not(.hidden),[data-cat="videos"]:not(.hidden)')?.click());
      clear.title='Clear category';clear.append(icon('X'));context.append(clear);
    }
    for(const el of categories.querySelectorAll(mainTabs)){
      el.dataset.tab=el.id==='naiSetsCat'?'Sets':el.id.includes('Review')?'Review':el.dataset.cat?.includes('favorite')?'Favorites':'All';
      el.title=el.textContent.trim();
      el.setAttribute('aria-current',String(setActive?el.id==='naiSetsCat':el.classList.contains('active')));
    }
    summary.children[1].classList.toggle('active',id('videosModeBtn').classList.contains('active'));
    if(!data||!owner){summary.hidden=true;return}
    summary.hidden=false;
    if(lastData===data&&lastRev===data.revision&&lastOwner===owner)return;
    lastData=data;lastOwner=owner;lastRev=data.revision;
    let photos=0,videos=0;
    const featured=!data.characters.some(c=>c.id===owner);
    for(const m of data.media){
      if(featured?!m.featured:m.character_id!==owner)continue;
      if(m.media_type==='video')videos++;else photos++;
    }
    stats[0](photos,'photo');stats[1](videos,'video');
    stats[2]((data.sets||[]).filter(s=>s.character_id===owner&&!s.in_purgatory&&(s.kind||'set')==='set').length,'set');
    summary.hidden=featured;
  }
  const observer={childList:true,subtree:true,attributes:true,attributeFilter:['class']};
  watch(id('videosModeBtn'),updateHeader,{attributes:true,attributeFilter:['class']});
  watch(char,updateHeader);watch(categories,updateHeader,observer);watch(id('customCategories'),updateHeader,observer);
  char.addEventListener('change',updateHeader);
  updateHeader();


  // The real controls stay in the Set breadcrumb so shortlist picking, saving
  // and review state still use the same event handlers during grid recycling.
  const foot=element('div','glSetFooter');
  right.append(foot);
  let crumb,controlsObserver,navKey;
  function updateSet(){
    const head=grid.querySelector('.naiSetBreadcrumb'),more=id('naiSetMorePanel');
    if(head!==crumb){
      controlsObserver?.disconnect();crumb=head;
      foot.replaceChildren();navKey=null;
      updateHeader();
      if(!head||!more)return;
      const title=head.querySelector('.naiSetTitle');
      const currentSet=root.naiFindSet(root.naiOpenGroupId());
      if(title&&currentSet){
        const label=currentSet.name||'Untitled';
        const detail=title.textContent.slice(('Set: '+label).length).replace(/^ · /,'').replace(/images?\b/,n=>n==='image'?'photo':'photos');
        title.title=title.textContent;
        title.replaceChildren(element('strong','',label),element('span','',detail));
      }
      const back=id('naiSetBackBtn');back.title='Back';back.setAttribute('aria-label','Back');back.replaceChildren(icon('ChevronLeft'));
      const opts=element('div','glCommands');more.prepend(opts);
      function populate(){
        const actions=[id('naiSetRenameBtn'),id('naiAddToOpenSetBtn'),id('naiSetEditBtn'),id('naiArrangeSet'),id('naiPickCards'),...head.querySelectorAll('.naiSetReminders button')].filter(Boolean);
        opts.replaceChildren(...actions.map(el=>proxy(el)));
        if(root.naiOpenOutfitQueue && currentSet && !currentSet.in_purgatory)
          opts.append(button('Outfit queue',()=>root.naiOpenOutfitQueue({sid:currentSet.id})));
        if(root.naiOpenWardrobe && currentSet)opts.append(button('Wardrobe',()=>root.naiOpenWardrobe(currentSet.id)));
      }
      more.addEventListener('beforetoggle',e=>{if(e.newState==='open')populate()});
      const sortBy=head.querySelector('.naiSetSubnav select');
      if(sortBy){
        const slot=element('label','glSortIcon');slot.append(icon('ArrowUpDown'),sortBy);
        slot.title=sortBy.selectedOptions[0]?.textContent||'Set order';
        id('naiSetMore').before(slot);
      }
      const sub=head.querySelector('.naiSetSubnav');
      if(sub)controlsObserver=watch(sub,drawFooter,{childList:true,subtree:true,attributes:true,attributeFilter:['aria-pressed','disabled']});
    }
    function drawFooter(){
      const picks=id('naiShortlistOnly'),toggle=id('naiShortlistPick'),review=id('naiReviewedSet');
      if(!picks||!review||!toggle||!head?.isConnected){foot.replaceChildren();return}
      const {index,total}=root.naiSetPosition();
      const key=[id('naiOnlyNew')?.getAttribute('aria-pressed'),picks.textContent,toggle.textContent,picks.disabled,toggle.disabled,picks.getAttribute('aria-pressed'),
        review.checked,review.disabled,id('naiReviewedNext').disabled,id('naiOnlyNew')?.textContent,index,total].join('/');
      if(key===navKey)return;
      navKey=key;
      const row=element('div','glPickRow'),nav=element('div','glPager');
      const show=proxy(picks,'Shortlist '+picks.textContent.split('·').pop().trim());show.prepend(icon('Copy'));
      const done=proxy(toggle);done.classList.add('glGold');
      const status=proxy(review,review.checked?'Reviewed':'Pending');
      const mark=element('input');mark.type='checkbox';mark.checked=review.checked;mark.tabIndex=-1;
      mark.setAttribute('aria-hidden','true');mark.style.pointerEvents='none';status.prepend(mark);
      status.role='switch';status.setAttribute('aria-checked',String(review.checked));
      status.title='Toggle reviewed for Main';
      row.append(show,status);
      const advance=proxy(id('naiReviewedNext'),'Review & next');
      advance.title=id('naiReviewedNext').title;
      if(id('naiOnlyNew'))row.append(proxy(id('naiOnlyNew')));
      row.append(done);
      const prev=button('Previous set',()=>root.naiStepSet(-1));
      const next=button('Next set',()=>root.naiStepSet(1));
      prev.prepend(icon('ArrowLeft'));next.append(icon('ArrowRight'));
      prev.disabled=index<=0;next.disabled=index<0||index>=total-1;
      nav.append(prev,element('span','',index<0?'':(index+1)+' / '+total),next);
      foot.replaceChildren(row);
      if(index>=0)foot.append(nav);
      const old=more.querySelector('.glAdvance');old?.remove();
      advance.classList.add('glAdvance');more.prepend(advance);
    }
    if(head&&more)drawFooter();
  }
  watch(grid,updateSet);updateSet();

  // Keep the original commands mounted for their keyboard shortcuts, state and listeners.
  const viewer=q('.left .viewer'),rails=element('div','glRails'),nativeTools=element('div');
  nativeTools.hidden=true;
  nativeTools.append(q('.left .panel-head'),id('naiCompactFooter'));
  viewer.append(rails,nativeTools);
  const slots=[];
  function selectSlot(i){
    if(host.dataset.activeSlot!==String(i))root.naiSetActiveSlot(i);
  }
  function editViewer(i){
    selectSlot(i);
    const mid=root.naiSlotMediaIds()[i],item=mid&&root.naiFindMedia(mid);
    // A and B can belong to different profiles. The editor gets its categories from the picker.
    if(item && item.character_id!==char.value){
      choose(Array.from(char.options).find(opt=>opt.value===item.character_id));
      if(char.value!==item.character_id)return;
    }
    if(!char.value){
      // Layout and Undo are available even before the first profile is created.
      const empty=element('div','modalWrap'),panel=element('div','modal');
      const body=element('div','modalBody glEditTools');
      for(const key of ['splitBtn','naiWideViewer','undoBtn']){
        const command=proxy(id(key),key==='undoBtn'?'Undo':'');
        command.addEventListener('click',()=>empty.remove(),true);
        body.append(command);
      }
      body.append(button('Close',()=>empty.remove()));
      panel.append(body);empty.append(panel);id('modalRoot').append(empty);
      return;
    }
    root.naiOpenLibraryEditor();
    const editor=q('.naiEditLibrary');
    if(!editor)return;
    const pane=editor.querySelector('[data-edit-pane=media]');
    const initial=Array.from(pane.querySelectorAll('input[type=checkbox]'),box=>[box,box.checked]);
    const leave=()=>!initial.some(([box,value])=>box.checked!==value) ||
      confirm('Discard unsaved placement and category changes?');
    function command(target,label){
      const control=proxy(target,label);
      control.dataset.viewerCommand=target.id||'membership';
      control.addEventListener('click',e=>{
        if(target.disabled || !leave()){e.stopImmediatePropagation();return}
        editor.querySelector('[data-close]').click();
      },true);
      return control;
    }
    const tools=element('div','glEditTools');
    tools.append(element('span','',i?'Viewer B':'Viewer A'),
      command(id('splitBtn')),command(id('naiWideViewer')));
    if(item?.media_type==='image'){
      // The old toolbar can still reflect the other slot until the next stage redraw.
      const image=id('stage'+(i+1)).querySelector('img'),crop=id('naiCropBtn');
      crop.disabled=!image;
      tools.append(command(crop,image?.dataset.naiCropKey?'Crop ✓':'Crop'));
    }
    tools.append(command(id('undoBtn'),'Undo'));
    editor.querySelector('.naiEditTabs').append(tools);
    if(!item)return;

    const membership=pane.querySelector('#naiEditMembershipNames');
    const links=element('div','naiEditActions glMediaLinks');
    const actions=pane.querySelector('#assignMediaGroup').parentElement;
    const groups=[];
    for(const source of id('naiMemberships').querySelectorAll('button')){
      if(source.id==='naiAddToSetMedia')continue; // Already in the editor.
      const link=command(source);
      if(source.dataset.groupId)groups.push(link);
      else if(source.classList.contains('naiViewerFindMatches'))actions.append(link);
      else links.append(link);
    }
    if(groups.length)membership.replaceChildren(...groups);
    const outfit=item.media_type==='image'&&root.naiOutfitTarget?.([item.id]);
    if(outfit)links.append(button('Outfit queue',()=>root.naiOpenOutfitQueue(outfit)));
    const head=pane.querySelector('.naiEditMediaHead');
    if(links.childElementCount)(head.querySelector('.libImageActions')||head.lastElementChild).append(links);
    const flags=pane.querySelector('#naiMoveReview270').parentElement;
    const featured=command(id('featuredBtn'),item.featured?'Remove from Featured':'Add to Featured');
    flags.prepend(featured);
    const remove=pane.querySelector('#deleteCurrentImage');
    remove.addEventListener('click',e=>{
      if(!leave() || !confirm('Permanently delete “'+item.original_name+'” from the managed library? This deletes the managed copy and thumbnail.'))
        e.stopImmediatePropagation();
    },true);

    // Reuse the source metadata request, including updates after rotating a photo.
    const file=head.querySelector('.libFile p') || head.querySelector('p');
    const context=item.media_type==='video'?file.textContent:'';
    const quality=()=>{
      const key=item.sha256;
      root.naiSourceQuality(mid).then(data=>{
        if(!file.isConnected || key!==item.sha256)return;
        const dimensions=data.width&&data.height?data.width+' × '+data.height+' px':'';
        const size=data.file_bytes!=null?root.naiFormatBytes(data.file_bytes):'';
        const text=[context,dimensions,size].filter(Boolean).join(' · ');
        if(text)file.textContent=text;
      },()=>{});
    };
    quality();
    watch(head.querySelector('strong'),quality);
  }
  for(const i of [0,1]){
    const stage=id('stage'+(i+1)),label=i?'B':'A',rail=element('div','glRail');
    const slot=button('Select viewer '+label,()=>selectSlot(i),'glSlot');
    slot.textContent=label;
    const action=(symbol,title,command)=>glyph(symbol,title+' · '+label,()=>{
      selectSlot(i);id(command)?.click();
    });
    const count=element('span','glIndex'),fav=action('Star','Favorite','favBtn');
    fav.classList.add('glFavorite');
    const quality=element('span','glQuality'),details=element('div','glDetails');
    const memberships=element('div','glViewerSets');
    details.append(memberships,quality);
    const edit=glyph('Pencil','Edit Library · '+label,()=>editViewer(i));
    const full=action('Maximize','Fullscreen','fullBtn');
    root.naiBindPhotoZoom(stage);
    rail.append(slot,action('ChevronLeft','Previous','prevBtn'),count,action('ChevronRight','Next','nextBtn'),details,fav,edit,full);
    rails.append(rail);
    slots.push({slot,count,quality,fav,full,memberships});
  }
  function paintMemberships(slot,item,index){
    const groups=item ? root.naiPhotoSets(item.id,library()) : [];
    const key=JSON.stringify([item?.id,...groups.map(g=>[g.id,g.name])]);
    if(slot.membershipKey===key)return;
    slot.membershipKey=key;
    slot.memberships.replaceChildren();
    for(const group of groups){
      const label=group.name||'Untitled';
      const link=button('Open Set · '+label,()=>{
        if(root.naiSlotMediaIds()[index]!==item.id)return;
        selectSlot(index);
        root.naiOpenViewerSet(group.id,item.id);
      },'glViewerSet');
      link.dataset.groupId=group.id;
      link.innerHTML=root.naiIconSvg('link');
      link.append(element('span','',label));
      slot.memberships.append(link);
    }
  }
  function paintQuality(slot,item,index){
    const box=slot.quality;
    const key=item ? [item.media_type,item.id,item.character_id,item.sha256].join(':') : '';
    if(slot.qualityKey===key)return;
    slot.qualityKey=key;
    box.replaceChildren();
    box.removeAttribute('title');
    if(!key)return;
    if(item.media_type==='video'){
      const post=button('Record source post',()=>{
        if(root.naiSlotMediaIds()[index]!==item.id)return;
        selectSlot(index);
        root.naiRecordVideoPost(root.naiFindMedia(item.id),index);
      },'glVideoPost');
      post.setAttribute('aria-label','Record source post · Viewer '+(index?'B':'A'));
      post.replaceChildren(element('span','','Record '),'source post');
      box.append(post);
      return;
    }
    function show(source,loading=false){
      if(slot.qualityKey!==key)return;
      const w=Number(source?.width||item.width),h=Number(source?.height||item.height);
      const bytes=source?.file_bytes??item.file_bytes;
      const size=bytes!=null?root.naiFormatBytes(bytes):'';
      const dims=w>0&&h>0?w+' × '+h:'';
      const mp=dims?(w*h/1e6).toFixed(2)+' MP':'';
      const values=[dims,mp,size];
      box.title=values.filter(Boolean).join(' · ');
      box.replaceChildren();
      if(dims)box.append(element('span','glPixels',dims),element('span','glMP',mp));
      else box.append(element('span','glPixels',loading?'…':'Resolution unavailable'));
      if(size)box.append(element('span','glBytes',size));
    }
    show(item,true);
    root.naiSourceQuality(item.id).then(info=>show(info),()=>show(item));
  }
  let badges=[];
  function paintSlots(){
    const ids=root.naiSlotMediaIds();
    const current=root.naiViewerCollectionIds?.();
    const dual=host.dataset.dual==='true';
    for(const tile of badges)delete tile.dataset.viewer;
    badges=[];
    slots.forEach((s,i)=>{
      const mid=ids[i],item=mid&&root.naiFindMedia(mid);
      const active=host.dataset.activeSlot===String(i);
      s.slot.setAttribute('aria-pressed',String(active));
      const pos=current?current.indexOf(mid):root.naiVirtualGrid.mediaIndex?.(mid)??-1;
      const total=current?.length??root.naiVirtualGrid.mediaCount;
      s.count.textContent=active?id('counter').textContent:((pos<0?'—':pos+1)+' / '+(total??'—'));
      paintQuality(s,(dual||i===0)?item:null,i);
      paintMemberships(s,(dual||i===0)?item:null,i);
      s.fav.setAttribute('aria-pressed',String(!!item?.favorite));
      s.fav.disabled=s.full.disabled=!item;
      if(mid&&(dual||i===0)){
        const tile=Array.from(grid.querySelectorAll('.tile[data-id]')).find(node=>node.dataset.id===mid);
        if(tile){tile.dataset.viewer='';badges.push(tile)}
      }
    });
  }
  let frame=0;
  function paintSoon(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;paintSlots()})}
  watch(host,paintSoon,{attributes:true,attributeFilter:['data-dual','data-active-slot']});
  watch(id('counter'),paintSoon);
  watch(id('favBtn'),paintSoon,{attributes:true,attributeFilter:['aria-pressed']});
  watch(id('stages'),paintSoon,{childList:true,subtree:true});
  watch(grid,paintSoon);
  paintSoon();

  style.textContent=`
    :host([data-dual=true]){
      /* Fit 3:4 to the available height. Restore a one-third browser at the
         other end, reserving extra room on displays where it is already wider. */
      --viewer-pair:clamp(56vw,calc(150vh - 54px),min(76vw,100vw - 460px));
      --thumbnail-pair:min(66.6666667vw,calc(var(--viewer-pair) - 5vw));
      --dual-size:var(--viewer-pair);
      --nai-left-edge:var(--dual-size)!important;--nai-right-edge:var(--dual-size)!important
    }
    :host([data-dual=true][data-dual-layout=balanced]){
      --dual-size:calc((var(--viewer-pair) + var(--thumbnail-pair)) / 2)
    }
    :host([data-dual=true][data-dual-layout=thumbnails]){--dual-size:var(--thumbnail-pair)}
    :host([data-library-browse]) {--nai-right-edge:0px!important}
    :host([data-library-browse]) .app .panel.left:not(:has(>.setViewerPreview)) {visibility:hidden}
    :host([data-library-browse]) .app .panel.left:has(>.setViewerPreview) {width:100%!important;z-index:110}
    .app .right #naiBrowseMode {display:inline-flex;align-items:center;justify-content:center;gap:6px;flex:none;
      color:var(--ink);background:var(--sheet);border:1px solid var(--line);border-radius:9px;
      height:36px;padding:0 9px;font:500 14px var(--type)}
    .app .right #naiBrowseMode::before {content:"";width:14px;height:12px;box-sizing:border-box;border:1.5px solid;
      border-radius:3px;background:linear-gradient(currentColor,currentColor) center/1px 100% no-repeat,
      linear-gradient(currentColor,currentColor) center/100% 1px no-repeat}
    :host([data-library-browse]) .app .right #naiBrowseMode {color:var(--gold);background:var(--tint)}
    :host([data-library-browse]) .app .right #naiBrowseMode::before {background-size:1px 100%,0 0}
    .app .right #naiBrowseMode:hover {border-color:var(--gold)}
    .app #naiDualLayout {width:auto;min-width:0;padding:6px 8px;font:12px var(--type)}
    .app .left .viewer {gap:0!important;padding:0!important}
    .app .left #stages .stage {border:0!important;box-shadow:none!important;background:#0e0d0c;overflow:hidden}
    .app .left #stages .stage.slot-active::after {border-color:var(--gold);box-shadow:none}
    .app .naiStandaloneFullscreen{display:none!important}
    .app #stages #stage1 {border-right:1px solid #161310!important}
    .glRails {display:flex;flex:0 0 36px;background:var(--canvas);border-top:1px solid #342f29}
    .glRail {min-width:0;display:flex;align-items:center;flex:1;gap:clamp(1px,1vw - 11px,10px);padding:0 6px;overflow-x:auto;scrollbar-width:none;container-type:inline-size}
    .glRail+.glRail {border-left:1px solid var(--line)}
    :host([data-dual=false]) .glRail+.glRail {display:none}
    .app :is(.glRail,.glSetFooter,.glSummary,.glPager) button,.app .panel .glIcon,.app #libIdentity {
      display:inline-flex;align-items:center;justify-content:center;gap:6px;white-space:nowrap;background:transparent;border:0;
      color:var(--ink);padding:5px 7px;height:31px;font:500 14px var(--type);border-radius:6px;flex:none}
    .app .glRail button {min-width:30px;padding:4px}
    .glDetails {display:flex;min-width:0;flex:1;align-items:center;justify-content:center;gap:14px}
    .glViewerSets {display:flex;align-items:center;min-width:0;gap:4px}
    .glViewerSets:empty {display:none}
    .app .panel .glRail button.glViewerSet {display:inline-flex;flex:0 1 auto;min-width:0;width:auto;max-width:100%;height:26px;color:var(--gold);font:600 13px var(--type);gap:5px;padding:0 4px}
    .glViewerSet svg {flex:none;width:14px;height:14px}
    .glViewerSet span {overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .glViewerSet:hover span {text-decoration:underline}
    @container(max-width:750px){
      .glDetails:has(.glViewerSet) {flex-direction:column;gap:0}
      .glViewerSets {max-width:100%}
      .app .panel .glRail button.glViewerSet {height:18px;font-size:12px}
      .glDetails:has(.glViewerSet) .glQuality {flex-direction:row;font-size:11px}
    }
    @container(max-width:565px){.glDetails:has(.glViewerSet) .glMP {display:none}}
    .glQuality {display:flex;align-items:center;justify-content:center;white-space:nowrap;
      color:var(--muted);font:12px/1.2 var(--type);font-variant-numeric:tabular-nums}
    .app .panel .glRail .glVideoPost {width:auto;height:27px;padding:0 4px;gap:3px;color:var(--gold);font:600 12px var(--type)}
    @container(max-width:750px){.glDetails:has(.glViewerSet) .glQuality button.glVideoPost {height:18px}}
    @container(max-width:380px){.glVideoPost span {display:none}}
    .glQuality .glPixels {color:var(--ink)}
    .glQuality span+span::before {content:'·';padding:0 7px;color:var(--muted)}
    @container(max-width:620px){.glQuality .glBytes{display:none}}
    @container(max-width:520px){
      .glQuality {flex-direction:column;font-size:11px}
      .glQuality span+span::before {display:none}
      .app .panel .glRail button {min-width:26px;width:26px;padding:2px}
      .glIndex {font-size:11px}
    }
    .app .glRail .glSlot {font-size:17px;color:var(--muted)}
    .app .glRail .glSlot[aria-pressed=true]{color:var(--gold);border-radius:0;box-shadow:inset 0 -2px var(--gold)}
    .app .glRail .glIcon[aria-pressed=true] {color:var(--gold)}
    .glRail .glFavorite[aria-pressed=true] svg {fill:currentColor}
    .glIndex {font:13px var(--type);font-variant-numeric:tabular-nums;min-width:45px;white-space:nowrap;text-align:center}
    @container(max-width:360px){.app .panel .glRail button {min-width:23px;width:23px;padding:1px}}
    .app .naiEditLibrary .naiEditTabs {flex-wrap:wrap;align-items:center}
    .glEditTools {display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-left:auto}
    .glEditTools span {font:600 12px var(--type);color:var(--muted);margin-right:3px}
    .app .naiEditLibrary .glEditTools button {font-size:12px!important;padding:6px 10px!important;
      background:var(--canvas)!important;color:var(--ink)!important;border:1px solid var(--line)!important}
    .app .naiEditLibrary .glEditTools button:is(.active,:hover),.app .naiEditLibrary #naiEditMembershipNames button {
      color:var(--gold)!important;border-color:var(--gold)!important}
    .app .naiEditLibrary #naiEditMembershipNames {display:flex;gap:5px;flex-wrap:wrap}
    .app .naiEditLibrary #naiEditMembershipNames button {white-space:normal;overflow-wrap:anywhere;max-width:100%}
    .app .naiEditLibrary .glMediaLinks {display:flex;gap:6px;flex-wrap:wrap;margin:0}
    @media(max-width:710px){.app .naiEditLibrary .glEditTools{flex-basis:100%;margin:6px 0 0}}
    .app .right .panel-head {padding:9px 12px 7px;background:none;border-bottom:0}
    .app .right .panel-head .row {gap:5px;flex-wrap:nowrap}
    .app .right .panel-head .row:before,.app #characterSelect,.app #naiLibView,.app #customCategories,.app #naiFlagViews {display:none!important}
    .app #libIdentity {min-width:0;max-width:38%;flex:0 1 auto;font-size:20px;padding:3px;gap:8px;height:40px}
    #libIdentity>svg,.glSummary svg {color:var(--muted);flex:none}
    #libIdentity:after {flex:none;margin:0 4px 2px 0}
    .glName {overflow:hidden;text-overflow:ellipsis}
    .glSummary {margin:0 auto;display:flex;align-items:center;flex-shrink:0}
    .glSummary[hidden]{display:none}
    #libIdentity:has(+.glSummary[hidden]) {margin-right:auto}
    .app .glSummary button {font:13px var(--type);height:28px;color:var(--muted);padding:3px 9px;gap:4px}
    .app .glSummary button+button {border-left:1px solid #40382f;border-radius:0}
    .glSummary strong {font-weight:500;color:var(--ink)}
    .glSummary svg{width:16px;margin-right:2px}
    .app .right svg {pointer-events:none}
    .app .right #libIdentityPanel {width:min(310px,90vw)}
    .app #libIdentityPanel>.naiSearchField {flex:0 0 auto!important;width:100%!important}
    .app #libIdentityPanel input {width:100%;height:36px;flex:none;padding:7px 10px;font-size:14px;border:1px solid var(--line)}
    .app #libIdentityPanel>button {flex:none}
    .app .glSummary button.active {color:var(--gold);background:var(--tint)}
    .app .glSummary button.active :is(svg,strong){color:var(--gold)}
    .app #grid .naiSetTitle span {margin-left:10px;font-weight:400;color:var(--muted)}
    .app #grid .naiSetTitle strong {font-weight:600}
    .app .glSetFooter button:disabled,.app .glRail button:disabled {opacity:.48}
    .app #grid .tile.naiPickEligible:has(.naiPickMain) {outline:2px solid var(--gold)!important;outline-offset:-2px!important}
    .app #grid .tile.naiPickEligible:hover {outline-color:var(--gold)!important}
    .app #libIdentityPanel :is(#addCharacterBtn,.glPerson){display:flex;align-items:center;gap:10px;width:100%;height:auto!important;justify-content:flex-start}
    .glPeople {max-height:46vh;overflow:auto;border-bottom:1px solid var(--line);padding:4px 0}
    .app #libIdentityPanel .glPerson {font-size:14px!important}
    .glPerson svg {margin-left:auto}
    .glInitial {display:grid;place-items:center;width:35px;height:35px;border-radius:50%;background:var(--lift);color:var(--gold);overflow:hidden;flex:none}
    .glInitial img {width:100%;height:100%;object-fit:cover;object-position:center 28%}
    .glHeading {font:600 11px var(--type);text-transform:uppercase;letter-spacing:.09em;color:var(--muted);padding:9px 9px 4px}
    .glCommands,.glChoices {display:flex;flex-direction:column;gap:2px}
    .app .right .toolbar {padding:1px 14px 6px;align-items:center;gap:7px;flex-wrap:nowrap}
    .right .toolbar .naiSearchField {position:relative;min-width:0!important}
    .app .right .toolbar #search {padding:8px 34px;height:36px;font-size:14px;background:var(--canvas)!important;border-radius:9px}
    .naiSearchField>svg {position:absolute;top:50%;left:10px;transform:translateY(-50%);color:var(--muted);z-index:1}
    .app .right #libFilters,.app .right #naiLibTools {background:var(--sheet);color:var(--ink);border:1px solid var(--line);height:36px;border-radius:9px;font-size:14px;font-weight:500}
    .app .right #libFilters {width:36px;padding:2px}
    #libFilters:after{display:none}
    .app #libFiltersPanel,.app #naiLibToolsPanel {width:264px}
    .app #naiLibToolsPanel #naiLibViewPanel.glCommands {
      display:flex!important;position:static!important;width:100%;max-width:none;padding:0;overflow:visible;
      box-shadow:none!important;border:none!important;background:none!important}
    .app .right #libFiltersPanel #mediaModes {background:var(--canvas);border-color:var(--line);margin:0;align-self:stretch}
    .app .right #libFiltersPanel #mediaModes button {flex:1;text-align:center}
    .glSort {display:flex;align-items:center;gap:5px}
    .glSort select {flex:1!important}
    .app #naiLibToolsPanel :is(#refreshBtn,#randomBtn,#naiBattlesBtn,#addMediaBtn) {font-size:13px!important;text-align:left;width:100%;height:auto;justify-content:start}
    .app .right #categories {display:flex;gap:0;flex-wrap:nowrap;padding:0 12px;border-bottom:1px solid var(--line);flex:none}
    .app #categories>button:not([data-tab]) {display:none!important}
    .app #categories>button[data-tab] {position:relative;flex:1;min-width:0;font-size:0!important;gap:0;justify-content:center;
      border:0;border-radius:0;padding:0!important;height:38px;background:none!important;color:var(--ink)!important;box-shadow:none}
    .app #categories>button[data-tab]::before {content:attr(data-tab);font:500 15px var(--type)}
    .app #categories>button[data-tab]>* {display:none}
    .app #categories>button[data-tab][aria-current=true] {box-shadow:inset 0 -3px var(--gold)!important;color:var(--gold)!important}
    .app #categories>button[data-tab="Sets"] {order:2}
    .app #categories>button[data-tab="Review"] {order:3}
    .glContext:empty {display:none}
    .glContext button {display:flex;align-items:center;gap:8px;margin:3px 12px;color:var(--gold);background:var(--tint)}
    .app .right #grid {padding-inline:10px}
    /* Align the sticky Set title with the scrollport, including in Pick mode. */
    .app .right #grid:has(> .naiSetBreadcrumb #naiSetMore) {padding-top:0}
    .app .right #grid .naiSetBreadcrumb {border:0;background:var(--canvas);box-shadow:none;padding:6px 1px}
    .app #grid .naiSetBreadcrumb:has(#naiSetMore){flex-wrap:nowrap;gap:5px;position:sticky;top:0;z-index:12}
    .app #grid .naiSetBreadcrumb:has(#naiSetMore) .naiSetTitle {font-size:14px;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;color:var(--ink)}
    .app #grid .naiSetBreadcrumb:has(#naiSetMore)>:is(.naiSetSubnav,#naiSetRenameBtn,#naiSetEditBtn,#naiAddToOpenSetBtn) {display:none!important}
    .app #grid .naiSetBreadcrumb :is(#naiSetMore,#naiSetBackBtn,.naiSetFavorite),.glSortIcon {background:none;border:none;color:var(--ink);padding:4px!important;font-size:18px!important;display:grid;place-items:center;width:30px;min-width:30px;height:30px}
    .glSortIcon {position:relative;border-radius:6px}
    .glSortIcon select {position:absolute;inset:0;width:100%;height:100%;opacity:0}
    .glSortIcon:focus-within {outline:1px solid var(--gold)}
    .app #grid #naiSetMorePanel {width:235px}
    .app #grid #naiSetMorePanel button {width:100%;text-align:left;font-size:13px!important}
    .glSetFooter:empty {display:none}
    .glSetFooter {padding:0 14px 4px;flex:none}
    .glPickRow,.glPager {display:flex;gap:6px;align-items:center;justify-content:space-between;padding:9px 0;border-top:1px solid var(--line)}
    .app .glPickRow .glGold {background:var(--gold);color:#20170c;font-weight:600;min-width:70px}
    .app .glPickRow [role=switch] input {appearance:none;width:30px;height:18px;border-radius:10px;border:1px solid var(--line);background:var(--lift);margin:0}
    .app .glPickRow [role=switch] input:checked {background:var(--gold)}
    .app .glPickRow [role=switch] input::after {content:"";display:block;width:12px;height:12px;background:var(--ink);border-radius:50%;margin:2px}
    .app .glPickRow [role=switch] input:checked::after {background:var(--deep);margin-left:14px}
    .app .glPickRow button.active {color:var(--gold)}
    .glPager span {color:var(--muted);font:13px var(--type)}
    .app .right #categories>button[data-tab]:hover,.app :is(.glRail,.glSetFooter,.glSummary) button:not(.glGold,:disabled):hover,
    .app #libIdentity:hover,.app .panel .glIcon:hover,.app .glSortIcon:hover,.app .right #libFilters:hover,.app .right #naiLibTools:hover {background-color:var(--lift)!important;color:var(--gold)!important}
    @container (max-width:610px){
      .glSummary .glUnit {display:none}
      .app .glSummary button {padding:3px 7px}
      .app #libIdentity {font-size:17px}
      .app .glSetFooter button {font-size:12px}
    }
    @container (max-width:440px){
      .app .glSummary button {padding:2px 4px;font-size:11px}
      .glSummary svg {width:13px}
      .app .right .panel-head {padding-inline:4px}
      .app .right .panel-head .glIcon {width:24px;padding:1px}
      .app #categories>button[data-tab]::before {font-size:12px}
      .glPickRow{flex-wrap:wrap}
    }
    @media(max-height:720px){
      .app .right .panel-head {padding-block:2px}
      .glPickRow,.glPager {padding:3px 0}
      .app #categories>button[data-tab]{height:30px}
    }
  `;
  root.append(style);
})();
