// Personal, same-character image and set battles. Votes live in the companion.
(() => {
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  if(document.documentElement.dataset.naiStandalone!=='1'||!root||root.getElementById('naiBattlesBtn'))return;
  const make=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e;};
  const button=(text,fn,cls='')=>{const b=make('button',cls,text);b.type='button';b.onclick=fn;return b;};
  const ranks=root.naiRanks;
  const request=(action,body)=>root.naiOutfitRequest('/api/battles/'+action,body);
  const style=make('style');style.textContent=`
    .naiTradingCard[data-trio-face]{border:0!important;border-radius:0!important;padding:0!important;clip-path:none!important;background:#15151a!important}
    .naiTradingCard[data-trio-face]>.naiTrioCanvas{position:absolute;inset:0;width:100%;height:100%;z-index:12;pointer-events:none;background:#15151a}
    .naiBattleWrap{position:fixed;inset:0;z-index:2147483647;background:#080a18f5;color:#eee;font:14px system-ui;display:flex;flex-direction:column;padding:10px 16px;box-sizing:border-box;overflow:auto}
    .naiBattleWrap *{box-sizing:border-box}.naiBattleWrap>div:not(.naiBattleArena):not(.naiBattleBoard){flex-shrink:0}.naiBattleCard>:not(.naiBattlePhoto){flex-shrink:0}.naiBattleWrap button,.naiBattleWrap select,.naiBattleWrap input{font:inherit;color:inherit;background:#252b43;border:1px solid #525d7a;border-radius:7px;padding:6px 10px;width:auto;max-width:100%}
    .naiBattleWrap button{cursor:pointer}.naiBattleWrap button:disabled{opacity:.45;cursor:default}.naiBattleWrap button:focus-visible{outline:2px solid #b9afff;outline-offset:3px}
    .naiBattleWrap .naiBattlePrimary{background:#9d91ed;color:#111329;border-color:#b7abff;font-weight:650}
    .naiBattleHead,.naiBattleTools,.naiBattleActions{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}.naiBattleHead{justify-content:space-between}.naiBattleHead h2{margin:0;font-size:20px}
    .naiBattleTools label{display:flex;align-items:center;gap:6px}.naiBattleTools input[type=number]{width:75px}.naiBattleTools input[type=checkbox]{width:17px;height:17px}
    .naiBattleNote{color:#b5bed5;font-size:12px;margin:3px 0 6px}.naiBattleStatus{color:#d4ccff;min-height:20px}.naiBattleError{color:#ffb7a8;white-space:pre-wrap;margin:8px 0}
    .naiBattleArena{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);grid-template-rows:minmax(0,1fr);gap:12px;flex:1;min-height:320px}.naiBattleCard{min-width:0;min-height:0;background:#11172a;border:1px solid #39445e;border-radius:12px;padding:8px;display:flex;flex-direction:column;gap:5px}
    .naiBattleCard h3{margin:0;text-overflow:ellipsis;overflow:hidden;white-space:nowrap;font-size:16px}.naiBattlePhoto{display:block;width:100%;height:0;min-height:0;flex:1 1 0px;object-fit:contain;background:#080d19;cursor:pointer;border-radius:6px}
    .naiBattleBrowse{display:flex;align-items:center;gap:8px;justify-content:center}.naiBattleBrowse span{color:#bdc7e0}.naiBattleSamples{display:flex;justify-content:center;gap:6px;height:48px;flex-shrink:0}.naiBattleSamples button{padding:2px;min-width:0;width:64px;background:#0b1020}.naiBattleSamples img{width:100%;height:100%;object-fit:contain}.naiBattleSamples button[aria-pressed=true]{border-color:#b9afff}
    .naiBattleChoose{width:100%!important}.naiBattleActions{justify-content:center;margin:6px 0 0}.naiBattleBoard{overflow:auto;flex:1;min-height:0}.naiBattleRow{display:grid;grid-template-columns:50px 60px minmax(130px,1fr) 110px 100px;align-items:center;gap:12px;padding:10px;border-bottom:1px solid #30394f}.naiBattleRow img{width:56px;height:64px;object-fit:contain}.naiBattleRow strong{overflow-wrap:anywhere}.naiBattleRow small{display:block;color:#b5bed5}.naiBattleEmpty{padding:40px 15px;text-align:center;color:#c4cce0}.naiBattleWrap [hidden]{display:none!important}
    .naiBattleLight.naiHasPicks{display:grid;grid-template-columns:minmax(0,1fr) minmax(270px,36%);grid-template-rows:auto minmax(0,1fr) auto auto;align-items:stretch}
    .naiHasPicks>.naiLightHeader,.naiHasPicks>.naiCardFlipHint,.naiHasPicks>.naiBattleBrowse{grid-column:1/-1;text-align:center}
    .naiHasPicks>.naiCardLightStage{grid-row:2;grid-column:1}
    .naiAlternatives{grid-row:2;grid-column:2;background:#14192b;border:1px solid #353d58;border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:9px;min-width:0;min-height:0;overflow:auto}
    .naiAlternatives[hidden]{display:none}
    .naiAlternatives h3{font:600 16px system-ui;margin:0}
    .naiAlternatives .naiPickPreview{width:100%;max-width:100%;flex:1;min-height:90px;height:0;object-fit:contain;background:#090d1a;border-radius:7px}
    .naiAltStrip{display:flex;gap:6px;overflow:auto;flex-shrink:0;padding:2px}
    .naiAltStrip button{flex:0 0 82px;display:flex;align-items:center;flex-direction:column;gap:3px;padding:4px;font-size:11px}
    .naiAltStrip button[aria-pressed=true]{border-color:#8cedce;background:#1d3d3c}
    .naiAltStrip img{width:74px;height:80px;object-fit:contain}
    .naiAlternatives output{color:#c8cfeb;font:13px/1.4 system-ui}
    .naiAlternatives .naiConfirmSwitch{background:#246557;color:white;border-color:#529e89;min-height:36px}
    .naiAlternatives .naiConfirmSwitch:disabled{opacity:.5}
    @media(max-width:760px){
      .naiBattleLight.naiHasPicks{grid-template-columns:minmax(0,1fr) minmax(0,1fr);padding:6px;gap:5px}
      .naiAlternatives{padding:6px;gap:5px}
      .naiAltStrip img{height:50px}
    }
    .naiBattleLight{position:absolute;inset:0;background:#080b16fa;z-index:2;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:20px;gap:12px}.naiBattleLight img{max-width:96%;max-height:80vh;object-fit:contain}.naiBattleLight .naiBattleBrowse{flex-wrap:wrap}
    @media(max-width:800px){.naiBattleWrap{padding:12px}.naiBattleArena{gap:8px}.naiBattlePhoto{height:38vh}.naiBattleRow{grid-template-columns:30px 45px minmax(90px,1fr) 75px}.naiBattleRow>button{grid-column:3/5}.naiBattleSamples{height:45px}.naiBattleHead h2{font-size:18px}}

    .naiBattleWrap .naiBattleMosaic{flex:1 1 0px;min-height:0;min-width:0;display:grid;gap:5px;cursor:pointer;background:#080c13;border-radius:6px;overflow:hidden}
    .naiBattleSetImage{display:block;min-width:0;min-height:0;width:100%;height:100%;object-fit:contain;background:#080c13}
    .naiBattleWrap .naiBattleFooter{display:flex;gap:6px;align-items:center;flex-shrink:0}.naiBattleWrap .naiBattleFooter .naiBattleChoose{flex:1;width:auto!important}.naiBattleWrap .naiBattleFooter>button{white-space:nowrap}
    .naiBattleSetMeta{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:10px;color:#a9b6ca;min-height:15px}.naiBattleGridMessage{color:#ffc5ad}.naiBattleGridMessage:empty+.naiBattleRetry{display:none}.naiBattleWrap .naiBattleRetry{padding:2px 6px;font-size:10px}.naiBattleError:empty{display:none}
    .naiBattleWrap .naiBattleMmr small{font-size:10px;color:#a7b4c9;font-weight:400}.naiBattleRowControls{display:flex;gap:4px;flex-wrap:wrap}.naiBattleWrap .naiBattleRowControls button{font-size:11px;padding:5px 7px}.naiBattleWrap .naiBattleRow{grid-template-columns:40px 60px minmax(120px,1fr) 150px 130px}
    @media(max-width:900px){.naiBattleWrap .naiBattleMmr{flex-wrap:wrap;justify-content:flex-end;max-width:65%}.naiBattleWrap .naiBattleMmr small{display:none}.naiBattleWrap .naiBattleFooter>button{font-size:11px;padding:6px}.naiBattleWrap .naiBattleRow{grid-template-columns:25px 40px minmax(90px,1fr) 100px}.naiBattleRowControls{grid-column:3/5}}

    .naiBattleWrap .naiBattleFooter{flex-wrap:wrap}.naiBattleFooter>button:last-child{font-size:11px}.naiBattleWrap .naiBattleMmr .naiRankBadge svg{width:24px;height:24px}
    .naiGalleryHead{display:flex;align-items:center;justify-content:space-between;padding:16px 0 8px}.naiGalleryHead h2{font-size:28px;font-weight:650;letter-spacing:-.035em;margin:4px 0 8px}.naiGalleryHead p{margin:0}
    .naiRankLegend{display:flex;gap:8px;flex-wrap:wrap;padding:8px 0 16px}.naiRankLegend .naiRankBadge{background:transparent;border-color:transparent}.naiRankLegend .naiRankEmblem{width:38px!important;height:38px!important}
    .naiGalleryTools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:#131c29;padding:10px;border:1px solid #2d3c51;border-radius:10px}.naiGalleryTools>input{min-width:150px;flex:1}.naiGalleryTools label{display:flex;gap:8px;align-items:center;color:#afbed0;font-size:12px}.naiGalleryTools input[type=range]{width:100px;padding:0;accent-color:#c5b3e8}
    .naiBattleGallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(var(--card-size,240px),100%),1fr));gap:16px;align-items:start;padding:2px 0 18px}
    .naiBattleRankCard{min-width:0;overflow:hidden;background:#141d2a;border:1px solid #2d3b50;border-radius:12px;box-shadow:0 5px 18px #0002}.naiBattleRankCard[data-podium=true]{border-color:color-mix(in srgb,var(--medal,#c4b6e8) 55%,#293447);box-shadow:0 0 0 1px #ffffff04}
    .naiBattleWrap button.naiBattleGalleryVisual{position:relative;display:grid;grid-template-columns:1fr;gap:3px;width:100%;padding:0;border:0;border-radius:0;background:#080d15;aspect-ratio:4/5;overflow:hidden}.naiBattleGalleryVisual[data-count="2"],.naiBattleGalleryVisual[data-count="3"],.naiBattleGalleryVisual[data-count="4"]{grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr))}.naiBattleGalleryVisual[data-count="2"]{grid-template-rows:minmax(0,1fr)}.naiBattleGalleryVisual[data-count="3"] img:first-child{grid-row:span 2}.naiBattleGalleryVisual img{display:block;width:100%;height:100%;min-width:0;min-height:0;object-fit:contain}
    .naiGalleryPosition,.naiGalleryCount{position:absolute;display:flex;align-items:center;gap:5px;background:#0b1222e8;border:1px solid #ffffff28;border-radius:5px;padding:5px 8px;font-weight:700;pointer-events:none}.naiGalleryPosition{top:9px;left:9px;font-size:16px}.naiGalleryPosition svg{width:21px;height:21px}.naiGalleryCount{bottom:9px;right:9px;font-size:11px;font-weight:500}
    .naiGalleryInfo{padding:12px}.naiGalleryName{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;font-weight:550;color:#bcc9dc;margin-bottom:7px}.naiGalleryRating{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:5px}.naiGalleryRating>.naiRankBadge{border:0;background:none!important;padding:0;gap:3px;font-size:11px}.naiGalleryRating .naiRankEmblem{width:50px!important;height:50px!important}.naiGalleryRating>strong{font-size:15px;font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap}
    .naiGalleryDetail{font-size:10px;color:#9eafc7;margin:6px 0}.naiCloseContender{display:inline-block;font-size:10px;color:#b9c9db;background:#273346;border-radius:4px;padding:3px 5px;margin:2px 5px 4px 0}.naiGalleryDelta{font-size:10px;color:#e5a0a0;display:inline-block;margin:2px 0 4px}.naiGalleryDelta[data-positive=true]{color:#8fd8ba}.naiBattleWrap .naiGalleryFocus{display:block;width:100%;margin-top:8px;font-size:11px;background:#202d40;border-color:#3a4a63}
    @media(max-width:900px){.naiGalleryTools{gap:6px}.naiGalleryTools select{max-width:165px;font-size:11px}.naiBattleGallery{gap:10px}.naiGalleryRating>strong{font-size:12px}.naiGalleryRating .naiRankEmblem{width:38px!important;height:38px!important}}
  `;root.append(style);queueMicrotask(()=>root.append(style));
  const launch=button('Battles',()=>open());launch.id='naiBattlesBtn';
  const anchor=root.getElementById('randomBtn');if(anchor)anchor.after(launch);else root.querySelector('.right .toolbar')?.append(launch);
  let active=false;
  root.naiOpenBattles=open;
  async function open(options={}){
    if(active)return;
    const select=root.getElementById('characterSelect'),owner=select?.value;
    if(!owner){alert('Choose a character first.');return;}
    active=true;
    const previousFocus=root.activeElement,wrap=make('section','naiBattleWrap');wrap.setAttribute('role','dialog');wrap.setAttribute('aria-modal','true');wrap.setAttribute('aria-label','Image and Set Battles');
    const head=make('div','naiBattleHead'),title=make('h2','',`${select.selectedOptions[0]?.textContent||'Character'} · Battles`),close=button('Close',dismiss);head.append(title,close);
    const tools=make('div','naiBattleTools');
    function choice(label,values){const l=make('label','',label),s=make('select');s.setAttribute('aria-label',label);for(const [value,text] of values){const o=make('option','',text);o.value=value;s.append(o)}l.append(s);tools.append(l);return s;}
    const kind=choice('Battle type',[['images','Images'],['sets','Sets']]);kind.value=options.kind==='sets'?'sets':'images';
    const mode=choice('Mode',[['rank','Rank my library'],['placements','Finish placements'],['winner','Winner stays'],['refine10','Refine top 10'],['refine25','Refine top 25'],['refine50','Refine top 50']]);
    const category=choice('Battle category',[['','All categories']]);
    function categories(){const person=root.naiGetLibrary?.()?.characters?.find(c=>c.id===owner);category.replaceChildren();for(const c of [{id:'',name:'All categories'},...(kind.value==='sets'?person?.set_categories||[]:(person?.categories||[]).filter(c=>(c.media_type||'image')==='image'))]){const o=make('option','',c.name);o.value=c.id;category.append(o)}}categories();
    const length=choice('Session',[['0','Continuous'],['10','10 votes'],['25','25 votes'],['50','50 votes']]);length.value='0';
    const minLabel=make('label','','Minimum items'),minimum=make('input');minimum.type='number';minimum.min='1';minimum.max='10000';minimum.value='5';minimum.setAttribute('aria-label','Minimum set items');minLabel.append(minimum);
    const sizeLabel=make('label'),similar=make('input');similar.type='checkbox';similar.setAttribute('aria-label','Similar-size opponents');sizeLabel.append(similar,document.createTextNode('Similar-size opponents (within 2×)'));tools.append(minLabel,sizeLabel);
    const start=button('Start battles',()=>act('start',{mode:mode.value,category:category.value,limit:Number(length.value),minimum:Number(minimum.value),similar:similar.checked}), 'naiBattlePrimary');start.id='naiBattleStart';
    const arrivalsButton=button('New arrivals',()=>{view='board';galleryFeed='new';gallerySearch='';galleryTier=galleryStatus=galleryEdition='all';galleryOrder='rank';paint()}),placementsButton=button('Needs placement',()=>{view='board';galleryFeed='placement';gallerySearch='';galleryTier=galleryStatus=galleryEdition='all';galleryOrder='rank';paint()});
    const boardButton=button('Leaderboard',()=>{view=view==='board'&&galleryOrder==='rank'&&galleryFeed==='all'?'battle':'board';galleryOrder='rank';galleryFeed='all';paint();});boardButton.id='naiBattleLeaderboard';
    const trophiesButton=button('Trophy Cabinet',()=>{view=view==='trophies'?'battle':'trophies';paint()});trophiesButton.id='naiBattleTrophies';
    const ratingLabel=make('label'),showRating=make('input');showRating.type='checkbox';showRating.checked=localStorage.getItem('nai-battle-show-mmr')!=='0';showRating.onchange=()=>{localStorage.setItem('nai-battle-show-mmr',showRating.checked?'1':'0');paint()};ratingLabel.append(showRating,document.createTextNode('Show MMR'));tools.append(ratingLabel);
    const refresh=button('Refresh',()=>load(false)),undo=button('Undo last vote',()=>act('undo'));undo.id='naiBattleUndo';const movementButton=button('Recent movement',()=>{view='board';galleryOrder='movement';paint()});const stopFocus=button('End focus',()=>act('resume'));stopFocus.hidden=true;tools.append(start,stopFocus,boardButton,arrivalsButton,placementsButton,movementButton,trophiesButton,undo,refresh,button('Collection HQ',()=>{wrap.inert=true;root.naiCards.openHQ(owner,{onClose:()=>{wrap.inert=false},onLaunch:dismiss}).catch(e=>{wrap.inert=false;error.textContent=e.message})}));
    const note=make('p','naiBattleNote'),status=make('div','naiBattleStatus'),error=make('div','naiBattleError'),arena=make('div','naiBattleArena'),board=make('div','naiBattleBoard'),actions=make('div','naiBattleActions');error.setAttribute('role','alert');status.setAttribute('role','status');arena.tabIndex=-1;
    const tie=button('Tie [T]',()=>vote('tie')),skip=button('Skip [S]',()=>vote('skip'));actions.append(tie,skip);
    if(root.naiCardStudio)tools.append(button('Card Studio',()=>root.naiCardStudio().catch(e=>{error.textContent=e.message})));
    wrap.append(head,tools,note,status,error,arena,board,actions);root.append(wrap);
    let voteReceiptTimer=0;let captainMessage='',lastResult='',state=null,view='battle',pending=false,closed=false,serial=0,light=null;
    let galleryFeed='all',seenTimer=0,seenTokens=null;const seenQueue=new Map();
    let entryMap=new Map(),lightNavigate=null,lightClose=null,gallerySearch='',galleryTier='all',galleryStatus='all',galleryEdition='all',galleryOrder='rank';let galleryDebug=localStorage.getItem('nai-card-debug')==='1',galleryCrop='all';let galleryColumns=Math.max(4,Math.min(10,Number(localStorage.getItem('nai-battle-gallery-columns'))||8));const gridObservers=new Set();const clearGrids=()=>{for(const observer of gridObservers)observer.disconnect();gridObservers.clear()};
    const videoIds=new Set((root.naiGetLibrary?.()?.media||[]).filter(m=>m.media_type==='video').map(m=>m.id));
    const isVideo=id=>videoIds.has(id);
    function previewUrl(id,size=512){if(isVideo(id)&&size===0)size=1200;return 'http://127.0.0.1:8765/api/media/'+encodeURIComponent(id)+(size===0?'/original':'/thumb?size='+size);}
    const sampled=(entry,limit=12)=>{const count=Math.min(limit,entry.images.length);return Array.from({length:count},(_,j)=>entry.images[count===1?0:Math.round(j*(entry.images.length-1)/(count-1))])};
    function tileSize(){return 0} // Every battle tile uses the stored original, never a thumbnail.
    const previewCache=new Map(),previewObjects=new Set(),decoded=new Map(),decoding=new Map();let preloadGeneration=0,preloadTimer=null;
    function sweepObjects(){const used=new Set([...wrap.querySelectorAll('img')].map(im=>im.src));for(const item of previewCache.values())if(item.objectUrl)used.add(item.objectUrl);for(const url of previewObjects)if(!used.has(url)){URL.revokeObjectURL(url);previewObjects.delete(url)}}
    function trimCache(){let bytes=0;for(const item of previewCache.values())bytes+=item.bytes||0;const visible=new Set([...wrap.querySelectorAll('img')].map(im=>im.src));for(const [url,item] of previewCache){if(previewCache.size<=80&&bytes<=128*1024*1024)break;if(item.done&&!visible.has(item.objectUrl)){previewCache.delete(url);decoded.delete(url);bytes-=item.bytes||0}}sweepObjects()}
    function warm(url,background=false){
      if(previewCache.has(url)){const item=previewCache.get(url);previewCache.delete(url);previewCache.set(url,item);return item.promise}
      // Keep encoded files only. Decoding every possible upcoming set would use
      // hundreds of megabytes unnecessarily; visible <img> elements decode them.
      const item={done:false,bytes:0,objectUrl:null,request:null,cancel:null};
      item.promise=new Promise((resolve,reject)=>{
        let settled=false;const finish=(error)=>{if(settled)return;settled=true;clearTimeout(timer);item.done=true;
          if(error){if(previewCache.get(url)===item)previewCache.delete(url);if(item.objectUrl){URL.revokeObjectURL(item.objectUrl);previewObjects.delete(item.objectUrl)}reject(error)}
          else{resolve(item.objectUrl);setTimeout(trimCache,0)}};
        const timer=setTimeout(()=>{item.request?.abort?.();finish(Error('Image timed out'))},120000);
        item.cancel=()=>{item.request?.abort?.();finish(Error('Closed'))};
        item.request=GM_xmlhttpRequest({method:'GET',url,responseType:'blob',timeout:120000,naiBackground:background,
          onload:r=>{if(settled||closed)return finish(Error('Closed'));if(r.status!==200)return finish(Error('Image unavailable'));item.bytes=r.response.size;item.objectUrl=URL.createObjectURL(r.response);previewObjects.add(item.objectUrl);finish()},
          onerror:()=>finish(Error('Could not load preview')),ontimeout:()=>finish(Error('Preview timed out')),onabort:()=>finish(Error('Preview cancelled'))});
      });
      previewCache.set(url,item);return item.promise;
    }
    async function decodePreview(url,background=false){
      const source=await warm(url,background);if(closed)return source;
      if(decoded.has(url)){const value=decoded.get(url);decoded.delete(url);decoded.set(url,value);return source;}
      if(decoding.has(url)){await decoding.get(url);return source;}
      const work=(async()=>{const im=new Image();im.decoding='async';im.src=source;try{await im.decode();if(closed)return;const bytes=im.naturalWidth*im.naturalHeight*4;if(bytes>128*1024*1024)return;decoded.set(url,{im,bytes});let total=0;for(const value of decoded.values())total+=value.bytes;for(const [key,value]of decoded){if(total<=128*1024*1024&&decoded.size<=24)break;decoded.delete(key);total-=value.bytes;}}catch{/* Visible image error/retry handling remains authoritative. */}})();
      decoding.set(url,work);try{await work}finally{decoding.delete(url)}return source;
    }
    function previewImage(im,id,size=512,retry=false){const base=previewUrl(id,size),key=base+(retry?(base.includes('?')?'&':'?')+'retry='+Date.now():'');im.dataset.previewKey=key;warm(key).then(url=>{if(!closed&&im.isConnected&&im.dataset.previewKey===key)im.src=url}).catch(()=>{if(!closed&&im.isConnected&&im.dataset.previewKey===key){im.alt='Image unavailable';im.onerror?.(new Event('error'))}})}
    function pairUrls(value){const pair=value.session?.pair,map=new Map(value.entries.map(e=>[e.id,e]));if(!pair)return[];return [...new Set([pair.left,pair.right].flatMap(id=>{const e=map.get(id);return e?sampled(e).map(i=>previewUrl(i,tileSize(e))):[]}))]}
    async function prepare(value){for(const e of value.entries)for(const id of e.video_ids||[])videoIds.add(id);if(view!=='battle'||!value.session?.available)return;const jobs=pairUrls(value);let cursor=0;const work=Promise.allSettled(Array.from({length:Math.min(4,jobs.length)},async()=>{while(cursor<jobs.length&&!closed){const url=jobs[cursor++];try{await decodePreview(url)}catch{}}}));let timer;await Promise.race([work,new Promise(resolve=>{timer=setTimeout(resolve,3500)})]);clearTimeout(timer);}
    function prefetch(){
      clearTimeout(preloadTimer);const generation=++preloadGeneration;
      if(closed||pending||view!=='battle'||!state?.session?.available)return;
      preloadTimer=setTimeout(()=>{const jobs=[...new Set((state.preload_entries||[]).flatMap(id=>{const e=entryMap.get(id);return e?sampled(e).map(i=>previewUrl(i,tileSize(e))):[]}))];let cursor=0,bytes=0;Array.from({length:3},async()=>{while(cursor<jobs.length&&bytes<64*1024*1024&&!closed&&!pending&&generation===preloadGeneration&&view==='battle'){const url=jobs[cursor++];try{await warm(url,true);bytes+=previewCache.get(url)?.bytes||0;if(generation===preloadGeneration&&!pending&&view==='battle'&&decoded.size<12)await decodePreview(url,true)}catch{}}});},120);
    }
    async function picture(im,id){
      im.dataset.mediaId=id;im.onload=lock;im.onerror=lock;im.alt='Loading image';im.removeAttribute('src');
      try{const url=await warm(previewUrl(id,0));if(!closed&&im.isConnected&&im.dataset.mediaId===id){im.src=url;im.alt='Battle image';}}
      catch(e){if(!closed&&im.isConnected&&im.dataset.mediaId===id)im.alt='Image unavailable — close and retry';}
    }
    function dismiss(){if(pending)return;clearTimeout(voteReceiptTimer);clearTimeout(seenTimer);seenQueue.clear();closed=true;serial++;preloadGeneration++;clearTimeout(preloadTimer);for(const item of previewCache.values())if(!item.done)item.cancel?.();previewCache.clear();decoded.clear();for(const url of previewObjects)URL.revokeObjectURL(url);previewObjects.clear();clearGrids();lightClose?.();wrap.remove();active=false;root.naiRefreshRankViews?.();previousFocus?.focus?.();}
    async function load(reset=true){
      const current=++serial;preloadGeneration++;clearTimeout(preloadTimer);pending=true;error.textContent='';lock();
      try{
        await root.naiFinishShortlists?.();
        if(closed||current!==serial)return;
        await root.naiCards.load(owner);if(closed||current!==serial)return;const value=await request('cards',{character_id:owner,kind:kind.value});if(closed||current!==serial)return;await prepare(value);if(closed||current!==serial)return;state=value;root.naiRankingsChanged?.(state);if(reset&&state.session){mode.value=state.session.mode;length.value=String(state.session.limit);if(kind.value==='sets')minimum.value=String(state.session.minimum);similar.checked=state.session.similar;category.value=state.session.category||'';}paint();}
      catch(e){error.textContent=e.message+' If this is your first battle, update and restart the companion.';}
      finally{if(current===serial){pending=false;lock();prefetch()}}
    }
    async function act(action,extra={}){
      if(pending||!state)return;preloadGeneration++;clearTimeout(preloadTimer);pending=true;error.textContent='';lock();
      try{const before=state;const next=await request(action,{character_id:owner,kind:kind.value,revision:state.revision,...extra});status.textContent=action==='vote'?'Preparing next matchup… Your choice is saved.':'Preparing matchup…';await prepare(next);state=next;root.naiRankingsChanged?.(state);lastResult='';if(action==='vote'&&extra.outcome!=='skip'){lastResult=['left','right'].map(side=>{const id=before.session.pair[side],old=before.entries.find(e=>e.id===id),now=state.entries.find(e=>e.id===id);const delta=now.rating-old.rating;return (side==='left'?'Left':'Right')+': '+Math.round(now.rating)+' MMR ('+(delta>=0?'+':'')+delta.toFixed(1)+')';}).join(' · ');const pairIds=new Set([before.session.pair.left,before.session.pair.right]),oldRatings=new Map(before.entries.map(e=>[e.id,e.rating]));const revised=state.entries.filter(e=>!pairIds.has(e.id)&&oldRatings.has(e.id)&&Math.abs(e.rating-oldRatings.get(e.id))>=.1).length;if(revised)lastResult+=' · '+revised+' other ratings refined from history';const oldAwards=new Set((before.trophies||[]).map(t=>t.id));const earned=(state.trophies||[]).filter(t=>!oldAwards.has(t.id));if(earned.length)lastResult+=' · Trophy earned: '+earned[0].title+(earned.length>1?' +'+(earned.length-1)+' more':'');}view='battle';if(state.session){mode.value=state.session.mode;length.value=String(state.session.limit);if(kind.value==='sets')minimum.value=String(state.session.minimum);similar.checked=state.session.similar;category.value=state.session.category||'';}paint();if(action==='vote'&&extra.outcome!=='skip')showVoteReceipt(extra.outcome);arena.focus({preventScroll:true});}
      catch(e){error.textContent=e.message+' Use Refresh to recover the saved state.';}
      finally{pending=false;for(const c of arena.querySelectorAll('[data-selected]'))delete c.dataset.selected;for(const n of arena.querySelectorAll('.naiVoteNotice'))n.remove();lock();prefetch()}
    }
    function vote(outcome){if(pending||light||!state?.session?.pair||!state.session.available||(outcome!=='skip'&&!ready()))return;clearTimeout(voteReceiptTimer);wrap.querySelector('.naiVoteReceipt')?.remove();if(outcome==='left'||outcome==='right'){const chosen=arena.querySelectorAll('.naiBattleCard')[outcome==='left'?0:1];if(chosen){chosen.dataset.selected='true';const notice=make('span','naiVoteNotice','✓ '+outcome.toUpperCase()+' SELECTED');notice.setAttribute('aria-hidden','true');chosen.querySelector('.naiTradingCard').append(notice);}}act('vote',{pair_id:state.session.pair.id,outcome});}
    function showVoteReceipt(outcome){clearTimeout(voteReceiptTimer);wrap.querySelector('.naiVoteReceipt')?.remove();const receipt=make('div','naiVoteReceipt',outcome==='tie'?'✓ Tie saved':'✓ '+(outcome==='left'?'Left':'Right')+' vote saved');receipt.setAttribute('role','status');wrap.append(receipt);voteReceiptTimer=setTimeout(()=>receipt.remove(),850);}
    function ready(){const images=[...arena.querySelectorAll('.naiBattlePhoto,.naiBattleSetImage')];return !arena.querySelector('[data-trio-ready="false"]')&&arena.querySelectorAll('.naiBattleCard').length===2&&images.length>=2&&images.every(im=>im.complete&&im.naturalWidth>0);}
    function lock(){
      // Marking arrivals seen is automatic. Disabling the search field drops
      // keyboard focus. Keep newly rendered cards locked during that write.
      const search=seenTokens&&board.querySelector('.naiGalleryTools input[type="search"]');
      for(const e of wrap.querySelectorAll('button,input,select'))e.disabled=pending&&e!==search;
      undo.disabled=pending||!state?.can_undo;skip.disabled=pending||!state?.session?.pair||!state.session.available;tie.disabled=skip.disabled||!ready();for(const b of wrap.querySelectorAll('.naiBattleChoose'))b.disabled=skip.disabled||!ready();for(const b of wrap.querySelectorAll('.naiFlagCrop'))b.refresh();
    }
    function removalButton(getId){const b=button('',async()=>{b.disabled=true;try{await root.naiToggleRemovalFlag(getId());b.refresh()}catch(e){error.textContent=e.message}finally{b.disabled=false}});b.className='naiBattleFlag';b.refresh=()=>{const flagged=!!root.naiGetLibrary?.()?.media?.find(m=>m.id===getId())?.flagged_for_removal;b.textContent=flagged?'Clear removal flag':'Flag for removal';b.setAttribute('aria-pressed',String(flagged))};b.refresh();return b}
    async function startSpecific(targetKind,action,extra){
      lightClose?.(false);if(targetKind!==kind.value){kind.value=targetKind;categories();state=null;view='battle';await load();}if(state)await act(action,extra);
    }
    function arrivalVisible(entries){
      if(galleryFeed!=='new')return;
      for(const item of entries){
        const e=entryMap.get(item.id);
        if(e?.arrival&&!e.arrival.seen&&seenTokens?.[e.id]!==e.arrival.token)seenQueue.set(e.id,e.arrival.token);
      }
      if(seenQueue.size&&!seenTimer&&!seenTokens)seenTimer=setTimeout(saveSeen,300);
    }
    async function saveSeen(){
      seenTimer=0;if(closed||!seenQueue.size)return;if(pending){seenTimer=setTimeout(saveSeen,300);return;}
      const tokens=Object.fromEntries([...seenQueue].slice(0,200));
      for(const id of Object.keys(tokens))seenQueue.delete(id);
      const gallery=board.querySelector('.naiBattleGallery');
      if(gallery)gallery.inert=true;
      seenTokens=tokens;pending=true;lock();
      const started=performance.now(),meter=make('progress'),elapsed=make('span');
      meter.setAttribute('aria-label','Marking arrivals viewed');
      elapsed.setAttribute('aria-hidden','true');
      let tick;
      const delay=setTimeout(()=>{
        const update=()=>{elapsed.textContent=' Marking arrivals viewed · '+Math.floor((performance.now()-started)/1000)+'s elapsed'};
        update();status.append(meter,elapsed);tick=setInterval(update,1000);
      },600);
      try{state=await request('seen',{character_id:owner,kind:kind.value,revision:state.revision,tokens});entryMap=new Map(state.entries.map(e=>[e.id,e]));root.naiRankingsChanged?.(state);arrivalsButton.textContent='New arrivals'+(state.new_count?' · '+state.new_count:'');}
      catch(e){error.textContent='Could not mark arrivals viewed. '+e.message;}
      finally{
        clearTimeout(delay);clearInterval(tick);meter.remove();elapsed.remove();
        if(gallery)gallery.inert=false;
        seenTokens=null;pending=false;lock();
        if(seenQueue.size&&!seenTimer)seenTimer=setTimeout(saveSeen,300);
      }
    }
    function openChallenge(entry,targetKind,rows,returnTo){
      lightClose?.(false);light=make('div','naiBattleLight');light.setAttribute('role','dialog');light.setAttribute('aria-label','Choose challenger');const panel=make('div','naiChallengePanel'),head=make('div','naiUnfoldHead'),search=make('input'),scroll=make('div','naiUnfoldScroll'),grid=make('div');search.type='search';search.placeholder='Find an opponent';search.setAttribute('aria-label','Find an opponent');scroll.append(grid);panel.append(head,make('p','naiRankMuted','Choose an opponent. Your result counts as one normal comparison.'),search,scroll);light.append(panel);wrap.append(light);
      const done=(restore=true)=>{virtual.disconnect();light.remove();light=null;lightNavigate=null;lightClose=null;if(restore)returnTo?.()};lightClose=done;
      head.append(make('h2','','Challenge a card'),button('Cancel',()=>done()));
      const virtual=root.naiCards.virtualGrid(scroll,grid,e=>{const b=button('',()=>{done(false);startSpecific(targetKind,'challenge',{entry_id:entry.id,opponent_id:e.id})},'naiUnfoldTile'),im=make('img');im.alt=e.name;b.append(im,make('small','',e.name),make('small','',e.tier+' · '+Math.round(e.rating)+' MMR'));queueMicrotask(()=>previewImage(im,e.preview_id||e.captain_id||e.images[0],512));return b;},{size:()=>190,height:w=>w*1.3+64});
      const draw=()=>virtual.setItems(rows.filter(e=>e.id!==entry.id&&!e.flagged_for_removal&&(!search.value||e.name.toLocaleLowerCase().includes(search.value.toLocaleLowerCase()))));search.oninput=draw;draw();search.focus();
    }
    function startCaptainPass(){
      if(pending||light||kind.value!=='sets'||!state)return;
      const ids=state.entries.filter(e=>!e.captain_id&&e.images.some(id=>!isVideo(id))).map(e=>e.id);
      if(!ids.length){captainMessage='Every set with a still image already has a captain.';paint();return;}
      openSet(state.entries.find(e=>e.id===ids[0]),null,{choose:true,run:{ids,index:0,assigned:new Set(),skipped:new Set()}});
    }
    function openSet(entry,collection=null,settings={}){
      if(light)return;light=make('div','naiBattleLight naiSetUnfold');light.setAttribute('role','dialog');light.setAttribute('aria-label','Unfolded set');const panel=make('div','naiSetUnfoldPanel'),head=make('div','naiUnfoldHead'),scroll=make('div','naiUnfoldScroll'),grid=make('div'),message=make('p','naiUnfoldMessage');message.setAttribute('role','status');let choosing=!!settings.choose,busy=false,changed=false;const run=settings.run;scroll.append(grid);panel.append(head,message,scroll);light.append(panel);wrap.append(light);
      for(const id of entry.video_ids||[])videoIds.add(id);
      const dispose=()=>{virtual.disconnect();light.remove();light=null;lightClose=null;lightNavigate=null;};
      const done=()=>{if(busy)return;dispose();if(run)captainMessage='Captain pass: '+run.assigned.size+' assigned · '+run.skipped.size+' skipped. Remaining sets are ready for your next pass.';if(run?.assigned.size)load(false);else if(changed||run)paint();(view==='board'?board:arena).focus({preventScroll:true});};lightClose=done;
      const move=(step,skip=false)=>{if(busy||!run)return;if(skip&&!entry.captain_id)run.skipped.add(entry.id);const index=run.index+step;if(index<0)return;if(index>=run.ids.length){done();return;}run.index=index;const next=state.entries.find(e=>e.id===run.ids[index]);if(!next){done();return;}dispose();openSet(next,null,{choose:true,run});};
      function setBusy(value){busy=value;for(const b of panel.querySelectorAll('button,select'))b.disabled=value||(choosing&&b.classList.contains('naiUnfoldTile')&&(b.dataset.video==='true'||!b.querySelector('img')?.naturalWidth));back.disabled=value||!run||run.index===0;}
      async function saveCaptain(mid){
        if(busy)return;setBusy(true);message.textContent='Saving captain…';
        try{
          const current=root.naiCards.cache.get(owner)||await root.naiCards.load(owner),saved=await root.naiOutfitRequest('/api/collection/captain',{character_id:owner,revision:current.collection.revision,set_id:entry.id,media_id:mid});root.naiCards.cache.set(owner,saved);changed=true;
          // The saved collection is authoritative. Defer the expensive rankings refresh until the pass ends.
          if(run&&mid){entry.captain_id=mid;entry.preview_id=mid;run.assigned.add(entry.id);run.skipped.delete(entry.id);setBusy(false);move(1);return;}
          const fresh=await request('cards',{character_id:owner,kind:'sets'});state=fresh;entry=state.entries.find(e=>e.id===entry.id);root.naiRankingsChanged?.(state);choosing=false;setBusy(false);draw();
        }catch(e){try{await root.naiCards.load(owner)}catch{}setBusy(false);message.textContent=e.message+' Your selection did not advance. Try again.';}
      }
      const captain=button('Choose captain',()=>{if(!busy){choosing=!choosing;draw()}}),clear=button('Clear captain',()=>saveCaptain(null)),showCard=button('View set card',()=>{if(busy)return;dispose();if(changed)paint();openLight(entry,Math.max(0,entry.images.indexOf(entry.preview_id)),collection,'sets',state.entries,{returnTo:()=>openSet(entry,collection)})}),back=button('← Back',()=>move(-1)),skipCaptain=button('Skip set →',()=>move(1,true));
      head.append(make('h2','',entry.name));
      if(run){const progress=make('div','naiCaptainProgress'),meter=make('progress');meter.max=run.ids.length;meter.value=run.assigned.size;progress.append(make('span','',(run.index+1)+' / '+run.ids.length+' sets · '+run.assigned.size+' assigned'),meter);head.append(progress,back,skipCaptain,button('Finish captain pass',done));lightNavigate=step=>move(step,step>0);}
      else head.append(captain,clear,showCard,button('Focus comparisons',()=>{if(busy)return;done();startSpecific('sets','place',{entry_id:entry.id})}),button('Challenge…',()=>{if(busy)return;done();openChallenge(entry,'sets',state.entries,()=>openSet(entry,collection))}),button('Close set',done));
      const virtual=root.naiCards.virtualGrid(scroll,grid,item=>{
        const video=isVideo(item.id),b=button('',async event=>{
          if(busy)return;if(choosing){if(event.detail>1||!im.naturalWidth)return;if(video){message.textContent='Choose a still image as captain.';return;}await saveCaptain(item.id);return;}
          setBusy(true);message.textContent='Opening card…';try{const images=await request('summary',{character_id:owner,kind:'images'}),found=images.entries.find(e=>e.id===item.id||multiFace(e)&&e.images.includes(item.id));setBusy(false);dispose();if(changed)paint();if(found)openLight(found,found.images.indexOf(item.id),images.entries,'images',images.entries,{returnTo:()=>openSet(entry,collection)});else openLight({id:item.id,name:root.naiGetLibrary?.()?.media?.find(m=>m.id===item.id)?.original_name||(video?'Set video':'Set image'),images:[item.id],count:1,tier:'Unranked',provisional:true,played:0,rating:1200,rating_status:'Set only',titles:[]},0,null,'sets',[],{returnTo:()=>openSet(entry,collection),battleEntry:entry,setOnly:true});}catch(e){setBusy(false);message.textContent=e.message;}
        },'naiUnfoldTile'),im=make('img');b.dataset.captain=String(item.id===entry.captain_id);b.dataset.video=String(video);b.dataset.mediaId=item.id;im.alt=video?'Video thumbnail':'Set image';b.disabled=choosing;im.onload=()=>{if(b.isConnected)b.disabled=busy||(choosing&&video)};im.onerror=()=>{if(!b.isConnected)return;b.disabled=choosing;message.textContent='A thumbnail failed to load. Skip this set and return to retry.';};b.setAttribute('aria-label',(choosing?(video?'Video — cannot be captain':run?'Choose captain and advance':'Choose as captain'):video?'View video thumbnail':'View image')+(item.id===entry.captain_id?' — current captain':''));b.append(im);const crest=make('span','naiCaptainCrest','C');crest.setAttribute('aria-hidden','true');b.append(crest);b.onkeydown=e=>{if(e.repeat&&(e.key==='Enter'||e.key===' '))e.preventDefault();};if(video)b.append(make('span','naiMediaVideoMark','VIDEO'));queueMicrotask(()=>previewImage(im,item.id,1200));return b;
      },{gap:4,layout:({width,height,count,gap})=>{const rows=count===1?1:2,ch=Math.max(1,(height-gap*(rows-1))/rows),targetWidth=Math.max(96,(ch-6)*2/3+6),cols=Math.max(1,Math.min(Math.ceil(count/rows),Math.floor((width+gap)/(targetWidth+gap))));return {cols,width:(width-gap*(cols-1))/cols,rowHeight:ch+gap};}});
      function draw(){light.dataset.choosing=String(choosing);captain.textContent=choosing?'Cancel captain selection':'Choose captain';clear.hidden=!entry.captain_id;back.disabled=!run||run.index===0;message.textContent='';virtual.setItems(entry.images.map(id=>({id})));}draw();(run?skipCaptain:captain).focus();
      if(run){const next=state.entries.find(e=>e.id===run.ids[run.index+1]);for(const id of (next?.images||[]).slice(0,4))warm(previewUrl(id,1200),true).catch(()=>{});}
      light.onclick=e=>{if(!e.target.closest('button,input,select,a,img,progress'))done()};
    }
    const multiFace = entry => !!entry.duo_side || Number.isInteger(entry.trio_face);
    const nextFace = (entry, index) => (index + 1) % entry.images.length;
    function cardFace(entry, index) {
      if (entry.duo_side) return {...entry, duo_side:index ? 'back' : 'front'};
      if (Number.isInteger(entry.trio_face)) return {...entry, trio_face:index};
      return entry;
    }
    function flipLabel(entry, index) {
      if (entry.duo_side) return index ? 'Flip to front' : 'Flip to back';
      return 'Flip to ' + ['A♣','2♥','3♠'][nextFace(entry, index)];
    }
    function renderTrio(card, face, rows, showRating, photo) {
      if (face.trio_face == null) return;
      const index = face.trio_face;
      const canvas = make('canvas','naiTrioCanvas');
      canvas.width = 1050;
      canvas.height = 1500;
      const overall = showRating ? root.naiCards.ovr(face, rows) : null;
      const characterName = root.naiGetLibrary()?.characters.find(character => character.id === owner)?.name;
      const number = root.naiCards.positionLabel(face, showRating);
      canvas.setAttribute('aria-label', [characterName, face.name, number, ['A♣','2♥','3♠'][index],
        overall == null ? '' : overall + ' OVR'].filter(Boolean).join(' · '));
      card.dataset.trioFace = String(index);
      card.dataset.trioReady = 'false';
      card.append(canvas);
      const draw = async () => {
        try {
          await root.naiDrawTrioFace(canvas, {...face, media_ids:face.images}, index, photo, overall, characterName, number);
          card.dataset.trioReady = 'true';
        } catch (failure) {
          error.textContent = 'Trio preview unavailable. ' + failure.message;
        }
        if (!closed && card.isConnected) lock();
      };
      if (photo.complete && photo.naturalWidth) draw();
      else photo.addEventListener('load',draw,{once:true});
    }
    function openLight(entry,index=0,collection=null,contextKind=kind.value,rows=state.entries,options={}){
      if(light)return;light=make('div','naiBattleLight');light.setAttribute('role','dialog');light.setAttribute('aria-label','Expanded card');const stage=make('div','naiCardLightStage'),nav=make('div','naiBattleBrowse'),label=make('span');let collectionIndex=collection?collection.findIndex(e=>e.id===entry.id):0,historySerial=0,titleChanged=false;
      const fit=()=>{const card=stage.firstElementChild;if(!card)return;const ratio=root.naiCards.photoCardRatio,width=Math.min(stage.clientWidth,stage.clientHeight*ratio);card.style.width=width+'px';card.style.height=width/ratio+'px';},sizing=new ResizeObserver(fit);sizing.observe(stage);
      const flag=removalButton(()=>entry.images[index]);
      function turnPhoto(focusCard=false){
        index=nextFace(entry,index);
        show();
        if(focusCard)stage.querySelector('.naiExpandedCard').focus({preventScroll:true});
      }
      const alternatives = make('aside','naiAlternatives');
      alternatives.setAttribute('aria-label','Main shortlist');
      let switching = false;
      function showAlternatives() {
        const groups = contextKind === 'images' && !options.setOnly && !multiFace(entry) && entry.alternatives;
        light.classList.toggle('naiHasPicks', !!groups?.length);
        alternatives.hidden = !groups?.length;
        alternatives.replaceChildren();
        if (!groups?.length) return;
        const heading = make('h3','','Main shortlist');
        const select = make('select');
        select.setAttribute('aria-label','Shortlist Set');
        for (const group of groups) select.append(new Option(group.name,group.id));
        const strip = make('div','naiAltStrip');
        const preview = make('img','naiPickPreview');
        const status = make('output');
        const confirm = button('Switch Main photo', switchPhoto, 'naiConfirmSwitch');
        let chosen, operation;
        function choose(photo, control) {
          if (switching) return;
          chosen = photo;
          operation = crypto.randomUUID().replaceAll('-','');
          for (const other of strip.children) other.setAttribute('aria-pressed',String(control === other));
          picture(preview,photo.id);
          status.textContent = photo.reserved ? 'Already on a Duo or Trio. Choose another photo.' :
            'Switching keeps the ranking, favorites, categories and card editions. The current photo returns here as Switched.';
          confirm.hidden = photo.reserved;
        }
        function displaySet() {
          const group = groups[select.selectedIndex];
          strip.replaceChildren();
          for (const [i, photo] of group.photos.entries()) {
            const control = button('',()=>choose(photo, control));
            const name = photo.reserved ? 'Duo / Trio' : photo.switched ? 'Switched' : 'Pick ' + (i+1);
            const img = make('img');
            img.alt = '';
            img.loading = 'lazy';
            img.src = root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(photo.id)+'/thumb?size=256',location.href));
            control.append(img,make('span','',name));
            control.dataset.photoId = photo.id;
            strip.append(control);
          }
          const first = Math.max(0,group.photos.findIndex(p=>!p.reserved));
          choose(group.photos[first],strip.children[first]);
        }
        async function switchPhoto() {
          if (switching || pending || chosen.reserved) return;
          if (!preview.complete || !preview.naturalWidth || preview.dataset.mediaId !== chosen.id) {
            status.textContent = 'Wait for the selected original to load before switching.';
            return;
          }
          switching = true;
          const target = chosen.id;
          const panel = light;
          panel.inert = true;
          status.textContent = 'Switching Main photo…';
          let saved = false;
          try {
            await request('switch-main',{character_id:owner, set_id:select.value, slot_id:entry.slot_id,
              from_id:entry.id, to_id:target,
              revision:kind.value === 'images' ? state.revision : entry.board_revision,
              switch_revision:entry.switch_revision, operation_id:operation});
            saved = true;
            await root.naiReloadLibrary();
            await load(false);
            const images = kind.value === 'images' ? state : await request('summary',{character_id:owner,kind:'images'});
            const replacement = images.entries.find(row=>row.id === target && row.slot_id === entry.slot_id);
            if (!replacement) throw Error('Refresh Battles to see the current photo.');
            switching = false;
            done(false);
            openLight(replacement,0,images.entries,'images',images.entries,{returnTo:options.returnTo});
          } catch (err) {
            status.textContent = (saved ? 'Switch saved. ' : '') + err.message;
          } finally {
            panel.inert = false;
            switching = false;
          }
        }
        alternatives.append(heading,groups.length > 1 ? select : make('strong','',groups[0].name),strip,preview,status,confirm);
        select.onchange = displaySet;
        displaySet();
      }
      const flipSide=button('',()=>turnPhoto());
      const info=button('Info');
      const show=()=>{
        const im=make('img'),generation=++historySerial;index=(index+entry.images.length)%entry.images.length;flipSide.hidden=!multiFace(entry);editEdition.hidden=multiFace(entry);flipSide.textContent=flipLabel(entry,index);label.textContent=(entry.position?'#'+entry.position+' · ':'')+entry.name+' · '+(index+1)+' / '+entry.images.length;
        const showRank=view==='board'||showRating.checked,flipper=make('div','naiFlipCard'),front=root.naiCards.lightCard(cardFace(entry,index),rows,owner,im,showRank,entry.images[index]),back=root.naiCards.backShell(showRank?entry:{tier:'Unranked'},owner),body=make('div','naiCardBackBody');flipper.dataset.flipped=String(!!options.flipped);options.flipped=false;
        renderTrio(front,cardFace(entry,index),rows,showRank,im);
        front.tabIndex=0;front.setAttribute('role','button');front.setAttribute('aria-label',multiFace(entry)?flipLabel(entry,index)+' photo':'Show card details');back.tabIndex=-1;back.setAttribute('aria-label','Card info. Return to photo');
        body.append(root.naiCards.archiveEmblem(owner),make('div','naiCardBackKicker','COLLECTION ARCHIVE'),make('h2','',entry.name),make('p','',options.setOnly?'Set-only image · not eligible for individual battles':!showRank?'Ratings hidden for this matchup':entry.tier+' · '+Math.round(entry.rating)+' MMR · '+entry.rating_status));
        const stats=make('div','naiCardBackStats');for(const [key,title]of [['wins','Wins'],['losses','Losses'],['ties','Ties']]){const box=make('div');box.append(make('strong','',String(entry[key]||0)),make('small','',title));stats.append(box)}if(!options.setOnly&&showRank)body.append(stats,make('p','',`${entry.played||0} comparisons · ${entry.opponent_count||0} distinct opponents`));
        if(showRank&&entry.best_recorded)body.append(make('p','',`Best recorded: #${entry.best_recorded.position||'—'} · ${Math.round(entry.best_recorded.rating)} MMR`));
        if(contextKind==='images')body.append(make('p','naiCardSetMembership',entry.sets?.length?'In sets: '+entry.sets.map(g=>g.name).join(', '):'Not in a set'));if(entry.owned_editions?.length)body.append(make('p','naiCardOwnedTraits','Edition traits: '+root.naiCards.editionNamesFor(owner).filter(([id])=>entry.owned_editions.includes(id)).map(([,name])=>name).join(', ')));
        const graph=make('div','naiBackHistory');body.append(graph);let loaded=false;
        async function history(){if(loaded||options.setOnly||!showRank)return;loaded=true;graph.textContent='Loading rating path…';try{const result=await request('history',{character_id:owner,kind:contextKind,entry_id:entry.id});if(generation!==historySerial||!flipper.isConnected)return;graph.replaceChildren();const points=result.points||[];if(points.length<2){graph.textContent='More comparisons will build a rating path.';return;}const sample=points.length<=60?points:Array.from({length:60},(_,i)=>points[Math.round(i*(points.length-1)/59)]),values=sample.map(p=>p[2]),lo=Math.min(...values)-10,hi=Math.max(...values)+10,ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),line=document.createElementNS(ns,'polyline');svg.classList.add('naiMiniHistory');svg.setAttribute('viewBox','0 0 400 95');svg.setAttribute('role','img');svg.setAttribute('aria-label','MMR history');line.setAttribute('points',values.map((v,i)=>(10+i*380/(values.length-1))+','+(85-(v-lo)/(hi-lo)*75)).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','var(--metal-mid)');line.setAttribute('stroke-width','3');svg.append(line);graph.append(svg);}catch(e){graph.textContent='History unavailable. '+e.message;}}
        const honors=make('div','naiBackHonors'),utilities=make('details','naiCardUtilities');utilities.append(make('summary','','Card customization'));for(const title of showRank?entry.titles||[]:[]){const block=make('div','naiBackTitle');block.append(make('strong','',title.name),make('p','',title.detail));honors.append(block)}body.append(honors);
        if(showRank&&!options.setOnly){const advanced=make('details','naiTitleCorrections');advanced.append(make('summary','','Advanced · Title corrections'),make('p','','Restore a missed title or suppress an incorrect one. This does not change MMR, battle history or set captain assignments.'));const selections={};for(const [id,name]of [['former_number_one','Former #1']]){const field=make('label','',name),select=make('select');select.setAttribute('aria-label',name+' correction');for(const [value,text]of [['auto','Automatic'],['grant','Grant title'],['suppress','Suppress title']]){const option=make('option','',text);option.value=value;select.append(option)}select.value=entry.title_overrides?.[id]||'auto';selections[id]=select;field.append(select);advanced.append(field);}const result=make('p'),save=button('Save title corrections',async()=>{save.disabled=true;result.textContent='Saving…';try{const current=await root.naiCards.load(owner),saved=await root.naiOutfitRequest('/api/collection/title-correction',{character_id:owner,revision:current.collection.revision,kind:contextKind,entry_id:entry.id,overrides:Object.fromEntries(Object.entries(selections).map(([id,select])=>[id,select.value]))});root.naiCards.cache.set(owner,saved);const board=await request('summary',{character_id:owner,kind:contextKind}),updated=board.entries.find(e=>e.id===entry.id);Object.assign(entry,updated);root.naiRankingsChanged?.(board);titleChanged=true;options.flipped=true;show();}catch(e){result.textContent=e.message;save.disabled=false;}});advanced.append(save,result);utilities.append(advanced);}
        if(showRank&&!options.setOnly&&!multiFace(entry))utilities.append(button('Edit edition traits',()=>root.naiCards.editEdition(entry,owner,contextKind,()=>{titleChanged=true;options.flipped=true;show();})));
        if(utilities.children.length>1)body.append(utilities);back.append(body);flipper.append(front,back);stage.replaceChildren(flipper);
        function showInfo(open){
          flipper.dataset.flipped=String(open);
          info.setAttribute('aria-pressed',String(open));
          front.inert=open;back.inert=!open;
          front.tabIndex=open?-1:0;back.tabIndex=open?0:-1;
          hint.textContent=open?'Click to return to the photo':multiFace(entry)?'Click card to flip':'Click card for info';
          if(open)history();
        }
        function activateFace(){
          if(!front.inert&&multiFace(entry)){turnPhoto(true);return;}
          showInfo(!front.inert);
          (front.inert?back:front).focus({preventScroll:true});
        }
        info.onclick=()=>showInfo(!front.inert);
        const controls='button,select,input,a,label,summary,details,textarea';
        flipper.onclick=e=>{if(!e.target.closest(controls))activateFace()};
        flipper.onkeydown=e=>{
          if((e.key==='Enter'||e.key===' ')&&!e.target.closest(controls)){
            e.preventDefault();e.stopPropagation();if(!e.repeat)activateFace();
          }
        };
        showAlternatives();
        showInfo(flipper.dataset.flipped==='true');fit();picture(im,entry.images[index]);if(isVideo(entry.images[index]))front.querySelector('.naiCardPhotoWindow').append(make('span','naiMediaVideoMark','VIDEO'));if(contextKind==='sets'&&!options.setOnly&&!entry.captain_id){const warning=make('span','naiMissingCaptain');warning.append(make('b','','⚠'),make('small','','Choose a captain'));front.querySelector('.naiCardPhotoWindow').append(warning);}flag.refresh();cropFlag?.refresh();
      };
      const adjacent=step=>{collectionIndex=(collectionIndex+step+collection.length)%collection.length;entry=collection[collectionIndex];index=0;show()};
      const done=(restore=true)=>{if(switching)return;historySerial++;sizing.disconnect();light.remove();light=null;lightNavigate=null;lightClose=null;if(titleChanged&&kind.value===contextKind)paint();if(restore&&options.returnTo)options.returnTo();else (view==='board'?board:arena).focus({preventScroll:true})};lightClose=done;
      lightNavigate=step=>{if(switching)return;if(collection&&contextKind==='images')adjacent(step);else{index+=step;show()}};
      const header=make('div','naiLightHeader'),browseGroup=make('div','naiLightToolsGroup'),compareGroup=make('div','naiLightToolsGroup'),editGroup=make('div','naiLightToolsGroup');header.append(label);browseGroup.append(info,flipSide,button('←',()=>lightNavigate(-1)),button('→',()=>lightNavigate(1)));nav.append(browseGroup,compareGroup,editGroup);
      const battleEntry=()=>options.battleEntry||entry;
      compareGroup.append(button('Focus comparisons',()=>{const target=battleEntry();done(false);startSpecific(contextKind,'place',{entry_id:target.id})}),button('Challenge…',()=>{const target=battleEntry();done(false);openChallenge(target,contextKind,options.setOnly?state.entries:rows,()=>openLight(entry,index,collection,contextKind,rows,options))}));
      const editEdition=button('Edit edition',()=>root.naiCards.editEdition(entry,owner,contextKind,()=>{titleChanged=true;show();}));
      if(!options.setOnly)editGroup.append(editEdition);
      if(!options.setOnly)editGroup.append(button('Rating history',()=>root.naiRankHistory?.(owner,contextKind,entry.id)));
      if(contextKind==='images'&&!options.setOnly&&entry.trio_face==null)editGroup.append(button('Position card',()=>root.naiCards.adjust(owner,entry.images[index],'image:'+entry.images[index],()=>{titleChanged=true;show()},{entry:cardFace(entry,index),rows,show:view==='board'||showRating.checked})));
      const cropFlag=contextKind==='images'&&!options.setOnly?root.naiCards.cropReviewFlag?.(owner,()=>entry.images[index],message=>error.textContent=message,()=>!pending&&!entry.flagged_for_removal):null;
      if(cropFlag)editGroup.append(cropFlag);
      editGroup.append(flag,button('Close image',()=>done()));const hint=make('span','naiCardFlipHint');light.append(header,stage,alternatives,hint,nav);light.onclick=e=>{if(e.target===light||e.target===stage)done()};wrap.append(light);show();nav.querySelector('button')?.focus();
    }
    function card(entry,side,index=0){
      const mid=entry.images[index],face=cardFace(entry,index);
      const c=make('article','naiBattleCard');c.dataset.entryId=entry.id;
      const h=make('h3'),name=make('span','',kind.value==='sets'?entry.name:(side==='left'?'LEFT IMAGE':'RIGHT IMAGE'));h.append(name);h.title=entry.name;
      if(showRating.checked){const rating=make('span','naiBattleMmr');rating.title=(entry.rating_status||'Provisional')+' · '+entry.played+' comparisons · '+(entry.opponent_count||0)+' different opponents · model uncertainty ±'+Math.round(2*(entry.rd||350))+' MMR (estimate, not a guarantee)';rating.append(make('span','',Math.round(entry.rating)+' MMR'),make('small','',entry.rating_status||'Provisional'));rating.setAttribute('role','button');rating.tabIndex=0;rating.style.cursor='pointer';rating.onclick=()=>root.naiRankHistory?.(owner,kind.value,entry.id);rating.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();rating.click()}};h.append(rating)}
      c.append(h);
      if(kind.value==='sets'){
        const mosaic=make('div','naiBattleMosaic'),images=[],message=make('span','naiBattleGridMessage');mosaic.setAttribute('role','button');mosaic.setAttribute('aria-label','Choose '+(side==='left'?'left':'right')+' set');mosaic.tabIndex=0;mosaic.onclick=()=>vote(side);mosaic.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();if(!e.repeat)vote(side)}};
        const count=Math.min(12,entry.images.length),ids=Array.from({length:count},(_,j)=>entry.images[count===1?0:Math.round(j*(entry.images.length-1)/(count-1))]);
        let layoutFrame=0,lastGrid='';const scheduleLayout=()=>{if(!layoutFrame)layoutFrame=requestAnimationFrame(()=>{layoutFrame=0;layout()})};
        function layout(){if(!mosaic.isConnected)return;const w=mosaic.clientWidth,h=mosaic.clientHeight;if(!w||!h)return;let best=null;
          for(let columns=1;columns<=count;columns++){const rows=Math.ceil(count/columns),cw=(w-5*(columns-1))/columns,ch=(h-5*(rows-1))/rows;let area=0;for(const im of images){const ratio=im.naturalWidth&&im.naturalHeight?im.naturalWidth/im.naturalHeight:2/3;const iw=Math.min(cw,ch*ratio);area+=iw*iw/ratio}const value=area*(1-.025*(columns*rows-count)/count)-Math.abs(columns-rows)*.001;
            if(!best||value>best.value)best={columns,rows,value};}
          const key=best.columns+':'+best.rows;if(key===lastGrid)return;lastGrid=key;
          mosaic.style.gridTemplateColumns='repeat('+best.columns+',minmax(0,1fr))';mosaic.style.gridTemplateRows='repeat('+best.rows+',minmax(0,1fr))';
        }
        for(const [index,id] of ids.entries()){const im=make('img','naiBattleSetImage');im.dataset.mediaId=id;im.alt='Set image '+(index+1);im.onload=()=>{scheduleLayout();lock()};im.onerror=()=>{message.textContent='An image failed to load. Retry or skip this matchup.';lock()};images.push(im);const cell=make('div','naiBattleSetCell');cell.append(im);if(isVideo(id)){im.alt='Video thumbnail '+(index+1);cell.append(make('span','naiMediaVideoMark','VIDEO'));}mosaic.append(cell);previewImage(im,id,tileSize(entry))}
        c.append(mosaic);const observer=new ResizeObserver(scheduleLayout);observer.observe(mosaic);gridObservers.add({disconnect(){observer.disconnect();cancelAnimationFrame(layoutFrame)}});
        const meta=make('div','naiBattleSetMeta');meta.append(make('span','',count<entry.images.length?count+' of '+entry.images.length+' items · Browse full set to see all':entry.images.length+' items'),message);const retry=button('Retry images',()=>{message.textContent='';for(const im of images)if(!im.naturalWidth)previewImage(im,im.dataset.mediaId,tileSize(entry),true)});retry.className='naiBattleRetry';meta.append(retry);c.append(meta);
      }else{const im=make('img','naiBattlePhoto');im.onclick=()=>vote(side);c.append(im);im.dataset.mediaId=mid;im.onload=lock;im.onerror=()=>{im.alt='Image unavailable — skip or refresh this matchup';lock()};previewImage(im,mid,tileSize(entry))}
      const footer=make('div','naiBattleFooter');
      footer.append(button(side==='left'?'Choose left [←]':'Choose right [→]',()=>vote(side),'naiBattlePrimary naiBattleChoose'));
      if(multiFace(entry))footer.append(button(flipLabel(entry,index),()=>{
        sizing.disconnect();gridObservers.delete(sizing);
        const next=card(entry,side,nextFace(entry,index));
        c.replaceWith(next);lock();next.querySelector('.naiDuoFlip').focus({preventScroll:true});
      },'naiDuoFlip'));
      footer.append(button(kind.value==='sets'?'Browse full set ⛶':'View full image',()=>kind.value==='sets'?openSet(entry):openLight(entry,index)),button('Focus comparisons',()=>act('place',{entry_id:entry.id})));
      if(kind.value==='images')footer.append(removalButton(()=>mid));
      if(kind.value==='images'&&entry.trio_face==null)footer.append(button('Position card',()=>root.naiCards.adjust(owner,mid,'image:'+mid,paint,{entry:face,rows:state.entries,show:showRating.checked})));
      if(kind.value==='images'&&!entry.flagged_for_removal){
        const cropFlag=root.naiCards.cropReviewFlag?.(owner,()=>mid,message=>error.textContent=message,()=>!pending);
        if(cropFlag)footer.append(cropFlag);
      }
      c.append(footer);root.naiCards.battle(c,face,state.entries,owner,showRating.checked);
      const photo=c.querySelector('.naiBattlePhoto');if(photo){root.naiCards.frameImage(photo,owner,'image:'+mid);renderTrio(c.querySelector('.naiTradingCard'),face,state.entries,showRating.checked,photo);}
      const stage=c.querySelector('.naiCardStage'),sizing=new ResizeObserver(()=>root.naiCards.fitBattle(stage,kind.value==='sets'));
      sizing.observe(stage);gridObservers.add(sizing);return c;
    }
    function paint(){
      if(!state)return;
      entryMap=new Map(state.entries.map(e=>[e.id,e]));minLabel.hidden=sizeLabel.hidden=kind.value!=='sets';
      note.textContent=kind.value==='images'?'Main images, saved Duos and Trios · Click an image or press ← / → to choose. T = tie. S = skip.':'Choose a favorite set · Click its grid or press ← / →. Up to 12 items per grid, including marked video thumbnails; browse the full set to see every item.';
      wrap.dataset.view=view;const session=state.session,pair=session?.pair;arena.dataset.matchup=String(!!(pair&&session.available));
      const eligibleCount=state.scope_count??state.entries.length;
      status.textContent=eligibleCount+' eligible '+(kind.value==='sets'?'sets':'images')+' · '+(state.unfinished_count??0)+' unfinished placements · '+state.votes+' saved votes'+(session?(session.limit?' · Session '+session.done+' / '+session.limit:' · Continuous · '+session.done+' comparisons'):'')+(session&&session.limit>0&&session.done===session.limit?' · Session complete!':'')+(session?.target_id?' · Focusing '+(entryMap.get(session.target_id)?.name||'selected entry')+' · '+session.done+'/10':pair?.reason?' · '+pair.reason:'')+(lastResult?' · Last vote: '+lastResult:'');
      arrivalsButton.textContent='New arrivals'+(state.new_count?' · '+state.new_count:'');placementsButton.textContent='Needs placement · '+(state.unfinished_count||0);stopFocus.hidden=!session?.target_id;start.textContent=session?'Apply settings / restart':'Start battles';boardButton.textContent=view==='board'&&galleryOrder==='rank'&&galleryFeed==='all'?'Back to battles':'Leaderboard';
      trophiesButton.textContent=view==='trophies'?'Back to battles':'Trophy Cabinet';
      arena.hidden=view!=='battle';board.hidden=view==='battle';actions.hidden=view!=='battle'||!pair||!session.available;
      const boardScroll=board.scrollTop;clearGrids();arena.replaceChildren();board.replaceChildren();preloadGeneration++;clearTimeout(preloadTimer);
      if(view==='battle'){
        if(pair&&session.available){const a=entryMap.get(pair.left),b=entryMap.get(pair.right);arena.append(card(a,'left'),card(b,'right'));}
        else{
          arena.style.display='block';const text=session?.mode==='placements'&&!pair?(state.unfinished_count?'No compatible opponents available. Try a broader category or size setting.':'All eligible entries here have completed placement. New images will appear here when added.'):session&&session.limit>0&&session.done===session.limit?'Session complete. Every choice is saved. Open the leaderboard to see your favorites.':pair?'An opponent is no longer eligible. Start a new session.':'Choose your settings and start battles. Your rankings stay saved when you close this screen.';arena.append(make('p','naiBattleEmpty',text));
          if(session&&session.limit>0&&session.done===session.limit){const rising=state.entries.filter(e=>e.round_change>0).sort((a,b)=>b.round_change-a.round_change).slice(0,3);for(const e of rising)arena.append(make('p','naiBattleNote',e.name+' · +'+e.round_change.toFixed(1)+' MMR this round'));}
        }
        if(pair&&session.available)arena.style.display='';
      }else if(view==='trophies'){
        board.append(ranks.cabinet([state],id=>openLight({name:'Trophy image',images:[id]})));
      }else{
        renderGallery();requestAnimationFrame(()=>{if(!closed&&view==='board')board.scrollTop=boardScroll;});
      }

      sweepObjects();lock();prefetch();
    }
    function renderGallery(){
      board.tabIndex=-1;
      const heading=make('div','naiGalleryHead'),copy=make('div');copy.append(make('div','naiEyebrow','YOUR FAVORITES, RANKED'),make('h2','',galleryFeed==='new'?'New arrivals':galleryFeed==='placement'?'Needs placement':kind.value==='sets'?'Set leaderboard':'Image leaderboard'),make('p','naiRankMuted',state.ranked_count+' placed · '+state.entries.length+' eligible · rankings stay within this person'));
      heading.append(copy);if(galleryFeed==='placement')heading.append(button('Start placements',()=>act('start',{mode:'placements',category:'',limit:0,minimum:1,similar:false}),'naiBattlePrimary'));board.append(heading);if(kind.value==='sets'){const missing=state.entries.filter(e=>!e.captain_id&&e.images.some(id=>!isVideo(id))).length;heading.append(button('Assign missing captains'+(missing?' · '+missing:''),startCaptainPass,'naiCaptainFast'));if(captainMessage)board.append(make('p','naiCaptainNotice',captainMessage));}if(galleryFeed==='new'||galleryFeed==='placement'){const summary=make('div','naiArrivalSummary');summary.append(make('strong','',String(galleryFeed==='new'?state.new_count||0:state.unfinished_count||0)),make('span','',galleryFeed==='new'?'Unseen arrivals · inspect your newest cards, then place your favorites.':'Cards awaiting placement · build their rankings through comparisons.'));board.append(summary);}
      const legend=make('div','naiRankLegend');for(const tier of ['Bronze','Silver','Gold','Platinum','Diamond','Master','Grandmaster'])legend.append(ranks.badge(tier));board.append(legend);const editionsBar=make('div','naiEditionGalleryLink');editionsBar.append(button('Special edition frames',()=>root.naiCards.openEditionGallery()));const editionToggle=make('label'),editionCheck=make('input');editionCheck.type='checkbox';editionCheck.checked=galleryDebug||root.naiCards.editionsVisible();editionCheck.disabled=galleryDebug;editionCheck.setAttribute('aria-label','Show special edition frames');editionCheck.onchange=()=>{root.naiCards.setEditionsVisible(editionCheck.checked);paint()};editionToggle.append(editionCheck,document.createTextNode('Show special edition frames'));editionToggle.style.marginLeft='14px';editionsBar.append(editionToggle);const debugLabel=make('label','naiDebugToggle'),debugCheck=make('input');debugCheck.type='checkbox';debugCheck.checked=galleryDebug;debugCheck.setAttribute('aria-label','Debug mode');debugCheck.onchange=()=>{galleryDebug=debugCheck.checked;localStorage.setItem('nai-card-debug',galleryDebug?'1':'0');paint()};debugLabel.append(debugCheck,document.createTextNode('Debug mode'));editionsBar.append(debugLabel);board.append(editionsBar);if(galleryDebug)board.append(make('p','naiDebugHelp','Red outlines show photo edges. Use the Crop filter to find unchecked automatic crops.'));
      if(kind.value==='images')editionsBar.prepend(button('Review card crops',()=>root.naiCards.reviewCrops(owner,paint)));
      const toolbar=make('div','naiGalleryTools'),search=make('input');search.type='search';search.placeholder='Search '+(kind.value==='sets'?'sets':'images');search.setAttribute('aria-label','Search leaderboard');search.autocomplete='off';search.value=gallerySearch;toolbar.append(search);
      const select=(label,values,value)=>{const e=make('select');e.setAttribute('aria-label',label);for(const [val,text] of values){const o=make('option','',text);o.value=val;e.append(o)}e.value=value;toolbar.append(e);return e};
      const tierFilter=select('Rank filter',[['all','All ranks'],...['Grandmaster','Master','Diamond','Platinum','Gold','Silver','Bronze','Provisional','Unranked','Placement'].map(x=>[x,x])],galleryTier);
      const statusFilter=select('Confidence filter',[['all','All confidence levels'],['Unrated','Unrated'],['Provisional','Provisional'],['Developing','Developing'],['Established','Established']],galleryStatus);
      const editionFilter=select('Edition filter',[['all','All editions'],['special','Special editions only'],['base','Base cards only'],...(kind.value==='images'?[['duo','Duo'],['trio','Trio']]:[]),...root.naiCards.editionNamesFor(owner)],galleryEdition);
      const order=select('Leaderboard order',[['rank','MMR ranking'],['movement','Recent movement'],['risers','Biggest risers'],['fallers','Biggest falls']],galleryOrder);
      const columns=select('Cards per row',[4,5,6,7,8,9,10].map(n=>[String(n),n+' cards per row']),String(galleryColumns));board.append(toolbar);
      const cropFilter=galleryDebug?select('Crop filter',[['all','All crops'],['auto-unchecked','Auto-positioned · Unchecked'],['auto-checked','Auto-positioned · Checked'],['auto','All auto-positioned'],['custom','Manual custom crops'],['default','Default crops']],galleryCrop):null;
      const count=make('p','naiRankMuted'),gallery=make('div','naiBattleGallery'),rules=ranks.rules();board.append(count,gallery,rules);
      const faceIndexes=new Map();
      let entries=[],selecting=false;const selected=new Set(),selectionBar=make('div','naiEditionSelection'),selectToggle=button('Select cards',()=>{selecting=!selecting;syncSelection()}),selectAll=button('Select all matching',()=>{for(const e of entries)if(!e.flagged_for_removal&&!multiFace(e))selected.add(e.id);syncSelection()}),clearSelection=button('Clear selection',()=>{selected.clear();syncSelection()}),applyEdition=button('Apply edition',()=>root.naiCards.bulkEdition(state.entries.filter(e=>selected.has(e.id)),owner,kind.value,()=>load(false)));
      selectionBar.style.cssText='display:flex;gap:8px;align-items:center;margin:8px 0;flex-wrap:wrap';selectionBar.append(selectToggle,selectAll,clearSelection,applyEdition);toolbar.after(selectionBar);
      function syncSelection(){gallery.dataset.selecting=String(selecting);selectToggle.textContent=selecting?'Done selecting':'Select cards';selectToggle.setAttribute('aria-pressed',String(selecting));for(const b of [selectAll,clearSelection,applyEdition])b.hidden=!selecting;applyEdition.disabled=!selected.size;applyEdition.textContent='Apply edition · '+selected.size+' selected';for(const label of gallery.querySelectorAll('.naiEditionSelect')){label.hidden=!selecting;label.querySelector('input').checked=selected.has(label.dataset.entryId)}}
      syncSelection();
      const observer=new IntersectionObserver(items=>{for(const item of items)if(item.isIntersecting){observer.unobserve(item.target);previewImage(item.target,item.target.dataset.mediaId,item.target.closest('[data-trio-face]')||(root.naiCards.cache.get(owner)?.collection.frames['image:'+item.target.dataset.mediaId]?.zoom||1)>1?0:512)}},{root:board,rootMargin:'300px'});gridObservers.add(observer);
      const virtual=root.naiCards.virtualGrid(board,gallery,e=>{
          const index=faceIndexes.get(e.id)||0,face=cardFace(e,index);
          const card=make('article','naiBattleRankCard');card.dataset.debug=String(galleryDebug);card.dataset.entryId=e.id;card.dataset.tier=e.tier;card.dataset.podium=e.position<=3?'true':'false';card.dataset.position=String(e.position||'');card.dataset.kind=kind.value;
          const visual=button('',()=>kind.value==='sets'?openSet(e,entries):openLight(e,index,entries),'naiBattleGalleryVisual'),ids=[multiFace(e)?e.images[index]:e.preview_id||e.captain_id||e.images[0]];visual.setAttribute('aria-label','View '+e.name);visual.dataset.count=String(ids.length);
          for(const id of ids){const im=make('img');im.alt='';im.decoding='async';im.dataset.mediaId=id;visual.append(im);observer.observe(im)}
          const position=make('span','naiGalleryPosition',e.position?'#'+e.position:'Unrated');if(e.leader)position.append(ranks.crown());visual.append(position);
          if(kind.value==='sets'){visual.append(make('span','naiGalleryCount',e.count+' items · unfold'));if(isVideo(ids[0]))visual.append(make('span','naiMediaVideoMark','VIDEO'));if(!e.captain_id){const warning=make('span','naiMissingCaptain');warning.title='No captain selected. This temporary cover does not earn the Captain title.';warning.append(make('b','','⚠'),make('small','','Choose a captain'));visual.append(warning);}}if(e.arrival&&!e.arrival.seen)visual.append(make('span','naiNewBadge','NEW'));
          const info=make('div','naiGalleryInfo'),name=make('strong','naiGalleryName',e.name);name.title=e.name;const rating=make('div','naiGalleryRating');rating.append(ranks.badge(e.tier),make('strong','',e.played?Math.round(e.rating)+' MMR':'Unrated'));info.append(name,rating);info.append(button('Rating history',()=>root.naiRankHistory?.(owner,kind.value,e.id),'naiGalleryFocus'));
          const detail=make('div','naiGalleryDetail',e.rating_status+' · '+e.played+' comparisons');detail.title=e.opponent_count+' distinct opponents · model uncertainty ±'+Math.round(2*e.rd)+' MMR; an estimate, not a guarantee.';info.append(detail);
          if(e.round_change){const delta=make('span','naiGalleryDelta',(e.round_change>0?'+':'')+e.round_change.toFixed(1)+' this session');delta.dataset.positive=String(e.round_change>0);info.append(delta)}
          info.append(button('Focus comparisons',()=>act('place',{entry_id:e.id}),'naiGalleryFocus'));card.append(visual,info);root.naiCards.battle(card,face,state.entries,owner);renderTrio(card.querySelector('.naiTradingCard'),face,state.entries,true,visual.querySelector('img'));root.naiCards.applyFrame(visual.querySelector('img'),root.naiCards.cache.get(owner)?.collection.frames['image:'+ids[0]]);if(kind.value==='images'&&e.trio_face==null){info.append(button('Position card',()=>root.naiCards.adjust(owner,ids[0],'image:'+ids[0],()=>draw(true),{entry:face,rows:state.entries}),'naiGalleryFocus'));}
          const inspect=button('Inspect',()=>openLight(e,multiFace(e)?index:Math.max(0,e.images.indexOf(e.preview_id||e.captain_id)),entries,kind.value,state.entries,{flipped:true}),'naiGalleryInspect');const strip=make('div','naiGalleryActionStrip'),positionLabel=card.querySelector('.naiCardPosition'),actions=make('div');if(e.position&&e.position<=3){const medal=make('span','naiPlacementMedal',String(e.position));medal.title='Leaderboard position '+e.position;medal.textContent='#'+e.position;positionLabel.replaceChildren(medal);}strip.append(positionLabel);const pickLabel=make('label','naiEditionSelect'),pick=make('input');pick.type='checkbox';pick.setAttribute('aria-label','Select '+e.name+' for edition');pick.checked=selected.has(e.id);pick.disabled=!!e.flagged_for_removal;pick.onchange=()=>{if(pick.checked)selected.add(e.id);else selected.delete(e.id);syncSelection()};pickLabel.dataset.entryId=e.id;pickLabel.hidden=!selecting;pickLabel.append(pick);if(!multiFace(e))strip.append(pickLabel);const editionButton=button('✦',()=>root.naiCards.editEdition(e,owner,kind.value,()=>load(false)));editionButton.title='Edit edition';editionButton.setAttribute('aria-label','Edit edition for '+e.name);if(multiFace(e)){
            const flip=button('Flip',()=>{
              faceIndexes.set(e.id,nextFace(e,index));
              draw(true);requestAnimationFrame(()=>gallery.querySelector('[data-entry-id="'+CSS.escape(e.id)+'"] .naiDuoFlip')?.focus({preventScroll:true}));
            },'naiDuoFlip');flip.setAttribute('aria-label',flipLabel(e,index));actions.append(flip);
          }else actions.append(editionButton);
          actions.append(inspect,button(kind.value==='sets'?'Captain':'Focus',()=>kind.value==='sets'?openSet(e,entries,{choose:true}):act('place',{entry_id:e.id})));strip.append(actions);card.append(strip);if(galleryDebug)card.append(root.naiCards.debugPanel(e,owner,kind.value,()=>load(false),state.entries));return card;
      },{gap:8,layout:({width,gap})=>{const cols=Math.min(galleryColumns,Math.max(1,Math.floor((width+gap)/(galleryDebug?270:168)))),w=(width-gap*(cols-1))/cols;return {cols,width:w,rowHeight:w/root.naiCards.photoCardRatio+36+gap+(galleryDebug?274:0)}},remove:node=>{for(const im of node.querySelectorAll('img[data-media-id]'))observer.unobserve(im)},visible:galleryDebug?undefined:arrivalVisible});gridObservers.add(virtual);
      function draw(preserveScroll=false){
        const previousScroll=board.scrollTop;if(!preserveScroll)board.scrollTop=0;entries=state.entries.filter(e=>(!galleryDebug||root.naiCards.matchesCropFilter(owner,e.preview_id||e.captain_id||e.images[0],galleryCrop))&&(galleryFeed==='new'?!!e.arrival&&!e.flagged_for_removal:galleryFeed==='placement'?e.provisional&&!e.flagged_for_removal:true)&&(!gallerySearch||e.name.toLocaleLowerCase().includes(gallerySearch.toLocaleLowerCase()))&&(galleryTier==='all'||e.tier===galleryTier)&&(galleryStatus==='all'||e.rating_status===galleryStatus)&&(galleryEdition==='all'||(galleryEdition==='special'?(multiFace(e)||e.owned_editions?.length):galleryEdition==='base'?!multiFace(e)&&!e.owned_editions?.length:galleryEdition==='duo'?!!e.duo_side:galleryEdition==='trio'?Number.isInteger(e.trio_face):e.owned_editions?.includes(galleryEdition))));
        if(galleryFeed==='new')entries.sort((a,b)=>b.arrival.at.localeCompare(a.arrival.at));
        if(galleryOrder!=='rank'){entries=entries.filter(e=>galleryOrder==='risers'?e.round_change>0:galleryOrder==='fallers'?e.round_change<0:e.round_change!==0);entries.sort((a,b)=>galleryOrder==='fallers'?a.round_change-b.round_change:galleryOrder==='risers'?b.round_change-a.round_change:Math.abs(b.round_change)-Math.abs(a.round_change))}
        count.textContent=entries.length+' cards · Scroll to browse';virtual.setItems(entries);if(preserveScroll)board.scrollTop=previousScroll;
        if(!entries.length)count.textContent=galleryFeed==='new'?'No new arrivals yet. Tracking starts with this update; existing unfinished cards are in Needs placement.':'No cards match this view.';
      }
      if(cropFilter)cropFilter.onchange=()=>{galleryCrop=cropFilter.value;draw()};search.oninput=()=>{gallerySearch=search.value;draw()};tierFilter.onchange=()=>{galleryTier=tierFilter.value;draw()};statusFilter.onchange=()=>{galleryStatus=statusFilter.value;draw()};order.onchange=()=>{galleryOrder=order.value;draw()};editionFilter.onchange=()=>{galleryEdition=editionFilter.value;draw()};columns.onchange=()=>{galleryColumns=Number(columns.value);localStorage.setItem('nai-battle-gallery-columns',String(galleryColumns));virtual.refresh()};draw();
    }
    kind.onchange=()=>{categories();lastResult='';state=null;gallerySearch='';galleryTier=galleryStatus=galleryEdition='all';galleryOrder='rank';galleryFeed='all';clearTimeout(seenTimer);seenQueue.clear();load();};
    wrap.addEventListener('keydown',e=>{
      if(e.key==='Escape'){e.preventDefault();e.stopPropagation();if(light){lightClose?.()}else dismiss();return;}
      if(e.key==='Tab'){const focus=[...(light||wrap).querySelectorAll('button,input,select,summary,[tabindex="0"]')].filter(x=>!x.disabled&&x.getClientRects().length),first=focus[0],last=focus.at(-1);if(e.shiftKey&&root.activeElement===first){e.preventDefault();last?.focus()}else if(!e.shiftKey&&root.activeElement===last){e.preventDefault();first?.focus()}return;}
      e.stopPropagation();if(light){if(/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();if(!e.repeat)lightNavigate?.(e.key==='ArrowLeft'?-1:1)}return;}if(e.repeat||pending||view!=='battle'||(/SELECT|TEXTAREA/.test(e.target.tagName)||(e.target.tagName==='INPUT'&&e.target.type!=='checkbox')))return;
      const outcome={ArrowLeft:'left',ArrowRight:'right',t:'tie',T:'tie',s:'skip',S:'skip'}[e.key];if(outcome){e.preventDefault();vote(outcome)}
    });
    await load();if(options.entryId&&state)await act('place',{entry_id:options.entryId});else if(options.autoStart&&state)await act('start',{mode:options.mode||'rank',category:'',limit:0,minimum:options.minimum||1,similar:false});else close.focus();
  }
})();
