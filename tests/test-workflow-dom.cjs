// Behavior tests for the new controls, using the complete production assembly.
const {test}=require('node:test');
const {createRequire}=require('node:module');
const canvasRequire=process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES?createRequire(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/package.json'):require;
const {createCanvas}=canvasRequire('@napi-rs/canvas');
const assert=require('node:assert/strict');
const {fixture,waitFor,delay}=require('./ui-fixture.cjs');
const click=(root,text)=>{const b=[...root.querySelectorAll('button')].find(b=>b.textContent===text);assert.ok(b,'Missing '+text);b.click();return b};
const image={id:'photo',character_id:'character',media_type:'image',original_name:'Original.png',categories:[],in_all:true};

test('Library keeps Set views visible and puts only the two image flags after Purgatory',async()=>{
 const f=await fixture({media:[{...image,needs_replacement:true}]});
 try{
  const {root}=f,find=id=>root.getElementById(id);
  const flags=()=>[...find('naiFlagViewsPanel').querySelectorAll('button')];
  assert.equal(root.querySelector('#categories [data-cat=purgatory]').nextElementSibling,find('naiFlagViews'));
  assert.deepEqual(flags().map(b=>b.dataset.cat),['needs_replacement','flagged_removal']);
  for(const id of ['naiSetPurgatoryCat','naiSetsUnderReview','naiSetsCat'])assert.equal(find(id).parentNode,find('categories'));
  assert.equal(find('naiThumbColumns').closest('.naiLibPopup'),find('naiLibViewPanel'));
  assert.equal(find('naiRankBadges').closest('.naiLibPopup'),find('naiLibViewPanel'));
  assert.equal(find('naiManageSetsBtn').closest('.naiLibPopup'),find('naiLibToolsPanel'));
  assert.equal(find('naiResumeRapid').hidden,true);
  flags()[0].click();
  await waitFor(()=>find('naiFlagViews')?.classList.contains('active'),f.errors);
  assert.match(find('naiFlagViews').getAttribute('aria-label'),/Needs replacement 1/);
  find('videosModeBtn').click();
  await waitFor(()=>find('naiFlagViews')?.classList.contains('hidden'),f.errors);
  find('imagesModeBtn').click();
  await waitFor(()=>find('naiFlagViews')?.classList.contains('hidden')===false,f.errors);
  await delay(100);
  assert.equal(flags().length,2);
  assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Studio is reachable, uses originals and production cards, and leaves saved metadata alone',async()=>{
 const originals=[];const f=await fixture({media:[{...image}],configure:w=>{const canvases=new WeakMap();w.HTMLCanvasElement.prototype.getContext=function(){let c=canvases.get(this);if(!c){c=createCanvas(this.width,this.height);canvases.set(this,c)}c.width=this.width;c.height=this.height;return c.getContext('2d')};const normal=w.GM_xmlhttpRequest;w.GM_xmlhttpRequest=o=>{if(o.url.includes('/original'))originals.push(o.url);return normal(o)}}});
 try{
 assert.doesNotMatch(f.root.querySelector('.right .toolbar').textContent,/Collection HQ|Card Studio|Review card crops/);
 const request=f.root.naiOutfitRequest;
 f.root.naiOutfitRequest=(path,...args)=>path==='/api/battles/cards'
   ? Promise.resolve({entries:[],kind:'images',revision:'fixture',votes:0,scope_count:0,session:{available:false,mode:'rank',done:0,limit:0}})
   : request(path,...args);
 click(f.root,'Battles');
 const battle=f.root.querySelector('.naiBattleWrap');
 await waitFor(()=>[...battle.querySelectorAll('button')].some(b=>b.textContent==='Card Studio'&&!b.disabled),f.errors);
 click(battle,'Card Studio');await waitFor(()=>f.root.querySelectorAll('.naiWorkflowPanel article').length===14,f.errors);
 const panel=f.root.querySelector('.naiWorkflowPanel');assert.ok(originals.some(p=>p.includes('/photo/original')));
 assert.ok([...panel.querySelectorAll('article img.naiFramedSource')].every(i=>i.src.startsWith('blob:')));
 const size=panel.querySelector('select[aria-label="Size"]');size.value='700';size.dispatchEvent(new f.w.Event('change'));await delay(30);
 assert.equal(panel.querySelectorAll('article').length,14);assert.ok(panel.textContent.includes('actual production card renderer'));assert.equal(f.writes.length,0);
 const count=f.revoked.length;click(panel,'Close');assert.equal(f.root.querySelector('.naiWorkflowPanel'),null);assert.ok(f.revoked.length>count,'original URL released on Close');assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

function videoFixture(){let saved={start:2,end:3};const calls=[];
 return fixture({media:[{id:'abcdef',character_id:'character',media_type:'video',original_name:'Clip.mp4',categories:[],in_all:false,video_loop:saved}],configure:w=>{
 const times=new WeakMap();Object.defineProperties(w.HTMLMediaElement.prototype,{duration:{get:()=>10},currentTime:{get(){return times.get(this)||0},set(v){times.set(this,v);queueMicrotask(()=>this.dispatchEvent(new w.Event('seeked')))}},paused:{get(){return !this._playing}}});
 w.HTMLMediaElement.prototype.play=function(){this._playing=true;return Promise.resolve()};w.HTMLMediaElement.prototype.pause=function(){this._playing=false};w.HTMLMediaElement.prototype.load=function(){};
 const normal=w.GM_xmlhttpRequest;w.GM_xmlhttpRequest=o=>{const route=new URL(o.url).pathname,b=JSON.parse(o.data||'{}');
 if(/\/video-(loop|step|frame)$/.test(route)){calls.push({route,body:b});let value;if(route.endsWith('video-step'))value={seconds:Math.round((b.seconds+b.direction*.1)*10)/10};else {if(route.endsWith('video-loop'))saved=b.loop;value={id:'abcdef',character_id:'character',media_type:'video',video_loop:saved,video_match_frame:{seconds:b.seconds||2}};}
 queueMicrotask(()=>o.onload({status:200,responseText:JSON.stringify(value)}));return {abort(){}};}return normal(o)};
 }}).then(f=>({...f,calls}));
}

test('loop editor steps source frames, locks Play, saves boundaries and retains them when Off',async()=>{
 const f=await videoFixture();try{await f.root.naiSelectMedia('abcdef');await delay(30);const original=f.root.querySelector('.stage video');assert.ok(original);original.currentTime=2;
 await f.root.naiVideoWorkflow.editor(original);const panel=f.root.querySelector('.naiWorkflowPanel');const preview=panel.querySelector('video');preview.currentTime=2;
 click(panel,'Frame →');await waitFor(()=>preview.currentTime===2.1,f.errors);await delay(10);click(panel,'Set start');await delay(20);
 const start=panel.querySelector('[aria-label="Start (seconds)"]'),end=panel.querySelector('[aria-label="End (seconds)"]');assert.equal(Number(start.value),2.1);end.value='3.2';end.dispatchEvent(new f.w.Event('change'));click(panel,'Play loop');await delay(20);
 assert.ok(start.disabled);assert.ok(f.calls.some(c=>c.route.endsWith('/video-loop')&&c.body.loop.start===2.1&&c.body.loop.end===3.2));
 preview.currentTime=3.3;preview.dispatchEvent(new f.w.Event('timeupdate'));assert.equal(preview.currentTime,2.1);
 click(panel,'Loop off');assert.equal(start.disabled,false);preview.currentTime=4;preview.dispatchEvent(new f.w.Event('timeupdate'));assert.equal(preview.currentTime,4);assert.equal(Number(start.value),2.1);
 click(panel,'Close');assert.equal(f.root.querySelector('.naiWorkflowPanel'),null);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('loop playback stops on source changes and restarts when the source ends',async()=>{
 const f=await videoFixture();try{const v=f.w.document.createElement('video');f.root.append(v);v.src='http://127.0.0.1:8765/api/media/abcdef/original';
 await f.root.naiVideoWorkflow.playLoop(v,{start:1,end:2});v.currentTime=2.2;Object.defineProperty(v,'ended',{value:true,configurable:true});v._playing=false;v.dispatchEvent(new f.w.Event('ended'));assert.equal(v.currentTime,1);assert.equal(v._playing,true);
 v.src='http://127.0.0.1:8765/api/media/bbb/original';v.currentTime=5;v.dispatchEvent(new f.w.Event('timeupdate'));assert.equal(v.currentTime,5);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('selected video frame opens matching with video identity and a retained timestamp',async()=>{
 const f=await videoFixture();try{await f.root.naiSelectMedia('abcdef');await delay(20);let query;
 f.root.naiFindMatchingSets=async options=>{query=options.queries[0];const e=f.w.document.createElement('div');e.className='naiMatchWrap';f.root.append(e)};
 await f.root.naiVideoWorkflow.editor(f.root.querySelector('.stage video'));const panel=f.root.querySelector('.naiWorkflowPanel');panel.querySelector('video').currentTime=4.5;click(panel,'Use frame to find sets');await waitFor(()=>query,f.errors);
 assert.equal(query.video_frame_id,'abcdef');assert.equal(query.video_match_frame.seconds,4.5);assert.ok(query.url.startsWith('blob:'));await delay(20);const count=f.revoked.length;f.root.querySelector('.naiMatchWrap').remove();await delay(10);assert.ok(f.revoked.length>count);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('checkpoint controls show missing media and keep Restore disabled',async()=>{
 const f=await fixture({configure:w=>{const normal=w.GM_xmlhttpRequest;w.GM_xmlhttpRequest=o=>{const route=new URL(o.url).pathname;let value;
 if(route==='/api/checkpoints')value={checkpoints:[{id:'cp',at:'Today',label:'Saved'}]};else if(route==='/api/checkpoints/preview')value={token:'token',current:{media:2,sets:1},restore:{media:3,sets:2},missing_media:['missing.jpg']};else return normal(o);
 queueMicrotask(()=>o.onload({status:200,responseText:JSON.stringify(value)}));return {abort(){}};}}});
 try{click(f.root,'Project tools');await waitFor(()=>[...f.root.querySelectorAll('button')].some(b=>b.textContent==='Preview restore'),f.errors);click(f.root,'Preview restore');await delay(20);
 const panel=f.root.querySelector('.naiWorkflowPanel');assert.ok(panel.textContent.includes('missing.jpg'));assert.ok([...panel.querySelectorAll('button')].find(b=>b.textContent==='Restore checkpoint').disabled);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});


test('Missing file finder is reachable from Project tools and Escape closes only the finder',async()=>{
 const f=await fixture({configure:w=>{const normal=w.GM_xmlhttpRequest;w.GM_xmlhttpRequest=o=>{const route=new URL(o.url).pathname;let value;
 if(route==='/api/checkpoints')value={checkpoints:[]};else if(route==='/api/missing-files/status')value={id:'scan',running:false,phase:'Scan complete',checked:0,total:0,missing:0,recoverable:0,total_issues:0,issues:[]};else return normal(o);
 queueMicrotask(()=>o.onload({status:200,responseText:JSON.stringify(value)}));return {abort(){}};}}});
 try{click(f.root,'Project tools');await delay(20);click(f.root,'Missing file finder');await waitFor(()=>f.root.querySelector('.naiMissingPanel'),f.errors);
 f.w.document.dispatchEvent(new f.w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await waitFor(()=>!f.root.querySelector('.naiMissingPanel'),f.errors);assert.ok(f.root.querySelector('.naiWorkflowPanel'));assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('manual search works independently of automatic matching and assigns a chosen Set',async()=>{
 const calls=[];let chosen;
 const f=await fixture({media:[{...image}],configure:w=>{const normal=w.GM_xmlhttpRequest;w.GM_xmlhttpRequest=o=>{if(o.url.endsWith('/api/sets/manual-search')){const b=JSON.parse(o.data);calls.push(b);queueMicrotask(()=>o.onload({status:200,responseText:JSON.stringify({rows:[{id:'held',name:'White Dress',in_purgatory:true,placement:'Set Purgatory',sets:[],count:1,cover:'photo'}],total:1,categories:[{id:'beach',name:'Beach'}]})}));return {abort(){}};}return normal(o)};}});
 try{await f.root.naiManualSearch({query:image,onChoose:async(id,q)=>chosen={id,q}});const panel=f.root.querySelector('.naiManualSearchWrap');assert.ok(panel.textContent.includes('White Dress'));const cat=panel.querySelector('[aria-label="Search category"]');cat.value='beach';cat.dispatchEvent(new f.w.Event('change'));await waitFor(()=>calls.length===2,f.errors);assert.equal(calls.at(-1).category,'beach');assert.equal(calls.at(-1).character_id,'character');click(panel,'Use this Set');await waitFor(()=>chosen,f.errors);assert.equal(chosen.id,'held');assert.equal(chosen.q.id,'photo');await waitFor(()=>!f.root.querySelector('.naiManualSearchWrap'),f.errors);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Set Purgatory is separate from normal sets and restores the same set',async()=>{
 const f=await fixture({media:[{...image}]});try{
  const held={id:'abc123',character_id:'character',name:'Held Set',kind:'set',media_ids:['photo'],cover_media_id:'photo',in_purgatory:true,categories:[]};const normal={...held,id:'def123',name:'Good Set',in_purgatory:false};f.library.sets.push(held,normal);f.root.naiSetsApplyLibrary216(f.library);
  f.root.getElementById('naiSetsCat').click();await waitFor(()=>f.root.querySelector('.naiSetTile[data-set-id="def123"]'),f.errors);assert.equal(f.root.querySelector('.naiSetTile[data-set-id="abc123"]'),null);
  f.root.getElementById('naiSetPurgatoryCat').click();await waitFor(()=>f.root.querySelector('.naiSetTile[data-set-id="abc123"]'),f.errors);assert.equal(f.root.querySelector('.naiSetTile[data-set-id="def123"]'),null);
  f.root.getElementById('naiSelectSets').click();await delay(30);const tile=f.root.querySelector('.naiSetTile[data-set-id="abc123"]');tile.click();await delay(30);f.root.getElementById('naiBulkSetPurgatory').click();await waitFor(()=>held.in_purgatory===false,f.errors);assert.deepEqual(held.media_ids,['photo']);assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

for (const [person,ownerId] of [['Alice','744a53a2ad5b4aa59696ea97e7c645f4'],['Mara','mara']]) {
  test(person+' Sets keep saved order with replacement-only photos and Duos last', async () => {
    const f=await fixture();
    try {
      const saved=['r2','tiny','mixedBack','main','r1','bothBack','pin','mixedFront','bothFront','large','protectedBack','protectedMain'];
      const marked=new Set(['r2','mixedBack','main','r1','bothBack','pin','bothFront','protectedBack','protectedMain']);
      const initial=['tiny','mixedFront','mixedBack','main','pin','large','protectedMain','protectedBack','r2','r1','bothFront','bothBack'];
      f.library.characters.push({id:ownerId,name:person,categories:[]});
      for(const [i,id] of saved.entries()){
        f.library.media.push({...image,id,original_name:id,character_id:ownerId,width:100+i,height:200,
          in_all:['main','protectedMain'].includes(id),needs_replacement:marked.has(id)});
      }
      const duo=(front,back)=>({version:1,media_ids:[front,back]});
      const set={id:'test-set',character_id:ownerId,name:'Set',media_ids:[...saved],cover_media_id:'pin',
        cover_source:'manual',manual_order:true,after_hours_duo:duo('mixedFront','mixedBack'),
        after_hours_duos:{a:duo('bothFront','bothBack'),b:duo('protectedMain','protectedBack')}};
      f.library.sets.push(set);
      f.root.getElementById('refreshBtn').click();
      const owner=f.root.getElementById('characterSelect');
      await waitFor(()=>[...owner.options].some(o=>o.value===ownerId),f.errors);
      owner.value=ownerId;owner.dispatchEvent(new f.w.Event('change',{bubbles:true}));
      await f.root.naiOpenGroup(set.id);
      const ids=()=>Array.from(f.root.naiViewerCollectionIds());
      const tiles=()=>Array.from(f.root.querySelectorAll('#grid .tile[data-id]'),tile=>tile.dataset.id);
      const sort=()=>f.root.querySelector('[aria-label="Sort media in this Set"]');
      assert.deepEqual(ids(),initial);
      await waitFor(()=>tiles().length>0,f.errors);
      assert.deepEqual(tiles(),initial.slice(0,tiles().length));
      if(person==='Alice'){
        assert.equal(sort().value,'set-order');
        sort().value='pixels-desc';sort().dispatchEvent(new f.w.Event('change',{bubbles:true}));
        assert.deepEqual(ids().slice(-4),['bothFront','bothBack','r1','r2']);
        assert(ids().indexOf('large')<ids().indexOf('tiny'));
      }else assert.equal(sort(),null);
      f.root.getElementById('naiArrangeSet').click();
      assert.deepEqual(ids(),saved);
      await f.root.naiOpenGroup(set.id);
      assert.deepEqual(ids(),initial);
      const r2=f.library.media.find(m=>m.id==='r2');
      f.root.naiApplyMediaUpdate({...r2,needs_replacement:false});
      assert.deepEqual(ids(),['r2',...initial.filter(id=>id!=='r2')]);
      assert.deepEqual(set.media_ids,saved);
      // With automatic order the explicitly pinned thumbnail leads, even when marked.
      set.manual_order=false;
      set.organizer_member_order='post-v1';
      await f.root.naiOpenGroup(set.id);
      assert.equal(ids()[0],'pin');
      set.cover_source='auto';
      await f.root.naiOpenGroup(set.id);
      assert.equal(ids()[0],'tiny');
      assert.deepEqual(f.errors,[]);
    } finally { f.dom.window.close(); }
  });
}

test('Outfit queue reviews exact ordered picks without changing grid selection or mixing other sources',async()=>{
 const media=['one','two','three','solo','held','old','bad','other'].map((id,i)=>({...image,id,
  original_name:id+'.jpg',sha256:String(i).repeat(64),in_all:!['three','bad','old'].includes(id),reference_old:id==='old',
  needs_replacement:id==='bad',character_id:id==='other'?'other':'character'}));
 const f=await fixture({media,configure(w){
  w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
  w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false};
 }});
 try{
  const {root,w}=f,lib=root.naiGetLibrary(),requests=[];
  lib.revision='r1';
  lib.sets=[{id:'s',name:'Event',character_id:'character',media_ids:['one','two','three','old','bad']}];
  root.naiOutfitRequest=async path=>{
   assert.equal(path,'/api/review-sets?character_id=character');
   return {sets:[{media_ids:['held']}]};
  };
  w.fetch=async(path,{headers,body})=>{
   assert.equal(path,'/api/wardrobe/queue');
   assert.equal(headers['X-Library-Wardrobe'],'1');
   const request=JSON.parse(body);requests.push(request);
   const list=request.action==='list',revision=list?'r1':'r2';
   return {ok:true,json:async()=>({revision,previous_revision:'r1',items:list?[]:[
    {...request,id:'request',status:'queued',version:1,history:[]}]})};
  };
  const id=key=>root.getElementById(key);
  id('naiSelectImages').click();
  const pick=mid=>root.querySelector('.tile[data-id="'+mid+'"]').click();
  pick('two');pick('one');pick('solo');
  assert.ok(id('naiQueuePicked').hidden,'mixed photos cannot become a single request');
  pick('solo');
  assert.ok(!id('naiQueuePicked').hidden);
  id('naiQueuePicked').click();
  const queue=id('naiOutfitDialog').firstElementChild.shadowRoot;
  const find=key=>queue.getElementById(key);
  await waitFor(()=>find('progress').hidden,f.errors);
  assert.equal(find('summary').textContent,'2 of 2 sources · 1 unsaved');
  const tiles=()=>[...queue.querySelectorAll('.tile')].map(t=>t.dataset.mid);
  assert.deepEqual(tiles(),['one','two','three']);
  find('all').click();find('next').click();
  assert.deepEqual(tiles(),['two','one','three']);
  assert.deepEqual(requests,[{action:'list',character_id:'character'}]);
  find('next').click();
  await waitFor(()=>find('progress').hidden,f.errors);
  assert.deepEqual(requests[1],{action:'queue',character_id:'character',set_id:'s',
    media_ids:['two','one','three'],hashes:{two:'1'.repeat(64),one:'0'.repeat(64),three:'2'.repeat(64)},expected:0});
  assert.equal(find('status').textContent,'Queued');
  find('exit').click();
  assert.equal(root.querySelectorAll('.naiPicked').length,2);
  assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Outfit queue finds blocked attempts independently of current results, source changes and status',async()=>{
 const media=['first','last','solo','changed','blocked','fresh','cancelled'].map((id,i)=>({...image,id,
  original_name:id+'.jpg',sha256:String(i).repeat(64)}));
 const f=await fixture({media,configure(w){
  w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
  w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false};
 }});
 try{
  const {root,w}=f,lib=root.naiGetLibrary(),calls=[];
  lib.revision='one';
  lib.sets=[{id:'set',name:'Evening',character_id:'character',media_ids:['first','last']}];
  function entry(i,status,variants=[],set_id=null){
   const m=media[i],media_ids=[m.id];
   return {id:'request'+i,version:4,character_id:'character',set_id,status,media_ids,hashes:{[m.id]:m.sha256},
    history:variants.map(([variant,status])=>({variant,status,media_ids,at:'2025-03-01'}))};
  }
  const mixed=entry(1,'review',[['original','blocked'],['A','review'],['B','blocked']],'set');
  const completed=entry(2,'completed',[['original','blocked'],['A','review'],['A','completed']]);
  const changed={...entry(3,'completed'),hashes:{changed:'f'.repeat(64)}};
  const items=[mixed,completed,changed,entry(4,'blocked'),entry(6,'cancelled')];
  root.naiOutfitRequest=async()=>({sets:[]});
  w.fetch=async(path,{body})=>{
   calls.push(JSON.parse(body).action);
   return {ok:true,json:async()=>({items,previous_revision:'one',revision:'one'})};
  };
  root.getElementById('naiOutfitQueue').click();
  const queue=root.getElementById('naiOutfitDialog').firstElementChild.shadowRoot;
  const field=id=>queue.getElementById(id),tab=status=>queue.querySelector('[data-status="'+status+'"]');
  const choose=(id,value)=>{
   const el=field(id);el.value=value;
   el.dispatchEvent(new w.Event(id==='query'?'input':'change'));
  };
  const keys=()=>Array.from(queue.querySelectorAll('.source'),el=>el.dataset.key);
  await waitFor(()=>field('progress').hidden,f.errors);
  choose('attempt','blocked');
  assert.deepEqual(keys(),['set:set','solo:solo','solo:blocked']);
  assert.equal(tab('blocked').querySelector('b').textContent,'1');
  assert.equal(field('status').textContent,'Awaiting review');
  assert.equal(queue.querySelectorAll('#variants [data-state="blocked"]').length,2);
  assert.equal(queue.querySelector('#photos .tile').dataset.mid,'last');
  choose('kind','solo');
  assert.equal(tab('').querySelector('b').textContent,'2');
  tab('completed').click();
  assert.deepEqual(keys(),['solo:solo']);
  choose('query','blocked');
  assert.deepEqual(keys(),[]);
  assert.equal(tab('completed').querySelector('b').textContent,'0');
  tab('').click();choose('query','');choose('kind','');
  choose('attempt','result');
  assert.deepEqual(keys(),['set:set','solo:solo']);
  choose('attempt','changed');
  assert.deepEqual(keys(),['solo:changed']);
  assert.equal(field('next').hidden,true);
  assert.equal(queue.querySelectorAll('#photos .tile').length,0);
  choose('attempt','new');
  assert.deepEqual(keys(),['solo:fresh']);
  choose('attempt','prior');tab('available').click();
  assert.deepEqual(keys(),['solo:cancelled']);
  assert.deepEqual(calls,['list']);
  assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Saved outfit words match one current Set and compose with existing media filters',async()=>{
 const f=await fixture({media:[image]});
 try{
  const {root,w}=f,lib=root.naiGetLibrary();
  lib.sets=[{id:'one',name:'Night',character_id:'character',media_ids:['photo']},
            {id:'two',name:'Day',character_id:'character',media_ids:['photo']}];
  lib.revision='r1';
  let calls=0;
  w.fetch=async(path,{headers})=>{
   calls++;
   assert.equal(path,'/api/wardrobe/search');
   assert.equal(headers['X-Library-Wardrobe'],'1');
   return {ok:true,json:async()=>({revision:'r1',items:[
    {sid:'one',owner:'character',words:['black','dress']},
    {sid:'two',owner:'character',words:['linen','jacket']},
    {sid:'one',owner:'other',words:['secret']},
    {sid:'deleted',owner:'character',words:['removed']}
   ]})};
  };
  assert.equal(root.naiSearchTerms('black dress',lib),null);
  await delay(10);
  assert.ok(root.naiSearchTerms('dress black',lib)(image));
  assert.ok(!root.naiSearchTerms('black dress favorite:yes',lib)(image));
  assert.ok(!root.naiSearchTerms('black dress',lib,'two',()=>false)(image));
  assert.ok(!root.naiSearchTerms('black dress',lib)({...image,character_id:'other'}));
  for(const word of ['black jacket','secret','removed'])assert.equal(root.naiSearchTerms(word,lib),null);
  lib.sets[0].media_ids=[];
  assert.ok(!root.naiSearchTerms('black dress',lib)(image));
  assert.equal(calls,1);
 }finally{f.dom.window.close()}
});

test('Library advanced terms preserve plain search and limit selections to eligible photos',async()=>{
 const f=await fixture({media:[image,{...image,id:'second',categories:['dress'],in_all:false,width:2400}]});
 try{
  const {root,library}=f;
  const match=root.naiSearchTerms('main:no category:"Dress" width:>1900',library);
  assert.equal(match(library.media[0]),false);
  assert.equal(match(library.media[1]),true);
  assert.equal(root.naiSearchTerms('Original.png',library),null);
  assert.equal(root.getElementById('naiBulk').hidden,true);
  root.getElementById('naiSelectImages').click();
  root.querySelector('#grid .tile[data-id="photo"]').click();
  assert.equal(root.querySelectorAll('.naiPicked').length,1);
  root.getElementById('naiCancelImages').click();
  assert.equal(root.querySelectorAll('.naiPicked').length,0);
  assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Set filters use image membership and Back ignores thumbnail gaps',async()=>{
 const f=await fixture({media:[image,{...image,id:'other',in_all:false,categories:['dress']}]});
 try{
  const {root,library,w}=f,find=id=>root.getElementById(id);
  library.sets.push({id:'a',name:'First',kind:'set',character_id:'character',media_ids:['photo']},
    {id:'b',name:'Second',kind:'set',character_id:'character',media_ids:['other'],reviewed:true});
  root.naiSetsApplyLibrary216(library);
  find('naiSetsCat').click();
  await waitFor(()=>find('naiMainFilter')&&root.querySelectorAll('.naiSetTile').length===2,f.errors);
  find('naiMainFilter').value='no';find('naiReviewedFilter').value='yes';find('naiMemberCategory').value='dress';
  click(root,'Apply filters');
  await waitFor(()=>root.querySelectorAll('.naiSetTile').length===1,f.errors);
  const tile=root.querySelector('.naiSetTile');
  assert.equal(tile.dataset.setId,'b');
  assert.equal(tile.querySelector('.libCoverName').textContent,'Second');
  assert.equal(tile.querySelector('.naiSetCount').dataset.checked,'true');
  assert.equal(find('naiManageCategories'),null);
  find('naiBrowseManage').click();
  await waitFor(()=>find('naiToolsCategories'),f.errors);
  assert.ok(find('naiToolsScanSets'));
  find('naiToolsCategories').closest('.naiSetQuick').querySelector('[data-close]').click();
  tile.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  const last=await waitFor(()=>root.querySelector('#grid .tile[data-id="other"]'),f.errors);
  const grid=find('grid');
  Object.defineProperty(grid,'clientWidth',{value:500,configurable:true});
  last.getBoundingClientRect=()=>({top:200,bottom:300,right:330});
  function point(x,y){
   for(const type of ['pointerdown','click'])grid.dispatchEvent(new w.MouseEvent(type,{bubbles:true,clientX:x,clientY:y}));
  }
  point(105,245);point(208,304);point(335,260);
  assert.ok(find('naiSetBackBtn'));
  point(390,250);
  await waitFor(()=>!find('naiSetBackBtn'),f.errors);
  assert.deepEqual(f.errors,[]);
 }finally{f.dom.window.close()}
});

test('Right-clicking a Set pages eight photos in the viewer area and preserves both slots', async () => {
  const media = Array.from({length: 10}, (_, n) => ({...image, id: 'p' + n}));
  const f = await fixture({media});
  try {
    const {root, library, w} = f;
    library.sets.push({id: 'preview', name: 'Travel', kind: 'set', character_id: 'character', media_ids: media.map(m => m.id)});
    root.naiSetsApplyLibrary216(library);
    root.getElementById('naiSetsCat').click();
    const tile = await waitFor(() => root.querySelector('.naiSetTile'), f.errors);
    const before = [...root.naiSlotMediaIds()];
    tile.dispatchEvent(new w.MouseEvent('contextmenu', {bubbles: true, cancelable: true, button: 2}));
    const panel = root.querySelector('.panel.left .setViewerPreview');
    assert.deepEqual([...panel.querySelectorAll('.setPreviewSheet')].map(sheet => sheet.children.length), [4,4]);
    const key = value => tile.dispatchEvent(new w.KeyboardEvent('keydown', {key: value, bubbles: true, composed: true}));
    key('ArrowRight');
    assert.deepEqual([...panel.querySelectorAll('figure')].map(node => node.dataset.mediaId), ['p8','p9']);
    key('Escape');
    assert.equal(panel.isConnected, false);
    assert.deepEqual([...root.naiSlotMediaIds()], before);
    assert.ok(tile.isConnected);
    assert.deepEqual(f.errors, []);
  } finally { f.dom.window.close(); }
});
