// Standalone Library Wardrobe. Private records and reference files stay on the local companion.
(()=>{
  'use strict';
  const root=document.getElementById('nai-media-host')?.shadowRoot;
  const tools=root?.getElementById('naiLibToolsPanel');
  if(!tools||root.naiOpenWardrobe)return;
  const markup=`<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wardrobe</title><style>
*{box-sizing:border-box}
:root{color-scheme:dark;--bg:#141311;--soft:#a9a49c;--gold:#eaca90;--paper:#f5f0e7;--line:#35322e;--lift:#24221f}
body{margin:0;background:var(--bg);color:var(--paper);font:14px/1.45 "Segoe UI",sans-serif}
button,input,textarea{font:inherit;color:inherit}
button{background:transparent;border:0;cursor:pointer;border-radius:7px}
button:hover{background:#ffffff0c}button:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
button svg,header svg{width:18px;height:18px;vertical-align:middle;flex:none}
small,.muted{color:var(--soft);font-size:13px}
header,.row,.strip,.tall,.tools,.controls,.tabs,.choice,.subject{display:flex;align-items:center;gap:10px}
header{height:66px;padding:0 24px;border-bottom:1px solid var(--line);gap:15px}
header .logo{color:var(--gold);width:28px;height:28px}
header strong{font:25px Georgia,serif;letter-spacing:-.6px}
header .sep{height:20px;width:1px;background:var(--line)}
.spacer{flex:1}
header small{display:flex;gap:7px;align-items:center}
main{display:grid;height:calc(100dvh - 66px);grid-template-columns:clamp(294px,22vw,380px) minmax(0,1fr) clamp(390px,30vw,535px)}
aside{display:flex;flex-direction:column;min-height:0;border-right:1px solid var(--line)}
.tools{margin:20px 16px 8px;border-radius:8px;border:1px solid var(--line);background:#0f0e0d;gap:8px;padding:0 12px;color:var(--soft)}
.tools svg{width:16px;height:16px}
.tools input{background:none;border:none;height:38px;min-width:0;width:100%;color:var(--paper)}
.tools:focus-within{border-color:var(--gold)}.tools input:focus{outline:none}
.tabs{padding:5px 14px 12px;gap:2px;border-bottom:1px solid var(--line)}
.tabs button{padding:7px 0;flex:1;color:#bbb7ad;font-weight:500;font-size:13px}
.tabs button[aria-pressed=true],.choice button[aria-pressed=true]{background:#342e24;color:var(--gold)}
#list,article{overflow:auto;scrollbar-color:#4c4841 transparent;scrollbar-width:thin}
#list{padding:0 10px 18px}
.subject{padding:17px 10px 7px;color:var(--soft);font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1.6px}
.subject span{font-size:11px;color:#c2b9a9}
.option{display:flex;align-items:center;gap:13px;padding:7px 10px;text-align:left;width:100%;border:1px solid transparent;line-height:1.5;margin:1px 0}
.option img{width:46px;height:58px;object-fit:cover;object-position:50% 32%;border-radius:5px;background:#111}
.option[aria-pressed=true]{background:#302a21;border-color:#846d46}
.option[aria-pressed=true] b{color:#ffdda4}
.option b,.option small{display:block}
.option b{font-weight:600;font-size:14px}
.option small{font-size:12px;margin-top:3px}
.option svg{margin-left:auto;color:var(--gold);width:16px}
figure{margin:0;display:flex;min-height:0;flex-direction:column;position:relative;background:#0b0a09}
#stage{position:relative;flex:1;min-height:0;overflow:hidden;display:grid;place-items:center}
#photo{height:100%;width:100%;inset:0;position:absolute;object-fit:contain;cursor:zoom-in}
#stage.art{background:radial-gradient(ellipse at center,#474039,#211f1d)}
#stage.art img{padding:15px}
#stage.zoomed{position:fixed;inset:0;background:#080808;z-index:4}
#stage.zoomed img{cursor:zoom-out}
#close{position:absolute;right:15px;top:15px;background:#191919df;padding:10px;display:none}
#stage.zoomed #close{display:grid}
.strip{height:84px;justify-content:center;gap:8px;border-top:1px solid #25221e;background:#100f0e}
.view{border:1px solid transparent;padding:2px;border-radius:6px;position:relative}
.view img{display:block;width:43px;height:53px;border-radius:4px;object-fit:cover}
.view[aria-pressed=true]{border-color:var(--gold)}
.view.game{margin-left:10px;background:#3a322a}
.view.game img{object-fit:contain}
article{padding:clamp(24px,2.45vw,46px);border-left:1px solid var(--line);background:#191815}
.row{justify-content:space-between}
.tall{display:flex;align-items:center;gap:4px}
.tall button{width:32px;height:32px;display:grid;place-items:center;border:1px solid #413e39}
.eyebrow{font-weight:600;color:var(--gold);font-size:12px;letter-spacing:1.6px;text-transform:uppercase}
h1{font:normal clamp(30px,2.65vw,53px)/1.08 Georgia,serif;text-wrap:balance;margin:22px 0 12px;letter-spacing:-.03em}
#origin{color:#c2bcb1;font-size:13px}
hr{margin:25px 0;border:none;border-top:1px solid var(--line)}
h2{font-size:15px;margin:0;font-weight:600}
.choice{padding:3px;background:#100f0d;gap:3px;border-radius:8px}
.choice button{font-size:12px;font-weight:600;padding:5px 11px;color:var(--soft)}
textarea{display:block;resize:vertical;width:100%;min-height:98px;background:#100f0d;border:1px solid #403b35;padding:15px 16px;font:17px/1.58 Georgia,serif;border-radius:9px;margin:14px 0 6px;max-height:45vh;scrollbar-width:thin}
.controls{font-size:12px;color:var(--soft);margin:0 0 15px}
#reset{color:var(--gold);padding:4px 6px}
#reset:disabled{cursor:default;opacity:.45}
#copy{display:flex;gap:9px;align-items:center;justify-content:center;background:var(--gold);color:#1c1710;font-weight:650;height:43px;width:100%}
#copy:hover{background:#f6dca9}
#hint{margin:9px 0 0;font-size:13px;color:#b1aca4}
#link{margin-top:24px;text-align:left;width:100%;display:flex;align-items:center;background:var(--lift);border:1px solid var(--line);padding:10px 14px;gap:14px}
#link[hidden]{display:none}#link:hover{border-color:var(--gold)}
#link img{height:74px;width:44px;object-fit:contain}
#link span{display:block}
#link .eyebrow{font-size:10px;letter-spacing:1.5px}
#link b{display:block;font-size:15px;margin:3px 0}
#link small{font-size:12px}
#link svg{margin-left:auto}
#empty{padding:25px 12px;color:var(--soft)}
@media(max-height:790px){header{height:52px}main{height:calc(100dvh - 52px)}article{padding:20px 24px}h1{margin-top:12px}hr{margin:16px 0}#link{margin-top:15px}.strip{height:70px}textarea{font-size:16px}}
@media(max-width:1080px){main{grid-template-columns:245px minmax(0,1fr) 350px}article{padding:20px}.option{padding:5px}.option b{font-size:13px}.option img{width:39px;height:50px}.tabs{padding-inline:6px}}
@media(max-width:850px){main{display:flex;height:auto;flex-direction:column}header .sep,header .muted{display:none}header{padding:0 15px}aside{height:235px}.tabs{padding-bottom:6px}.tools{margin-top:8px}#list{padding-top:3px}.subject{padding-top:5px}figure{height:55vh}article{overflow:visible}}

[hidden]{display:none!important}
select,input,textarea{font:inherit}
select,.field{background:#100f0d;border:1px solid #433f37;padding:8px;border-radius:7px;color:var(--paper);min-width:0}
button:disabled{opacity:.42;cursor:default}
header{gap:12px}header .muted{font-size:13px}
header button,.bar button,#save,#discard,#pin{background:var(--lift);border:1px solid #423e37;padding:7px 11px;font-weight:550;font-size:13px;white-space:nowrap}
header button:hover,.bar button:hover,#pin:hover{background:#353129}
#exit{padding:7px 12px}
.bar{display:flex;gap:7px;align-items:center;margin:0 15px 10px}
.bar select{flex:1;font-size:13px}
aside .tools{margin:13px 15px 10px}
#person{max-width:180px;font-size:14px}
#list{flex:1;border-top:1px solid var(--line)}
#list .option img{object-position:center 32%}
.option .tag{text-transform:none;color:var(--gold)}
.option b,small,#origin,h1{overflow-wrap:anywhere}
#list .option .model{background:#4c4842;object-fit:contain}
#stageGrid{display:flex;flex:1;min-height:0}
#stage,.pinned{flex:1;min-width:0}
.pinned{display:flex;flex-direction:column;border-right:1px solid var(--line)}
.pinned img{width:100%;height:0;flex:1;min-height:0;object-fit:contain}
.pinned button{padding:10px;color:var(--gold);background:#211f1c}
.strip{height:76px;overflow-x:auto;padding:6px;justify-content:safe center;scrollbar-width:thin}
.view img{height:49px;width:39px}
.view.game{margin:0}
#source{display:block;position:absolute;left:10px;bottom:10px;font-size:12px;background:#111c;padding:5px 9px;border-radius:6px;pointer-events:none}
#source:empty{display:none}
#stage.zoomed{display:grid}
article{padding:clamp(18px,1.8vw,35px);display:block}
h1{font-size:clamp(27px,2.3vw,39px);margin:13px 0 9px}
hr{margin:17px 0}
#fav{font-size:21px;color:var(--gold)}
#fav[aria-pressed=true]{background:#403622}
#mark{flex:1;min-width:0}
#pin[aria-pressed=true]{background:#403622;color:var(--gold)}
#review{margin-top:18px;gap:8px;display:flex;align-items:center}
textarea{font:17px/1.55 Georgia,serif;padding:12px 14px;margin:10px 0 4px}
#notes{font:14px/1.45 "Segoe UI",sans-serif;min-height:65px;height:65px}
#save{background:var(--gold);color:#171614}
#save:disabled{background:var(--lift);color:var(--muted)}
#savebar{position:sticky;bottom:-1px;padding:9px 0;background:#191815;z-index:1;flex-wrap:wrap} #loading{position:absolute;top:0;left:0;width:100%;height:4px}
#message{color:#eaca90;font-size:13px;flex:1}
#problem{padding:10px 0;color:#ffb797}
.mark{display:grid;gap:6px}
.mark>label, #notesLabel{display:block;color:var(--soft);font-size:13px;margin-top:12px}
.mark input{width:100%}
details{margin-top:14px}
summary{cursor:pointer;font-size:13px;color:var(--gold)}
#empty{margin:auto;max-width:360px;text-align:center}
#busy{position:fixed;inset:0;display:grid;place-content:center;background:#100f0eec;z-index:12;gap:12px;text-align:center}
progress{accent-color:var(--gold);width:230px;height:7px}
#savebar progress{width:54px}
#link{margin-top:16px}
#link img{height:60px}
@media(max-width:1100px){.bar{margin-inline:9px}.bar button{padding:7px}.choice button{padding:5px 8px}header .muted,header .sep{display:none}header{gap:7px;padding:0 13px}}
@media(max-width:850px){aside{height:300px}header{height:auto;min-height:52px;flex-wrap:wrap;padding-block:8px}#counts{display:none}.bar{margin-bottom:7px}}
#drafts{background:var(--bg);color:var(--paper);padding:0;border:1px solid #514638;border-radius:14px;
  width:min(1220px,96vw);max-height:94dvh;overflow:auto}
#drafts::backdrop{background:#090807dc}
#drafts .row{padding:14px 20px;flex-wrap:wrap}
#drafts .row:first-child{border-bottom:1px solid var(--line)}
#drafts button{padding:8px 12px;background:var(--lift)}
#drafts h2{font:23px Georgia,serif;margin:0}
#draftGrid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(350px,1fr)}
#draftImage{display:grid;place-items:center;background:#0c0b0a;min-height:50vh}
#draftImage img{width:100%;height:min(72vh,840px);object-fit:contain}
#draftBody{padding:22px;min-width:0;overflow-wrap:anywhere}
#draftBody .row{padding:12px 0 0}
#draftBody textarea{width:100%;min-height:102px;resize:vertical}
#draftBody p{margin:8px 0 16px}
#draftBody button[aria-pressed=true]{color:var(--gold);box-shadow:inset 0 0 0 1px var(--gold)}
#drafts #approve{background:var(--gold);color:#201708;font-weight:600}
#drafts button:disabled{opacity:.5;cursor:default}
#draftIssue{color:#ffbb9d}
#draftStatus{padding:0 20px 16px}
#draftStatus:empty{display:none}
@media(max-width:760px){#draftGrid{display:block}#draftImage{min-height:0}#draftImage img{height:35vh}}
</style></head><body><header><svg class="logo" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M13 8a3 3 0 1 1 4 3q-1 .4-1 2v2M16 15 3 23q-2 2 1 2h24q3 0 1-2Z"/></svg><strong>Wardrobe</strong><select id="person" aria-label="Profile"></select><small id="counts"></small><div class="spacer"></div>
<button id="reviewDrafts" disabled>Review drafts</button><button id="add">+ From Sets</button><button id="random">Random</button><button id="exit">Close</button></header>
<main><aside><label class="tools"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input type="search" placeholder="Find an outfit or color" aria-label="Find an outfit or color" id="search"></label>

<div class="bar"><select id="color" aria-label="Color"></select><select id="kind" aria-label="Outfit type"></select></div>
<div class="bar"><select id="state" aria-label="Collection"><option value="">All outfits</option><option value="game">After Hours</option><option value="favorite">Favorites</option><option value="planned">Want to use</option><option value="used">Already used</option><option value="unwritten">Needs text</option></select><button id="clear">Clear</button></div>
<nav id="list" aria-label="Outfits"></nav></aside>
<figure><div id="stageGrid"><div class="pinned" id="pinned" hidden><img alt=""><button></button></div>
<div id="stage"><img id="photo" alt="" tabindex="0" role="button" aria-label="Enlarge reference"><span id="err" hidden>Reference unavailable</span><progress id="loading" hidden></progress><span id="source"></span><button id="close">Close</button></div></div><div class="strip" id="views"></div></figure>
<article><div id="empty" hidden></div><div id="pane" hidden>
<div class="row"><div class="eyebrow" id="meta"></div><div class="tall"><button id="fav" aria-label="Favorite outfit" title="Favorite outfit"></button><button id="prev" aria-label="Previous outfit" title="Previous outfit (←)"></button><button id="next" aria-label="Next outfit" title="Next outfit (→)"></button></div></div>
<h1 id="title"></h1><div id="origin"></div><small id="reviewedSource" hidden></small><hr>
<div class="row"><h2>NovelAI</h2><div class="choice" id="length"><button id="quick">Quick</button><button id="standard">Standard</button><button id="detail">Detailed</button></div></div>
<textarea id="text" maxlength="1600" spellcheck="true" aria-label="Editable outfit description" placeholder="Write the outfit description for this length…"></textarea>
<div class="controls"><span id="words"></span><div class="spacer"></div><button id="reset">Reset text</button></div>
<button id="copy"></button><p id="hint" role="status"></p>
<div id="review"><select id="mark" aria-label="Story use"><option value="">No status</option><option value="planned">Want to use</option><option value="used">Already used</option></select><button id="pin">Compare</button></div>
<label id="notesLabel" for="notes">Chapter or scene notes</label>
<textarea id="notes" maxlength="4000" placeholder="Private notes, excluded from Copy"></textarea>
<details id="details"><summary>Edit name, type &amp; colors</summary><div class="mark">
<label>Outfit name<input class="field" id="name" maxlength="120"></label>
<label>Type<input class="field" id="type" maxlength="40" list="types"></label><datalist id="types"></datalist>
<label>Colors, separated by commas<input class="field" id="colors" maxlength="400"></label>
</div></details>
<div class="row" id="savebar"><span id="message" role="status"></span><progress hidden></progress><button id="discard">Revert</button><button id="save">Save outfit</button></div>
<div id="problem" role="alert" hidden></div>
<button id="link" hidden></button>
</div></article></main>
<dialog id="drafts" aria-labelledby="draftHeading">
<div class="row"><h2 id="draftHeading">Review outfit drafts</h2><span class="spacer"></span>
<small id="draftCount"></small><button id="endDrafts">Close review</button></div>
<div id="draftIntro" class="row">
<span id="draftInfo">Choose a fresh local outfit review (.json) for this Library. Only approved descriptions are saved.</span>
<input type="file" hidden id="draftFile" accept=".json,application/json"><button id="chooseDrafts">Choose report</button></div>
<div id="draftGrid" hidden>
<div id="draftImage"><img id="draftPhoto" alt="Outfit reference"></div>
<div id="draftBody"><div id="draftMeta" class="eyebrow"></div><h2 id="draftTitle"></h2>
<div id="draftViews" class="row"></div><p id="draftSource" class="muted"></p>
<label for="draftText">Suggested Standard description</label>
<textarea id="draftText" rows="4" maxlength="1600"></textarea>
<div class="muted" id="draftLabels"></div>
<details id="draftEdit"><summary>Correct type or colors</summary><div class="mark">
<label>Type<input class="field" id="draftKind" maxlength="40" list="types"></label>
<label>Colors, separated by commas<input class="field" id="draftColors" maxlength="400"></label>
</div></details>
<p class="muted" id="draftNotes"></p>
<small id="draftKeep"></small>
<div class="row"><button id="approve">Approve &amp; save</button><button id="skip">Skip</button></div>
</div></div>
<div id="draftStatus" role="status"><progress id="draftBusy" hidden></progress> <span id="draftActivity"></span><span id="draftIssue" role="alert"></span></div>
</dialog>
<div id="busy"><span>Opening Wardrobe…</span><progress></progress></div>`;
  // Render against a separate document so Library shortcuts and styles cannot leak into the editor.
function wardrobe(doc,api) {
  const $=id=>doc.getElementById(id), win=doc.defaultView;
  const el=(tag,cls,text)=>{const node=doc.createElement(tag);if(cls)node.className=cls;if(text)node.textContent=text;return node};
  const opt=(value,text)=>{const o=el('option','',text);o.value=value;return o};
  const pressed=(b,v)=>b.setAttribute('aria-pressed',String(!!v));
  const fields=['title','kind','colors','quick','standard','detail','favorite','status','notes'];
  const lengths=['quick','standard','detail'],list=$('list'),txt=$('text'),problem=$('problem');
  const message=(s='')=>{problem.textContent=s;problem.hidden=!s};
  const hint='Paste into your existing scene instruction.';
  const titleCase=v=>v.trim().replace(/\bgrey\b/ig,'Gray').replace(/\b\w/g,s=>s.toUpperCase());
  const people=new Map(api.people.map(c=>[c.id,c.name]));
  const bySet=new Map(api.sets.map(s=>[s.id,s]));
  const who=t=>people.get(t.owner)||'Missing profile';
  let items=[],available=[],shown=[],t=null,base=null,mode='standard',view=0,adding=false,pin=null,dirty=false,saving=false;
  const tags=x=>[x.kind,...(x.tags||[])];
  const validPhotos=x=>x.photos.map(p=>{
    const reviewed=x.outfit_review?.sources.some(s=>s.mid===p.mid);
    if(reviewed&&!bySet.get(x.sid)?.media_ids.includes(p.mid))return null;
    return api.photo(p,x.owner,reviewed);
  }).filter(Boolean);
  const statusLabels={planned:'Want to use',used:'Already used'};
  function fill(id,values,label){
    const node=$(id),prior=node.value;
    node.replaceChildren(opt('',label),...[...new Set(values)].filter(Boolean).sort().map(v=>opt(v,v)));
    if([...node.options].some(o=>o.value===prior))node.value=prior;
  }
  function choices(){
    const src=adding?available:items;
    fill('color',src.flatMap(x=>x.colors),'All colors');
    fill('kind',src.flatMap(tags),'All types');
    $('types').replaceChildren(...[...new Set(items.flatMap(tags))].sort().map(v=>opt(v,v)));
  }
  function drafts(){
    const used=new Set(items.map(x=>x.sid));
    const rules=[['Bikini',/bikini/i],['Cosplay',/cosplay|costume|cowgirl|nurse|spiderman|maid|halloween|santa/i],['Dress',/dress/i],['Lingerie',/lingerie|thong|panties|nightie|\bbra\b|underwear|corset/i],['Swimwear',/swimsuit|monokini|one piece/i],['Gym',/gym|yoga/i],['Top',/\btop\b|shirt/i],['Shorts',/shorts/i],['Skirt',/skirt/i],['Bodysuit',/bodysuit/i]];
    const colors=/\b(black|white|gray|grey|red|blue|green|yellow|purple|gold|silver|pink|brown|orange|beige|teal|cream|rainbow)\b/gi;
    available=api.sets.filter(s=>!used.has(s.id)).map(s=>{
      const photos=[...new Set([s.cover_media_id,...s.media_ids])].filter(mid=>mid&&s.media_ids.includes(mid)&&api.usable(mid,s.character_id)).slice(0,12).map(mid=>({mid,label:'Library'}));
      return {id:'',sid:s.id,owner:s.character_id,title:s.name,photos,kind:rules.find(r=>r[1].test(s.name))?.[0]||'Outfit',
        colors:[...new Set([...(s.colors||[]),...(s.name.match(colors)||[])].map(titleCase))],quick:'',standard:'',detail:'',notes:'',favorite:false,status:''};
    }).filter(x=>x.photos.length);
  }
  function matches(x){
    const person=$('person').value,color=$('color').value,kind=$('kind').value,state=$('state').value;
    const hay=[who(x),x.title,bySet.get(x.sid)?.name,...tags(x),...x.colors,x.game?'After Hours':'',x.notes,...lengths.map(m=>x[m])].join(' ').toLowerCase();
    return (!person||x.owner===person)&&(!color||x.colors.includes(color))&&(!kind||tags(x).includes(kind))&&
      (!state||(state==='game'?x.game:state==='favorite'?x.favorite:state==='unwritten'?!x.standard:x.status===state))&&
      $('search').value.toLowerCase().trim().replace(/\bgrey\b/g,'gray').split(/\s+/).every(w=>hay.includes(w));
  }
  function highlight(reveal){
    for(const b of list.querySelectorAll('button')){
      const active=shown[+b.dataset.index]===base;
      pressed(b,active);
      if(reveal&&active)b.scrollIntoView({block:'nearest'});
    }
  }
  function filter(prefer){
    shown=(adding?available:items).filter(matches).sort((a,b)=>who(a).localeCompare(who(b))||(a.rank||Infinity)-(b.rank||Infinity)||a.title.localeCompare(b.title,undefined,{numeric:true}));
    $('counts').textContent=shown.length+(adding?' available Sets':shown.length===1?' outfit':' outfits');
    $('prev').disabled=$('next').disabled=$('random').disabled=shown.length<2;
    list.replaceChildren();
    let last='';
    for(const [i,x] of shown.entries()){
      if(last!==x.owner){
        last=x.owner;const head=el('div','subject',who(x));head.append(el('span','',String(shown.filter(o=>o.owner===last).length)));list.append(head)
      }
      const btn=el('button','option');btn.dataset.index=i;
      const p=validPhotos(x)[0],img=el('img',p?.art?'model':'');img.alt='';img.loading='lazy';
      img.onerror=()=>img.style.visibility='hidden';
      if(p)img.src=p.thumb||p.src;
      const info=el('span'),label=[x.rank?'Rank '+x.rank:'',x.kind,statusLabels[x.status],x.game?'After Hours':''].filter(Boolean);
      info.append(el('b','',(x.favorite?'★ ':'')+x.title),el('small','',label.join(' · ')));
      btn.append(img,info);btn.onclick=()=>{if(base!==x&&canLeave())select(x)};list.append(btn);
    }
    if(!shown.length)list.append(el('div','subject','No matches'));
    select(shown.includes(prefer)?prefer:shown.includes(base)?base:shown[0],true);
  }
  function canLeave(){
    if(saving)return false;
    return !dirty||win.confirm('Discard your unsaved changes to this outfit?');
  }
  const filters=['search','person','kind','color','state'];
  function remember(){for(const k of filters)$(k).dataset.last=$(k).value}
  function clear(keepPerson=false){for(const k of filters)if(k!=='person'||!keepPerson)$(k).value='';remember()}
  function toggleAdd(on,prefer){
    adding=on;
    $('add').textContent=adding?'Back to outfits':'+ From Sets';
    $('state').hidden=adding;
    if(adding)drafts();
    clear(true);choices();remember();filter(prefer||available.find(x=>x.sid===api.sid))
  }
  function setView(i){
    view=i;
    const pics=validPhotos(t),p=pics[i],photo=$('photo');
    const wait=$('loading');
    wait.hidden=!p;
    photo.onload=()=>{wait.hidden=true};
    $('stage').classList.toggle('art',!!p?.art);
    $('err').hidden=!!p;photo.hidden=!p;
    $('source').textContent=p?.label||'';
    photo.alt=who(t)+' · '+t.title;
    photo.onerror=()=>{if(p?.thumb&&photo.src!==p.thumb){photo.src=p.thumb;return}wait.hidden=true;photo.hidden=true;$('err').hidden=false};
    if(p){photo.src=p.src;if(photo.complete)wait.hidden=true}else photo.removeAttribute('src');
    Array.from($('views').children).forEach((b,k)=>pressed(b,k===i));
    if(t.game)$('link').querySelector('small').textContent=p?.art&&pics.some(p=>!p.art)?'Return to photo':t.evidence;
  }
  function renderViews(){
    const pics=validPhotos(t);
    $('views').replaceChildren();
    for(const [j,p] of pics.entries()){
      const b=el('button',p.art?'view game':'view'),img=el('img');img.alt='';img.src=p.thumb||p.src;
      b.title=p.label+' · '+(j+1);b.setAttribute('aria-label',b.title);b.append(img);b.onclick=()=>setView(j);$('views').append(b);
    }
    const game=pics.find(p=>p.art);
    $('link').hidden=!game;
    if(game){
      const img=el('img');img.src=game.src;img.alt='';
      const info=el('span');info.append(el('span','eyebrow','After Hours'),el('b','',t.title),el('small'));
      $('link').replaceChildren(img,info,el('span','','↗'));
      $('link').onclick=()=>setView(pics[view]?.art?0:pics.indexOf(game));
    }
    if(pics.length<t.photos.length)message('A reference has changed or is unavailable. Check the remaining views before copying.');
    setView(0)
  }
  function count(){
    $('words').textContent=(txt.value.trim().match(/\S+/g)||[]).length+' words';
    $('copy').disabled=!txt.value.trim();
    $('reset').disabled=txt.value===(t?.original?.[mode]??base?.[mode]??'');
    txt.style.height='auto';txt.style.height=txt.scrollHeight+4+'px';
  }
  function switchMode(m){
    mode=m;
    txt.value=t[m]||'';
    lengths.forEach(k=>pressed($(k),m===k));
    $('hint').textContent=hint;count();
  }
  function dirtyState(){
    dirty=fields.some(k=>JSON.stringify(t[k])!==JSON.stringify(base[k]));
    $('save').disabled=saving||(!dirty&&!adding);
    $('discard').disabled=saving||!dirty;
    $('message').textContent=saving?'Saving…':dirty?'Unsaved changes':adding?'New outfit':'Saved';
    $('fav').textContent=t.favorite?'★':'☆';pressed($('fav'),t.favorite);
  }
  function select(x,reveal=false){
    base=x;dirty=false;message();
    $('empty').hidden=!!x;$('pane').hidden=!x;
    $('stage').hidden=$('views').hidden=!x;
    if(!x){t=null;$('empty').textContent=adding?'No available Sets match. Try another profile or clear the filters.':'No matching outfits. Clear the filters or use + From Sets to add an outfit.';return}
    t=structuredClone(x);
    $('meta').textContent=who(t)+(t.rank?'   /   Rank '+t.rank:adding?'   /   New outfit':'');
    $('title').textContent=t.title;
    $('origin').textContent=[t.kind,bySet.get(t.sid)?.name||t.source,t.game&&bySet.has(t.sid)?'After Hours':''].filter(Boolean).join(' · ');
    const evidence=t.outfit_review;
    $('reviewedSource').hidden=!evidence;
    if(evidence)$('reviewedSource').textContent='Reviewed '+evidence.checkedOn+' · '+evidence.code+' · '+evidence.label_source;
    $('mark').value=t.status||'';$('notes').value=t.notes||'';
    $('name').value=t.title;$('type').value=t.kind;$('colors').value=t.colors.join(', ');
    $('details').open=adding;
    $('save').textContent=adding?'Add outfit':'Save outfit';
    $('pin').disabled=!validPhotos(t).length;
    renderViews();switchMode(mode);dirtyState();highlight(reveal);
    doc.querySelector('article').scrollTop=0
  }
  $('fav').onclick=()=>{t.favorite=!t.favorite;dirtyState()};
  $('mark').onchange=()=>{t.status=$('mark').value;dirtyState()};
  for(const [id,key] of [['name','title'],['type','kind'],['colors','colors'],['notes','notes']]){
    $(id).oninput=()=>{const v=$(id).value;t[key]=key==='colors'?v.split(',').map(titleCase).filter(Boolean):v;dirtyState()};
  }
  for(const m of lengths)$(m).onclick=()=>switchMode(m);
  txt.oninput=()=>{t[mode]=txt.value;count();dirtyState()};
  $('reset').onclick=()=>{t[mode]=t.original?.[mode]??base[mode]??'';switchMode(mode);dirtyState()};
  $('discard').onclick=()=>select(base);
  $('save').onclick=async()=>{
    if(saving)return;
    if(!t.title.trim()||!t.kind.trim()){message('Enter a name and type.');$('details').open=true;return}
    saving=true;dirtyState();message();
    const bar=doc.querySelector('#savebar progress');bar.hidden=false;
    const start=Date.now(),clock=win.setInterval(()=>{$('message').textContent='Saving · '+Math.floor((Date.now()-start)/1000)+'s'},1000);
    doc.querySelector('main').inert=true;
    try{
      const row=await api.save(t);
      const i=items.indexOf(base);
      if(i<0)items.push(row);else items[i]=row;
      if(adding)toggleAdd(false,row);
      else {choices();remember();filter(row)}
    }catch(e){message(e.message)}
    finally{win.clearInterval(clock);bar.hidden=true;saving=false;doc.querySelector('main').inert=false;if(t)dirtyState()}
  };
  $('copy').onclick=async()=>{
    const v=txt.value,x=t;let ok=false;
    try{await win.navigator.clipboard.writeText(v);ok=true}
    catch{txt.focus();txt.select();try{ok=doc.execCommand('copy')}catch{}}
    if(x===t)$('hint').textContent=ok?'Copied. Paste into your scene instruction.':'Press Ctrl+C to copy the selected text.';
  };
  function unpin(){pin=null;$('pinned').hidden=true;$('pin').textContent='Compare';pressed($('pin'),false)}
  $('pin').onclick=()=>{
    if(pin)return unpin();
    const p=validPhotos(t)[view];if(!p)return;
    pin=t;$('pinned').hidden=false;
    const img=$('pinned').querySelector('img');img.src=p.src;img.alt=t.title;
    const b=$('pinned').querySelector('button');b.textContent=t.title+'  ×';b.onclick=unpin;
    $('pin').textContent='End comparison';pressed($('pin'),true);
    if(shown.length>1&&!dirty)step(1)
  };
  function step(dir){
    if(shown.length<2||!canLeave())return;
    select(shown[(shown.indexOf(base)+dir+shown.length)%shown.length],true)
  }
  $('prev').textContent='←';$('next').textContent='→';
  $('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1);
  $('random').onclick=()=>step(1+Math.floor(Math.random()*(shown.length-1)));
  function zoom(){const on=$('stage').classList.toggle('zoomed');$('photo').setAttribute('aria-label',on?'Close reference':'Enlarge reference')}
  $('photo').onclick=$('close').onclick=zoom;
  $('photo').onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();zoom()}};
  $('clear').onclick=()=>{if(canLeave()){clear();filter()}};
  $('add').onclick=()=>{if(canLeave())toggleAdd(!adding)};
  for(const k of filters)$(k).addEventListener(k==='search'?'input':'change',()=>{
    if(!canLeave()){$(k).value=$(k).dataset.last||'';return}
    remember();filter()
  });
  // Review uses only the report's checked references. A Set cover is never a fallback.
  const review=$('drafts'), wording=$('draftText'), reference=$('draftPhoto');
  let queue=null, index=0, accepted=0, reviewing=false, primaryDecoded=false, lastSaved=null;
  const current=()=>queue?.items[index];
  const edited=()=>!!current()&&(wording.value!==current().standard||
    $('draftKind').value!==current().kind||$('draftColors').value!==current().colors.join(', '));
  const leaveDraft=()=>!reviewing&&(!edited()||win.confirm('Discard the edited draft?'));
  function draftControls(){
    $('approve').disabled=reviewing||!primaryDecoded||reference.hidden||!wording.value.trim()||!$('draftKind').value.trim();
    for(const b of review.querySelectorAll('button:not(#approve)'))b.disabled=reviewing;
    wording.disabled=$('draftKind').disabled=$('draftColors').disabled=reviewing;
  }
  function releasePhoto(){
    if(reference.src)win.URL.revokeObjectURL(reference.src);
    reference.removeAttribute('src');reference.hidden=true;
  }
  function finishDrafts(){
    if(!leaveDraft())return;
    releasePhoto();queue=null;review.close();
    if(lastSaved){
      clear();$('person').value=lastSaved.owner;mode='standard';
      toggleAdd(false,lastSaved);lastSaved=null;
    }
  }
  async function reviewTask(label,action){
    if(reviewing)return;
    reviewing=true;draftControls();
    const start=Date.now(),show=()=>{$('draftActivity').textContent=label+' · '+Math.floor((Date.now()-start)/1000)+'s'};
    $('draftBusy').hidden=false;$('draftIssue').textContent='';show();
    const timer=win.setInterval(show,1000);
    try{await action()}
    catch(error){$('draftIssue').textContent=error.message}
    finally{
      win.clearInterval(timer);$('draftBusy').hidden=true;$('draftActivity').textContent='';
      reviewing=false;draftControls()
    }
  }
  const draftRequest=()=>({token:queue.token,index});
  async function showReference(view){
    const draft=current(),source=draft.sources[view];
    releasePhoto();
    [...$('draftViews').children].forEach((b,k)=>pressed(b,k===view));
    $('draftSource').textContent='Local outfit review · '+queue.checkedOn+' · '+draft.code+' · Photo '+source.mid.slice(0,8);
    const blob=await api.preview({...draftRequest(),view});
    reference.src=win.URL.createObjectURL(blob);
    try{await reference.decode()}
    catch{releasePhoto();throw Error('Reference unavailable. Skip this draft or load a fresh review.')}
    reference.hidden=false;
    if(view===0)primaryDecoded=true;
    if(!primaryDecoded)$('draftIssue').textContent='Open the primary photo before approving, or skip this draft.';
  }
  async function nextDraft(){
    releasePhoto();primaryDecoded=false;
    const d=current(),total=queue.items.length;
    $('draftIntro').hidden=!!d;$('draftGrid').hidden=!d;
    $('draftCount').textContent=d?(index+1)+' of '+total+' · '+accepted+' saved':'';
    if(!d){
      $('draftInfo').textContent=accepted+' saved · '+(total-accepted)+' skipped · '+queue.omitted+
        ' held or already described. '+(accepted?'Close review to see the saved wording.':'No changes saved.');
      $('endDrafts').textContent=accepted?'View saved outfit':'Close review';
      return;
    }
    $('draftMeta').textContent=d.person+' · Set · '+d.set_name;
    $('draftTitle').textContent=d.title;
    wording.value=d.standard;
    $('draftKind').value=d.kind;$('draftColors').value=d.colors.join(', ');
    $('draftEdit').open=false;$('draftEdit').hidden=d.existing;
    $('draftLabels').textContent=d.label_source+' · '+[d.kind,...d.colors].join(' · ');
    $('draftNotes').textContent=[...d.details,...d.notes].join(' ');
    $('draftKeep').textContent=d.existing?'Fills the blank Standard description only. Your name, labels, photos and other text stay as saved.':
      'Keeps the Set name and saves these labels and checked references. Use Library Undo to reverse approval.';
    $('draftViews').replaceChildren(...d.sources.map((s,i)=>{
      const b=el('button','',i?'Alternate '+i:'Primary');
      b.onclick=()=>reviewTask('Checking photo',()=>showReference(i));return b;
    }));
    review.scrollTop=0;
    await showReference(0);
  }
  $('draftKind').oninput=$('draftColors').oninput=draftControls;
  async function decide(decision){
    if(!current()||reviewing||(decision==='skip'&&!leaveDraft()))return;
    await reviewTask(decision==='approve'?'Saving description':'Skipping',async()=>{
      const choice={...draftRequest(),decision};
      if(decision==='approve'){
        choice.standard=wording.value;
        if(!current().existing){
          choice.kind=$('draftKind').value;
          choice.colors=$('draftColors').value.split(',').map(titleCase).filter(Boolean);
        }
      }
      const result=await api.decide(choice);
      if(result.item){
        const row=result.item, i=items.findIndex(x=>x.id===row.id);
        if(i<0)items.push(row);else items[i]=row;
        lastSaved=row;accepted++;
      }
      index++;await nextDraft();
    });
  }
  $('reviewDrafts').onclick=()=>{
    if(!canLeave())return;
    if(dirty)select(base);
    $('draftGrid').hidden=true;$('draftIntro').hidden=false;
    $('draftInfo').textContent='Choose a fresh local outfit review (.json) for this Library. Only approved descriptions are saved.';
    $('draftCount').textContent=$('draftIssue').textContent='';
    $('endDrafts').textContent='Close review';review.showModal()
  };
  $('chooseDrafts').onclick=()=>$('draftFile').click();
  $('draftFile').onchange=()=>{
    const file=$('draftFile').files[0];$('draftFile').value='';
    if(!file)return;
    reviewTask('Checking drafts',async()=>{
      if(file.size>2*1024*1024)throw Error('Choose a review under 2 MB.');
      let data;
      try{data=JSON.parse(await file.text())}catch{throw Error('Choose a valid JSON outfit review.')}
      queue=await api.drafts(data);
      index=accepted=0;
      $('endDrafts').textContent='Close review';
      await nextDraft();
    })
  };
  wording.oninput=draftControls;
  $('approve').onclick=()=>decide('approve');
  $('skip').onclick=()=>decide('skip');
  $('endDrafts').onclick=finishDrafts;
  review.oncancel=e=>{e.preventDefault();finishDrafts()};
  function close(){
    if(review.open){finishDrafts();return}
    if(canLeave())api.close()
  }
  $('exit').onclick=close;
  doc.addEventListener('keydown',e=>{
    if(review.open)return;
    if(e.key==='Escape'){e.preventDefault();if($('stage').classList.contains('zoomed'))zoom();else close();return}
    if(e.target.matches('textarea,input,select')||e.altKey||e.ctrlKey||e.metaKey)return;
    if(['ArrowRight','ArrowLeft'].includes(e.key)){e.preventDefault();step(e.key==='ArrowRight'?1:-1)}
  });
  win.addEventListener('resize',()=>{if(t)count()});
  $('copy').textContent='Copy outfit';
  $('person').append(opt('','All profiles'),...api.people.map(c=>opt(c.id,c.name)));
  $('person').value=api.owner||'';
  $('add').hidden=!api.sets.length;
  $('exit').hidden=!api.exit;
  const started=Date.now(),timer=win.setInterval(()=>{$('busy').firstChild.textContent='Opening Wardrobe · '+Math.round((Date.now()-started)/1000)+'s'},1000);
  api.open().then(data=>{
    items=data;
    $('reviewDrafts').disabled=false;
    const match=items.find(x=>x.sid&&x.sid===api.sid);
    if(!api.sid&&!items.some(x=>x.owner===api.owner))$('person').value='';
    if(api.sid&&!match&&api.sets.some(s=>s.id===api.sid))toggleAdd(true);
    else{choices();remember();filter(match)}

  }).catch(e=>{$('empty').hidden=false;$('empty').textContent=e.message;$('add').hidden=true;filters.forEach(k=>$(k).disabled=true);$('clear').disabled=true})
    .finally(()=>{win.clearInterval(timer);$('busy').hidden=true});
  return {close,dirty:()=>dirty||saving||reviewing||(review.open&&edited())};
}

  let session=null;
  async function request(action,body={}){
    const response=await fetch('/api/wardrobe/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Library-Wardrobe':'1'},body:JSON.stringify(body),signal:AbortSignal.timeout(60000)});
    if(response.status===404)throw Error('Update the Library companion and reopen Wardrobe.');
    if(response.ok&&action==='preview')return response.blob();
    const data=await response.json();
    if(!response.ok)throw Error(data.error||'Cannot access Wardrobe.');
    return data;
  }
  // One local request per Library revision. The query stays in this window.
  let index;
  const normalize=text=>text.toLowerCase().replace(/\bgrey\b/g,'gray');
  root.naiOutfitSearch=(lib,text)=>{
    if(!lib?.revision||!text)return null;
    if(index?.revision!==lib.revision){
      const current=index={revision:lib.revision};
      request('search').then(data=>{
        if(index!==current)return;
        if(data.revision!==current.revision){index=null;return;}
        current.rows=data.items.map(({sid,owner,words})=>({sid,owner,text:normalize(words.join(' '))}));
        if(root.getElementById('search').value.trim())
          root.naiReapplyCombinedFilters();
      }).catch(()=>{if(index===current)index=null;}); // Leave ordinary search available and retry on the next query.
    }
    if(!index.rows)return null;
    const words=normalize(text).trim().split(/\s+/);
    const matches=new Set();
    for(const {sid,owner,text:hay} of index.rows){
      const group=root.naiFindSet(sid,lib);
      if(group?.character_id===owner&&words.every(w=>hay.includes(w)))matches.add(sid);
    }
    return matches.size?matches:null;
  };
  root.naiOpenWardrobe=(sid=null)=>{
    const lib=root.naiGetLibrary();
    if(session||!lib)return;
    for(const popup of root.querySelectorAll(':popover-open'))popup.hidePopover();
    const owner=root.getElementById('characterSelect').value;
    const sets=lib.sets.filter(s=>(s.kind||'set')==='set'&&!s.in_purgatory);
    const usable=(mid,person)=>{
      const m=root.naiFindMedia(mid,lib);
      return m&&m.character_id===person&&!m.in_purgatory&&!m.in_review&&m.media_type!=='video';
    };
    const photo=(p,person,reviewed)=>{
      if(p.asset&&/^[a-f0-9]{64}$/.test(p.asset))return {src:'/api/wardrobe/assets/'+p.asset,art:p.label.startsWith('Model'),label:p.label};
      if(!p.mid||!usable(p.mid,person))return null;
      const m=root.naiFindMedia(p.mid,lib);
      if(p.sha&&m.sha256!==p.sha)return null;
      if(reviewed&&(m.reference_old||m.needs_replacement||m.flagged_for_removal||m.source?.organizer_pending))return null;
      const url=k=>root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(p.mid)+'/'+k,location.href));
      return {src:url('original'),thumb:url('thumb'),label:'Library photo'};
    };
    const dialog=document.createElement('dialog'),frame=document.createElement('iframe');
    dialog.style.cssText='position:fixed;inset:0;border:0;padding:0;margin:0;background:#141311;width:100vw;height:100dvh;max-width:none;max-height:none;';
    frame.style.cssText='width:100%;height:100%;border:none;display:block';
    frame.title='Wardrobe';
    let changed=false;
    const warn=e=>{if(session?.dirty()){e.preventDefault();e.returnValue=''}};
    const close=()=>{
      window.removeEventListener('beforeunload',warn);
      session=null;dialog.close();dialog.remove();
      if(changed)root.naiReloadLibrary?.()
    };
    const sync=data=>{if(data.revision!==lib.revision)changed=true;return data};
    session={close,dirty:()=>false};
    dialog.oncancel=e=>{e.preventDefault();session?.close()};
    frame.onload=()=>{
      if(!frame.contentDocument?.getElementById('busy'))return;
      session=wardrobe(frame.contentDocument,{owner,sid,people:lib.characters,sets,photo,usable,
        exit:true,close,
        open:async()=>sync(await request('open')).items,
        drafts:async report=>sync(await request('drafts',report)),
        preview:body=>request('preview',body),
        decide:async body=>sync(await request('decide',body)),
        save:async t=>sync(await request('save',t)).item
      });
      frame.focus()
    };
    frame.srcdoc=markup;
    dialog.append(frame);root.append(dialog);dialog.showModal();
    window.addEventListener('beforeunload',warn);
  };
  const button=document.createElement('button');
  button.type='button';button.id='naiWardrobe';button.textContent='Wardrobe';button.onclick=()=>root.naiOpenWardrobe();
  tools.querySelector('.glCommands').append(button);

  // The queue is a temporary view of one profile. No selection or generation
  // state lives in the Library grid, Wardrobe descriptions or card picker.
  const queueMarkup=`
  <style>
    *{box-sizing:border-box}
    :host{display:block;height:100%;--ink:#f7f2e9;--muted:#b6b1a8;--gold:#f0cb8e;--line:#3d3934;
      color:var(--ink);font:14px/1.4 "Segoe UI",sans-serif;color-scheme:dark}
    [hidden]{display:none!important}
    .queue{height:100%;display:flex;flex-direction:column;background:#141311;border-radius:14px;overflow:hidden}
    h1,h2,p{margin:0}h1{font-size:21px;letter-spacing:-.45px}h2{font-size:20px;overflow-wrap:anywhere}
    small,p,.summary{font-size:13px;color:var(--muted)}strong{font-weight:600}
    button,input,select{font:inherit;color:inherit;border:1px solid var(--line);border-radius:7px;
      background:#272521;padding:8px 12px;min-width:0}
    input,select{background:#161512;width:100%}
    button{cursor:pointer;font-weight:600;line-height:1.3}
    button:hover:enabled{background:#38342d;border-color:#79664a}
    :focus-visible{outline:2px solid var(--gold);outline-offset:-2px}
    button:disabled{opacity:.46;cursor:default}
    .primary,.primary:hover:enabled{background:var(--gold);color:#221c12;border-color:var(--gold)}
    .primary:hover:enabled{background:#ffe2b5}
    .plain{background:transparent;border-color:transparent;color:var(--muted)}
    .bar{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
    header,nav,footer,.subject{padding:16px 20px}
    .grow{flex:1;min-width:0}.grow>*{overflow-wrap:anywhere}
    #person{color:var(--gold);font-weight:600;margin-left:10px}
    #exit{font-size:22px;padding:3px 10px}
    nav{display:flex;gap:6px;padding-top:0;flex-wrap:wrap;border-bottom:1px solid var(--line)}
    nav button{padding:7px 10px;background:transparent;font-size:13px}
    nav b{padding-left:8px;color:var(--gold);font-variant-numeric:tabular-nums}
    [aria-pressed=true],button[aria-pressed=true]:hover{background:#382e1e;border-color:#b99863;color:#ffe4b4}
    main{display:grid;grid-template-columns:clamp(285px,26vw,386px) minmax(0,1fr);min-height:0;flex:1}
    aside,section{min-width:0;min-height:0;display:flex;flex-direction:column}
    aside{background:#1c1b18;border-right:1px solid var(--line)}
    .filters{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:14px}
    .filters input,.filters small{grid-column:1/-1}.filters select{font-size:13px;padding:7px}
    #list,#photos{min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-color:#5b564e transparent}
    #list{padding:0 8px 12px;flex:1}
    .source{display:flex;align-items:center;width:100%;gap:12px;padding:8px;
      border-color:transparent;text-align:left;margin-bottom:2px;background:transparent}
    .source img,.missing{width:54px;height:63px;border-radius:5px;object-fit:cover;flex:none;background:#111}
    .source strong,.source small{display:block;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
    .source small{font-weight:400;margin-top:3px}
    .source[aria-current=true]{background:#352e23;border-color:#8b724b}
    .state{font-size:12px;font-weight:600;color:var(--muted)}
    .state:before{content:"";display:inline-block;width:7px;height:7px;background:currentColor;margin-right:6px;border-radius:50%}
    [data-state=queued]{color:var(--gold)}[data-state=working]{color:#99c9ff}
    [data-state=review]{color:#d5bcff}[data-state=completed]{color:#95d9af}
    [data-state=blocked],.warn{color:#ffb5a7}[data-state=revision]{color:#ffbd85}
    .subject{display:grid;gap:10px;flex:none;padding-bottom:12px}
    .subject small{display:block;margin-top:3px}
    #notes{font-size:13px;color:var(--muted)}
    #instructions{display:block;width:100%;box-sizing:border-box;margin-top:4px;padding:6px 9px;font:inherit;
      color:inherit;background:#161512;border:1px solid var(--line);border-radius:7px;resize:vertical;max-height:14vh}
    #instructions:focus{outline:2px solid var(--gold)}
    #instructions[aria-invalid=true]{border-color:#ffb5a7}
    #variants span{border:1px solid var(--line);border-radius:6px;padding:3px 8px;font-size:13px}
    #history{font-size:13px;color:var(--muted)}
    summary{cursor:pointer;color:var(--gold);width:fit-content}
    #past{max-height:112px;overflow:auto;margin-top:5px}
    #past div{padding:4px 0;border-top:1px solid var(--line)}
    #photos{flex:1;padding:4px 20px 16px}
    .tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(158px,100%),1fr));gap:10px}
    .large .tiles{grid-template-columns:repeat(auto-fit,minmax(min(295px,100%),1fr))}
    .tile{display:flex;flex-direction:column;position:relative;min-width:0;padding:3px;
      text-align:left;background:#1c1b18;border-radius:10px;overflow:hidden}
    .tile img{width:100%;aspect-ratio:4/5;min-height:0;object-fit:contain;background:#0b0b0a;border-radius:7px}
    .large .tile img{height:clamp(210px,49vh,780px);aspect-ratio:auto}
    .large .tile{cursor:zoom-in}
    .tile span{font-weight:400;font-size:12px;padding:6px;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .tile b{position:absolute;top:10px;left:10px;min-width:24px;height:24px;line-height:22px;
      text-align:center;border-radius:6px;border:1px solid #ffffff99;background:#100f0dcc}
    .tile[aria-pressed=true],.tile.chosen{box-shadow:inset 0 0 0 2px var(--gold);border-color:var(--gold)}
    .tile[aria-pressed=true] b,.chosen b{background:var(--gold);color:#281e0d;border-color:var(--gold)}
    .more{margin:10px auto;display:block}.empty{padding:16px;color:var(--muted)}
    footer{border-top:1px solid var(--line);background:#1e1d1a}
    #notice{font-size:13px;overflow-wrap:anywhere}
    #pastCount{color:var(--gold)}
    #blocks{width:min(1100px,94vw);max-width:96vw;max-height:90dvh;color:var(--ink);background:#151412;
      border:1px solid var(--line);border-radius:12px;padding:0;overscroll-behavior:contain}
    #blocks::backdrop{background:#060503dc}
    #blocks header{position:sticky;top:0;z-index:1;background:#24211c;border-bottom:1px solid var(--line)}
    #blockedList{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(295px,100%),1fr));gap:12px;padding:14px}
    #blockedList article{min-width:0;padding:12px;background:#211f1b;border-radius:10px;overflow-wrap:anywhere}
    #blockedList .refs{display:grid;gap:6px;grid-template-columns:repeat(auto-fit,minmax(min(110px,100%),1fr));margin-top:10px}
    #blockedList .tile{cursor:zoom-in}
    #blockedList .tile img{height:clamp(150px,24vh,320px);aspect-ratio:auto}
    #showBlocks{color:var(--gold)}
    #progress{accent-color:var(--gold);width:100%;height:5px;display:block;margin-top:4px}
    #zoom{max-width:97vw;max-height:97dvh;border:1px solid var(--line);border-radius:10px;padding:6px;background:#12110f;cursor:zoom-out}
    #zoom::backdrop{background:#000c}#zoom img{max-width:92vw;max-height:88dvh;object-fit:contain;display:block}#zoom small{display:block;text-align:center;padding:4px}
    @media(max-width:900px){nav{gap:4px}nav button{font-size:12px;padding:6px}header,nav,footer,.subject{padding:10px 12px}
      nav{padding-top:0}.tiles{grid-template-columns:repeat(auto-fill,minmax(min(124px,100%),1fr))}#photos{padding:4px 12px}}
    @media(max-width:720px){main{display:flex}aside,section{width:100%}
      main[data-detail=true] aside,main[data-detail=false] section{display:none}#back{display:block}
      header p{display:none}header h1{font-size:17px}#person{display:block;margin:0}
      footer .grow{flex-basis:100%}.subject{gap:6px}.subject h2{font-size:16px}
      nav{flex-wrap:nowrap;overflow:auto}nav button{white-space:nowrap;flex:none}}
    @media(min-width:721px){#back{display:none}}
  </style>
  <div class="queue">
    <header class="bar">
      <div class="grow"><h1>Outfit queue <small id="person"></small></h1>
        <p>Save references locally. Nothing is generated or sent. <span id="pastCount" role="status"></span></p></div>
      <button id="showBlocks" hidden>Block history</button>
      <button id="refresh">Refresh</button><button id="exit" aria-label="Close outfit queue" title="Close">×</button>
    </header>
    <nav aria-label="Outfit status" id="states"></nav>
    <main id="work" data-detail="false">
      <aside>
        <div class="filters">
          <input type="search" id="query" placeholder="Find a Set or photo" aria-label="Find a Set or photo">
          <select id="kind" aria-label="Source"><option value="">All sources</option><option value="set">Sets</option><option value="solo">Solo photos</option></select>
          <select id="attempt" aria-label="Attempts">
            <option value="">All attempts</option><option value="new">Never queued</option><option value="prior">Previously queued</option>
            <option value="result">Current result</option><option value="blocked">Ever blocked in queue</option><option value="changed">Source changed</option>
          </select>
          <small id="summary"></small>
        </div>
        <div id="list" aria-label="Outfit sources"></div>
      </aside>
      <section>
        <div class="subject" id="detail">
          <div class="bar"><button id="back">‹ List</button><div class="grow"><h2 id="title"></h2><small id="info"></small></div>
            <span id="status" class="state"></span></div>
          <div class="bar" id="variants" hidden></div>
          <details id="history"><summary></summary><div id="past"></div></details>
          <p id="problem" class="warn"></p>
          <p id="photoLimit" hidden>The editor fits four photos plus the model. Choose four to avoid a separate review.</p>
          <div id="notes" hidden>
            <div class="bar"><label id="noteLabel" class="grow" for="instructions">Outfit instructions (optional)</label><span id="noteCount"></span></div>
            <textarea id="instructions" rows="2" dir="auto" placeholder="Don’t include the hat" aria-describedby="noteCount" autocomplete="off"></textarea>
          </div>
          <div class="bar" id="choose"><strong class="grow" id="picked"></strong><button id="all">Select all</button><button id="clear">Clear</button></div>
        </div>
        <div id="photos"></div>
      </section>
    </main>
    <footer class="bar">
      <div class="grow"><div id="notice" role="status"></div><progress id="progress" aria-label="Outfit queue" hidden></progress></div>
      <button id="cancel" class="plain" hidden>Cancel request</button>
      <button id="edit" hidden>Edit selection</button>
      <button id="next" class="primary" hidden>Review selection</button>
    </footer>
    <dialog id="blocks" aria-labelledby="blockedTitle">
      <header class="bar"><div class="grow"><h2 id="blockedTitle"></h2>
        <p>Each card is one blocked attempt. These are the references. No image came back. Later versions may have succeeded.</p></div>
        <button id="backToQueue">Back to queue</button></header>
      <div id="blockedList"></div>
    </dialog>
    <dialog id="zoom" aria-label="Full photo"><img alt=""><small>Click to close</small></dialog>
  </div>`;
  // A single solo is its own request. Never infer a Set from a matching name.
  root.naiOutfitTarget=ids=>{
    const lib=root.naiGetLibrary(),owner=root.getElementById('characterSelect').value;
    if(!lib||!ids.length)return;
    const groups=root.naiPhotoSets(ids[0],lib);
    if(!groups.length && ids.length===1){
      const m=root.naiFindMedia(ids[0],lib);
      if(m?.character_id===owner && m.media_type==='image' && m.in_all!==false)return {ids,sid:null};
    }
    const open=root.naiOpenGroupId?.();
    const matches=groups.filter(g=>{
      if(g.character_id!==owner||g.in_purgatory||g.under_review)return false;
      const members=new Set(g.media_ids);
      return ids.every(id=>members.has(id));
    });
    const target=matches.find(g=>g.id===open)||(matches.length===1&&matches[0]);
    if(target)return {ids,sid:target.id};
  };

  const states={available:'Available',queued:'Queued',working:'In progress',review:'Awaiting review',
    revision:'Needs changes',blocked:'Blocked',completed:'Complete',cancelled:'Cancelled'};
  const sourceKey=(sid,mid)=>sid?'set:'+sid:'solo:'+mid;
  const same=(a,b)=>a.length===b.length&&a.every((id,i)=>id===b[i]);
  const available=m=>m?.media_type==='image'&&!m.in_review&&!m.in_purgatory&&
    !m.flagged_for_removal&&!m.reference_old&&!m.needs_replacement&&!m.source?.organizer_pending&&
    /^[a-f0-9]{64}$/.test(m.sha256);
  const photoUrl=(id,size)=>root.naiVersionMediaUrl(new URL('/api/media/'+encodeURIComponent(id)+'/'+size,location.href));

  const currentResult=row=>!row.stale&&(row.status==='review'||row.status==='completed');
  // Read-only gallery indicators. Only the latest selection has per-photo hashes.
  // Never attach a historical event using its media_ids alone.
  function outfitFlags(lib,owner,data,held){
    const {items,past_outfits:pastMarks=[]}=data;
    const photos=new Map(),sets=new Map(),hidden=new Set(held.flatMap(g=>g.media_ids));
    const mark=(map,id,value)=>map.set(id,(map.get(id)||0)|value);
    for(const entry of items){
      if(entry.character_id!==owner||!['completed','review'].includes(entry.status)||
         typeof entry.stale!=='boolean'||!Array.isArray(entry.media_ids)||!entry.media_ids.length||
         !entry.hashes||Object.keys(entry.hashes).length!==entry.media_ids.length||
         (entry.set_id===null?entry.media_ids.length!==1:!entry.set_id))continue;
      const value=entry.status==='completed'?1:2;
      for(const mid of entry.media_ids){
        const m=root.naiFindMedia(mid,lib);
        if(!available(m)||m.character_id!==owner||hidden.has(mid)||m.sha256!==entry.hashes[mid])continue;
        const groups=root.naiPhotoSets(mid,lib);
        const active=groups.filter(g=>g.character_id===owner&&!g.in_purgatory&&!g.under_review);
        const solo=!groups.length&&m.in_all!==false;
        const source=entry.set_id===null?solo:active.some(g=>g.id===entry.set_id);
        // A former solo or moved reference is evidence of a past result only.
        // A stale entry still in its original context may have lost a file.
        if(entry.stale&&(source||(!active.length&&!solo)||groups.some(g=>g.id===entry.set_id)))continue;
        if(!entry.stale&&!source)continue;
        // Low two bits are current completion/draft, high two are historical.
        const flag=currentResult(entry)?value:value<<2;
        mark(photos,mid,flag);
        for(const g of active)mark(sets,g.id,flag);
      }
    }
    // Local marks are display evidence only. Never merge them into sourceRows or a request.
    const matched=new Set();
    for(const item of pastMarks){
      if(item.character_id!==owner||hidden.has(item.media_id)||!['completed','study'].includes(item.kind))continue;
      const m=root.naiFindMedia(item.media_id,lib);
      if(!available(m)||!m.stored_rel||m.id!==item.media_id||m.character_id!==owner||m.sha256!==item.sha256)continue;
      const groups=root.naiPhotoSets(m.id,lib);
      const active=groups.filter(g=>g.character_id===owner&&!g.in_purgatory&&!g.under_review);
      if(!active.length&&(groups.length||m.in_all===false))continue;
      const flag=item.kind==='completed'?16:32;
      matched.add(m.id);
      mark(photos,m.id,flag);
      for(const g of active)mark(sets,g.id,flag);
    }
    return {photos,sets,count:matched.size};
  }

  function galleryOutfits(){
    const grid=root.getElementById('grid'),person=root.getElementById('characterSelect'),virtual=root.naiVirtualGrid;
    if(!grid||!person||!virtual)return;
    const style=document.createElement('style');
    style.dataset.amber='';
    style.textContent=`
      #grid .naiOutfitFlag{position:absolute;z-index:4;top:29px;left:5px;display:flex;align-items:center;
        gap:2px;background:#121712ed;border:1px solid #91e6bc80;border-radius:5px;padding:1px 3px;
        color:#98f0bf;font:700 11px/1 system-ui;pointer-events:none}
      #grid .naiSetTile .naiOutfitFlag{top:5px;left:50%;transform:translateX(-50%)}
      #grid .naiOutfitFlag svg{width:15px;height:14px;display:block}
      #grid .naiOutfitFlag[data-draft]{color:#ffda90;background:#261c0ff2;border-color:#efbf6199}
      #grid .naiOutfitFlag[data-past]{border-style:dashed;background:#201f20f5}
    `;
    root.append(style);
    const selector='.tile[data-id],.naiSetTile[data-set-id]';
    const hanger='<svg viewBox="0 0 20 18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M7.5 5a2.5 2.5 0 1 1 3.5 2.3L10 8v1l8.5 5v1H1.5v-1L10 9"/></svg>';
    let state;
    const painted=new WeakMap();
    function paint(tile){
      const flags=state?.flags;
      const bits=(tile.dataset.setId?flags?.sets.get(tile.dataset.setId):flags?.photos.get(tile.dataset.id))||0;
      if((painted.get(tile)||0)===bits)return;
      painted.set(tile,bits);
      const old=tile.querySelector(':scope > .naiOutfitFlag');
      if(old){
        const suffix=' · '+old.getAttribute('aria-label');
        if(tile.title.endsWith(suffix))tile.title=tile.title.slice(0,-suffix.length);
        const name=tile.getAttribute('aria-label');
        if(name?.endsWith(suffix))tile.setAttribute('aria-label',name.slice(0,-suffix.length));
        old.remove();
      }
      if(!bits)return;
      const badge=document.createElement('span');
      const past=!(bits&3),local=!(bits&15);
      const value=local?bits>>4:past?(bits>>2)&3:bits&3;
      const label=local?(value===3?'Past outfit and past study':value===1?'Past outfit':'Past study'):
        (past?'Earlier outfit · Source changed':'Outfit')+' · '+
        (value===3?'Complete and draft ready for review':value===1?'Complete':'Draft ready for review');
      badge.className='naiOutfitFlag';badge.setAttribute('role','img');badge.setAttribute('aria-label',label);
      badge.toggleAttribute('data-past',past);badge.toggleAttribute('data-draft',!!(value&2));
      badge.innerHTML=hanger;
      if(past)badge.insertAdjacentHTML('beforeend','<svg viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>');
      badge.append((!local&&(value&1)?'✓':'')+(value&2?'✎':''));
      if(tile.hasAttribute('aria-label'))tile.setAttribute('aria-label',tile.getAttribute('aria-label')+' · '+label);
      tile.title+=' · '+label;tile.append(badge);
    }
    const repaint=()=>grid.querySelectorAll(selector).forEach(paint);
    function matches(s){
      return state===s&&person.value===s.owner&&root.naiGetLibrary()===s.lib&&s.lib.revision===s.revision;
    }
    function accept(s,data,held){
      if(!matches(s)||data.revision!==s.revision||data.previous_revision!==s.revision)return;
      s.flags=outfitFlags(s.lib,s.owner,data,held);
      repaint();
    }
    async function load(s){
      try{
        const data=await request('queue',{action:'list',character_id:s.owner});
        if(!matches(s)||data.revision!==s.revision)return;
        // The server already validates current results against the review list.
        // Recheck holds separately only for moved queue references.
        const check=data.items.some(i=>i.stale&&(i.status==='review'||i.status==='completed'));
        const held=check?(await root.naiOutfitRequest('/api/review-sets?character_id='+encodeURIComponent(s.owner))).sets:[];
        accept(s,data,held);
      }catch{/* A missing companion or failed read leaves the gallery unmarked. */}
    }
    function sync(){
      if(state&&matches(state))return;
      const lib=root.naiGetLibrary(),owner=person.value;
      state=null;repaint();
      if(!owner||!lib?.revision||!lib.characters.some(c=>c.id===owner))return;
      const s=state={owner,lib,revision:lib.revision};
      queueMicrotask(()=>{if(matches(s))load(s);});
    }
    // Keep cached and newly visible tiles in sync without re-rendering the grid.
    const render=virtual.render;
    virtual.render=function(key,items,options){
      sync();
      return render.call(this,key,items,{...options,onVisibleEntry(tile,entry){
        options.onVisibleEntry?.(tile,entry);
        paint(tile);
      }});
    };
    person.addEventListener('change',sync);
    sync();
    return (lib,owner,data,held)=>{
      if(lib!==root.naiGetLibrary()||owner!==person.value||lib.revision!==data.revision)return;
      state={owner,lib,revision:lib.revision,flags:outfitFlags(lib,owner,data,held)};
      repaint();
      return state.flags.count;
    };
  }
  const gallery=galleryOutfits();

  root.naiOpenOutfitQueue=(start={})=>{
    const owner=root.getElementById('characterSelect').value;
    let lib=root.naiGetLibrary();
    const person=lib?.characters.find(c=>c.id===owner);
    if(!person||root.getElementById('naiOutfitDialog'))return;
    for(const popup of root.querySelectorAll(':popover-open'))popup.hidePopover();
    const modal=document.createElement('dialog');
    modal.id='naiOutfitDialog';
    modal.setAttribute('aria-label','Outfit queue');
    modal.style.cssText='position:fixed;inset:0;margin:auto;padding:0;width:min(1640px,97vw);height:94dvh;max-width:none;max-height:none;border:1px solid #52493d;border-radius:14px;background:#141311;box-shadow:0 0 0 100vmax #050403cc;overflow:hidden';
    const host=document.createElement('div');
    host.style.height='100%';
    const view=host.attachShadow({mode:'open'});
    view.innerHTML=queueMarkup;
    modal.append(host);
    (root.getElementById('modalRoot')||root).append(modal);
    const el=id=>view.getElementById(id);
    const make=(tag,text='',cls='')=>{
      const node=document.createElement(tag);
      node.className=cls;node.textContent=text;
      return node;
    };
    const hint=(text,error=false)=>{
      el('notice').textContent=text;
      el('notice').classList.toggle('warn',error);
    };
    el('person').textContent=person.name;
    const drafts=new Map(),photos=new Map();
    let sources=[],current,mode='pick',filter='',busy=false,stale=false,saving=false,listLimit=60;
    let shownRevision=lib.revision,instructionLimit=0;
    const compact=matchMedia('(max-width:720px)');
    const showing=()=>current&&(!compact.matches||el('work').dataset.detail==='true');
    function close(){
      if(saving||!discard())return;
      window.removeEventListener('beforeunload',warn);
      compact.removeEventListener('change',actions);
      modal.close();modal.remove();
    }
    function discard(){
      return !drafts.size||window.confirm('Discard unsaved selections and instructions? Saved requests will stay in the queue.');
    }
    function warn(e){if(saving||drafts.size){e.preventDefault();e.returnValue=''}}
    el('exit').onclick=close;
    modal.oncancel=e=>{
      e.preventDefault();
      if(mode==='check'&&!saving)edit();
      else close();
    };
    modal.addEventListener('keydown',e=>e.stopPropagation());
    window.addEventListener('beforeunload',warn);
    compact.addEventListener('change',actions);
    function zoom(mid,archive){
      const box=el('zoom'),img=box.querySelector('img');
      img.alt=photos.get(mid)?.original_name||'Archived reference';
      img.src=archive||photoUrl(mid,'original');
      box.onclick=()=>box.close();
      box.onclose=()=>img.removeAttribute('src');
      box.showModal();
    }
    const blocks=el('blocks'),blockList=el('blockedList');
    el('backToQueue').onclick=()=>blocks.close();
    blocks.onclose=()=>blockList.replaceChildren();
    function blockHistory(records){
      const button=el('showBlocks');
      button.hidden=!Array.isArray(records);
      if(button.hidden)return;
      const rows=records.filter(r=>r.character_id===owner);
      button.textContent='Block history · '+rows.length;
      button.onclick=()=>{
        if(stale||busy||!sameLibrary())return;
        const requests=new Map(sources.filter(s=>s.entry).map(s=>[s.entry.id,s]));
        const eligible=new Set(sources.flatMap(s=>s.refs));
        el('blockedTitle').textContent=person.name+' · '+rows.length+' blocked '+(rows.length===1?'attempt':'attempts');
        blockList.replaceChildren();
        if(!rows.length)blockList.append(make('p','No blocks recorded for this profile.'));
        for(const row of rows){
          const source=requests.get(row.request);
          const card=make('article'),refs=make('div','','refs');
          const stage={input:'Input',output:'Output'}[row.stage];
          const caption=source?['Queue v'+row.version,row.variant,'Now '+(states[source.status]||'unavailable').toLowerCase()]:
            ['Studio archive',stage];
          card.append(make('strong',source?.title||row.title||'Outfit request'),make('p',caption.filter(Boolean).join(' · ')),refs);
          row.refs.forEach((ref,index)=>{
            const mid=ref?.media_id,archive=/^[a-f0-9]{64}$/.test(ref?.asset)?
              '/api/wardrobe/blocks/'+encodeURIComponent(owner)+'/'+ref.asset:null;
            const missing=make('small','Reference '+(index+1)+' unavailable');
            if(!archive&&(!eligible.has(mid)||photos.get(mid)?.sha256!==ref?.sha256)){
              refs.append(missing);return;
            }
            const tile=make('button','','tile'),image=make('img');
            image.alt='Reference '+(index+1);
            image.loading='lazy';image.decoding='async';
            image.onerror=()=>tile.replaceWith(missing);
            image.src=archive||photoUrl(mid,'thumb');
            tile.append(image);
            tile.onclick=()=>{if(sameLibrary())zoom(mid,archive)};
            refs.append(tile);
          });
          if(!row.refs.length)refs.append(make('small','No reference saved.'));
          blockList.append(card);
        }
        blocks.showModal();
        blocks.scrollTop=0;
      };
      function sameLibrary(){
        if(root.getElementById('characterSelect').value===owner&&lib===root.naiGetLibrary()&&shownRevision===lib.revision)return true;
        if(blocks.open)blocks.close();
        hint('The Library changed. Refresh the queue.',true);
        return false;
      }
    }
    function sourceRows(items,held) {
      const byKey=new Map(),heldIds=new Set(held.flatMap(g=>g.media_ids)),members=new Set(heldIds);
      photos.clear();
      for(const m of lib.media){
        if(m.character_id===owner && m.media_type==='image'&&!m.in_purgatory&&!m.in_review)photos.set(m.id,m);
      }
      function add(sid,mid,title,ids,cover){
        const key=sourceKey(sid,mid);
        const refs=ids.filter(id=>available(photos.get(id)));
        byKey.set(key,{key,sid,title,ids,refs,cover:refs.includes(cover)?cover:refs[0],
          kind:sid?'set':'solo',status:'available',saved:[],locked:!refs.length});
      }
      for(const group of lib.sets){
        if(group.character_id!==owner)continue;
        for(const id of group.media_ids)members.add(id);
        if((group.kind||'set')!=='set'||group.in_purgatory||group.under_review)continue;
        const order=group.id===root.naiOpenGroupId?.()?root.naiCardPickerOrder(group):group.media_ids;
        const ids=order.filter(id=>photos.has(id)&&!heldIds.has(id));
        if(!ids.length)continue;
        add(group.id,null,group.name||'Untitled Set',ids,group.cover_media_id);
      }
      for(const [id,m] of photos){
        if(m.in_all!==false&&!members.has(id))add(null,id,m.original_name||'Untitled photo',[id],id);
      }
      for(const entry of items){
        if(entry.character_id!==owner)continue;
        const key=sourceKey(entry.set_id,entry.media_ids[0]);
        if(!byKey.has(key)){
          // Keep the receipt without revealing a removed or newly held photo.
          add(entry.set_id,entry.media_ids[0],entry.set_id?'Unavailable Set':'Unavailable solo photo',[]);
        }
        const row=byKey.get(key);
        row.entry=entry;
        row.hadBlock=entry.status==='blocked'||entry.history?.some(event=>event.status==='blocked');
        if(entry.status!=='cancelled'){
          row.status=entry.status;
          const eligible=new Set(row.refs);
          row.stale=entry.stale||entry.media_ids.some(id=>!eligible.has(id)||entry.hashes[id]!==photos.get(id).sha256);
          if(!row.stale)row.saved=entry.media_ids;
          const canRevise=entry.status==='blocked'&&entry.change_required===true&&instructionLimit>0;
          row.locked ||= !canRevise&&!['queued','revision'].includes(entry.status);
        }
      }
      sources=[...byKey.values()];
      for(const s of sources)if(!s.refs.length&&s.status==='available')s.status='unavailable';
    }

    function stateLine(node,row){
      node.dataset.state=row.status;
      node.textContent=states[row.status]||'Unavailable';
    }
    // Each source has one current state. An alternative can succeed after a blocked attempt.
    let scope=[];
    function overview(){
      const query=el('query').value.trim().toLowerCase(),kind=el('kind').value;
      const attempt=el('attempt').value;
      scope=sources.filter(row=>{
        if((kind&&row.kind!==kind)||(query&&!row.title.toLowerCase().includes(query)))return false;
        switch(attempt){
          case 'new':return !row.entry;
          case 'prior':return !!row.entry;
          case 'result':return currentResult(row);
          case 'blocked':return row.hadBlock;
          case 'changed':return row.stale;
          default:return true;
        }
      });
      const counts=new Map([['',scope.length]]);
      for(const row of scope)counts.set(row.status,(counts.get(row.status)||0)+1);
      el('states').replaceChildren();
      for(const [key,text] of Object.entries({'':'All',...states,unavailable:'Unavailable'})){
        if(key==='cancelled'||(key==='unavailable'&&!sources.some(s=>s.status===key)))continue;
        const tab=make('button',key==='blocked'?'Blocked now':text);
        tab.dataset.status=key;
        tab.append(make('b',counts.get(key)||0));
        tab.onclick=()=>{filter=key;refilter()};
        el('states').append(tab);
      }
    }
    function matching(){
      return filter?scope.filter(row=>row.status===filter):scope;
    }
    function refilter(){
      listLimit=60;el('list').scrollTop=0;
      const rows=matching();
      if(!rows.includes(current)){
        current=rows[0];mode='pick';el('work').dataset.detail='false';detail();
      }
      list(rows);
    }
    el('query').oninput=el('kind').onchange=el('attempt').onchange=()=>{overview();refilter()};
    function thumbnail(mid){
      const img=make('img');
      img.alt='';img.loading='lazy';img.decoding='async';img.src=photoUrl(mid,'thumb');
      return img;
    }
    function summary(n){
      el('summary').textContent=n+' of '+sources.length+' sources'+(drafts.size?' · '+drafts.size+' unsaved':'');
    }
    function list(rows=matching()){
      for(const t of el('states').children)t.setAttribute('aria-pressed',String(t.dataset.status===filter));
      const box=el('list'),top=box.scrollTop;
      summary(rows.length);
      box.replaceChildren();
      if(!rows.length)box.append(make('div','No matching Sets or solo photos.','empty'));
      for(const row of rows.slice(0,listLimit)){
        const option=make('button','','source');
        option.dataset.key=row.key;
        option.setAttribute('aria-current',String(current===row));
        const label=make('div','','grow');
        const state=make('small','','state');
        stateLine(state,row);
        const meta=row.sid?'Set · '+row.refs.length+' eligible':'Solo photo';
        const note=row.stale?' · Source changed':row.entry?.status==='cancelled'?' · Cancelled':'';
        const info=make('small',meta+note);
        const flag=make('span',' · Unsaved','unsaved');
        flag.hidden=!drafts.has(row.key);
        info.append(flag);
        label.append(make('strong',row.title),info,state);
        option.title=row.title;
        option.append(row.cover?thumbnail(row.cover):make('div','','missing'),label);
        option.onclick=()=>{
          current=row;mode='pick';el('work').dataset.detail='true';
          box.querySelector('[aria-current=true]')?.setAttribute('aria-current','false');
          option.setAttribute('aria-current','true');
          hint('');detail();
          if(compact.matches)el('back').focus();
        };
        box.append(option);
      }
      if(rows.length>listLimit){
        const more=make('button','Show more','more');
        more.onclick=()=>{listLimit+=60;list(rows)};
        box.append(more);
      }
      box.scrollTop=top;
    }
    const baseline=row=>(row.saved.length||row.stale||row.sid)?row.saved:row.refs;
    const savedNote=row=>row.entry?.status==='cancelled'?'':row.entry?.instructions||'';
    const selected=()=>drafts.get(current.key)?.ids??baseline(current);
    const instructions=()=>drafts.get(current.key)?.instructions??savedNote(current);
    const noteKey=text=>text.trim().toLowerCase().replace(/\s+/g,' ');
    const unchanged=()=>current.status==='queued'&&!current.stale&&!drafts.has(current.key);
    function remember(row,ids,instructions){
      drafts.set(row.key,{ids,instructions,id:row.entry?.id,version:row.entry?.version,
        hashes:ids.map(id=>photos.get(id).sha256)});
    }
    function checkDrafts(){
      if(!drafts.size)return;
      const byKey=new Map(sources.map(row=>[row.key,row]));
      const conflicts=[];
      for(const [key,draft] of drafts){
        const row=byKey.get(key);
        const eligible=new Set(row?.refs);
        if(!row||row.locked||row.entry?.id!==draft.id||row.entry?.version!==draft.version||
           (!instructionLimit&&draft.instructions)||draft.ids.some((id,i)=>
             !eligible.has(id)||photos.get(id).sha256!==draft.hashes[i]))conflicts.push(key);
      }
      if(!conflicts.length)return;
      if(!confirm('Changed or unavailable drafts · '+conflicts.length+'. Discard only those drafts and keep the others?'))
        throw Error('Drafts kept. Refresh to resolve changed references before saving.');
      for(const key of conflicts)drafts.delete(key);
    }
    function choose(ids,note=instructions(),typing=false){
      if(same(ids,baseline(current))&&note===savedNote(current))drafts.delete(current.key);
      else remember(current,ids,note);
      hint('');
      const flag=el('list').querySelector('[aria-current=true] .unsaved');
      if(flag)flag.hidden=!drafts.has(current.key);
      summary(matching().length);
      if(typing)actions();else paint();
    }
    el('instructions').oninput=e=>choose(selected(),e.target.value,true);
    function actions(){
      const pick=mode==='pick',active=showing()&&!busy&&!stale;
      const enabled=active&&!current.locked;
      const field=el('instructions'),length=Array.from(field.value).length,over=length>instructionLimit;
      const required=!!current?.entry?.change_required&&!current.locked;
      const needsChange=required&&(!noteKey(field.value)||
        (current.status==='blocked'&&noteKey(field.value)===noteKey(savedNote(current))));
      field.required=required;
      el('noteLabel').textContent=required?'Outfit changes (required)':'Outfit instructions (optional)';
      field.readOnly=!enabled;
      field.setAttribute('aria-invalid',String(over));
      el('noteCount').classList.toggle('warn',over);
      el('noteCount').textContent=(over?'Shorten to save · ':'')+length+' / '+instructionLimit.toLocaleString();
      el('choose').hidden=!enabled||!pick||!current.sid;
      el('cancel').hidden=!active||!pick||current.entry?.status!=='queued';
      el('next').hidden=!enabled;
      el('edit').hidden=!enabled||pick;
      el('photoLimit').hidden=!current||selected().length<=4;
      if(!enabled)return;
      const ids=selected(),count=ids.length;
      el('clear').disabled=!count;
      el('all').disabled=count===current.refs.length;
      el('picked').textContent=count+' of '+current.refs.length+' selected';
      el('next').textContent=pick?'Review selection':unchanged()?'Done':
        current.status==='queued'?'Update queue':current.status==='revision'||required?'Queue revision':'Add to queue';
      el('next').disabled=!count||over||needsChange;
    }
    function paint(){
      if(current){
        const order=new Map(selected().map((id,i)=>[id,i+1]));
        for(const tile of el('photos').querySelectorAll('[aria-pressed]')){
          const n=order.get(tile.dataset.mid);
          tile.setAttribute('aria-pressed',String(!!n));
          tile.querySelector('b').textContent=n||'';
        }
      }
      actions();
    }
    function detail(){
      const box=el('photos');
      box.replaceChildren();box.scrollTop=0;
      el('detail').hidden=!current;
      el('instructions').value=current?instructions():'';
      el('notes').hidden=!instructionLimit||!current||(current.locked&&!instructions());
      if(!current){
        box.append(make('div','Choose a source to see its references.','empty'));actions();return;
      }
      const row=current,entry=row.entry;
      el('title').textContent=row.title;
      stateLine(el('status'),row);
      const count=row.refs.length,excluded=row.ids.length-count;
      const checking=mode==='check',large=checking||row.locked||(!row.sid&&!row.stale);
      const ids=checking||row.locked?selected():row.refs;
      el('info').textContent=checking?'Check the exact order · '+ids.length+' selected':
        !row.sid&&!count?'Solo photo · Reference unavailable':
        !row.sid?'Solo photo · Only this photo can be used':
        row.locked?ids.length+' saved references':count+' eligible photos'+(excluded?' · '+excluded+' unavailable':'');
      const history=el('history'),past=el('past');
      const events=entry?.history||[];
      history.hidden=!events.length;history.open=false;
      history.querySelector('summary').textContent='History · '+events.length+(entry?.status==='cancelled'?' · Last request cancelled':'');
      past.replaceChildren();
      const variants=el('variants'),latest=new Map();
      variants.replaceChildren();
      const labels={original:'Original',A:'Option A',B:'Option B',change:'Revision'};
      for(const event of events){
        if(event.status==='queued')latest.clear();
        if(labels[event.variant])latest.set(event.variant,event.status);
      }
      variants.hidden=latest.size<2;
      for(const [variant,status] of latest){
        const tag=make('span',labels[variant]+' · '+states[status]);
        tag.dataset.state=status;
        variants.append(tag);
      }
      for(const event of [...events].reverse()){
        const time=new Date(event.at);
        const when=Number.isNaN(time.getTime())?'':time.toLocaleString();
        past.append(make('div',[labels[event.variant],states[event.status]||'Unknown',event.media_ids.length+' selected',when].filter(Boolean).join(' · ')));
      }
      const problem=el('problem');
      problem.textContent=row.stale?'The saved references changed or became unavailable. '+(row.locked?'The request cannot be edited.':'Select the current photos again.'):
        !count?'No eligible photos. Check the source and its reference flags in the Library.':
        row.status==='blocked'?(row.locked?'Update Companion to request a changed outfit.':
          'Describe what to change. You can keep the selected photos. The blocked attempt stays in History.'):
        row.status==='revision'?'Choose references for the next attempt.':'';
      problem.hidden=!problem.textContent;
      box.classList.toggle('large',large);
      const tiles=make('div','','tiles');
      box.append(tiles);
      for(const mid of ids){
        const m=photos.get(mid),tile=make('button','','tile');
        tile.dataset.mid=mid;
        const name=m.original_name||'Photo';
        tile.title=large?'View full photo · '+name:name;
        const number=make('b',large?tiles.childElementCount+1:'');
        number.setAttribute('aria-hidden','true');
        const img=thumbnail(mid);
        tile.append(img,number,make('span',name));
        if(large){
          tile.classList.add('chosen');
          tile.onclick=()=>zoom(mid);
        }else{
          tile.setAttribute('aria-pressed','false');
          tile.onclick=()=>{
            const ids=selected();
            choose(ids.includes(mid)?ids.filter(id=>id!==mid):[...ids,mid]);
          };
        }
        tiles.append(tile);
      }
      paint();
    }
    el('all').onclick=()=>choose([...new Set([...selected(),...current.refs])]);
    el('clear').onclick=()=>choose([]);
    el('back').onclick=()=>{el('work').dataset.detail='false';actions();el('list').querySelector('[aria-current=true]')?.focus()};
    function edit(){
      mode='pick';hint('');detail();
    }
    el('edit').onclick=edit;
    el('next').onclick=()=>{
      if(!current||current.locked||busy||stale||el('next').disabled||!selected().length)return;
      if(mode==='pick'){
        mode='check';detail();
        hint('Check the selection before saving. Click a photo to inspect it.');
      }else if(unchanged()){
        edit();
      }else{
        const media_ids=selected().slice();
        submit({action:'queue',set_id:current.sid,media_ids,
          ...(instructionLimit?{instructions:instructions()}:{}),
          hashes:Object.fromEntries(media_ids.map(id=>[id,photos.get(id).sha256])),expected:current.entry?.version||0});
      }
    };
    el('cancel').onclick=()=>{
      const entry=current?.entry;
      if(!busy&&!stale&&entry?.status==='queued'&&confirm(drafts.has(current.key)?
        'Cancel this request and discard its unsaved changes? Its history will be kept.':'Cancel this queued request? Its history will be kept.'))
        submit({action:'cancel',id:entry.id,expected:entry.version});
    };
    function verifiedSave(data,body,ack){
      const cancel=body.action==='cancel',choice=cancel?current.entry:body;
      const status=cancel?'cancelled':'queued';
      const item=data.items.find(r=>r.character_id===owner&&r.set_id===choice.set_id&&
        (r.set_id!==null||r.media_ids[0]===choice.media_ids[0]));
      const id=ack?.id||current.entry?.id;
      const version=body.expected+1;
      if(!data.revision||!data.previous_revision||!item?.id||(id&&item.id!==id)||!same(item.media_ids,choice.media_ids)||
         item.media_ids.some(mid=>item.hashes[mid]!==choice.hashes[mid])||
         (item.instructions??'')!==(choice.instructions??current.entry?.instructions??'')||
         (!cancel&&item.stale))return null;
      if(item.version===version&&item.status===status)return item;
      // A status writer may advance this exact job, but a later selection is a different decision.
      if(ack&&!cancel&&item.version>version&&item.status!=='queued'){
        const events=item.history?.filter(h=>h.version>=version);
        if(events?.length===item.version-version+1&&events.every((h,i)=>h.version===version+i&&
           same(h.media_ids,choice.media_ids)&&(i?['working','review','revision','blocked','completed'].includes(h.status):h.status===status)))
          return item;
      }
      return null;
    }
    async function submit(body){
      const writing=body.action!=='list';
      const revising=body.action==='queue'&&current?.status==='blocked';
      const focus=current?.key||sourceKey(start.sid,start.ids?.[0]);
      const began=Date.now();
      el('pastCount').textContent='';
      busy=true;saving=writing;
      const progress=()=>hint((writing?'Saving request':'Checking references')+' · '+Math.floor((Date.now()-began)/1000)+'s');
      const timer=setInterval(progress,1000);
      progress();
      el('progress').hidden=false;
      el('work').inert=el('states').inert=el('refresh').disabled=true;
      el('exit').disabled=writing;actions();
      try{
        const sameOwner=()=>root.getElementById('characterSelect').value===owner;
        const changed='The Library changed. Refresh the queue.';
        let data,held,ack;
        const unverified='Could not verify the saved request. Refresh to check its current selection.';
        // The only write is outside the read loop. Acknowledged changes can race a local status update.
        if(writing){
          if(!sameOwner()||lib!==root.naiGetLibrary()||!shownRevision||lib.revision!==shownRevision)throw Error(changed);
          data=await request('queue',{character_id:owner,...body});
          if(!sameOwner())throw Error('This profile changed. Reopen the queue.');
          ack=verifiedSave(data,body);
          if(!ack)throw Error(unverified);
          drafts.delete(focus);
          if(lib===root.naiGetLibrary()&&lib.revision===shownRevision&&data.previous_revision===shownRevision){
            if(data.revision!==shownRevision){
              await root.naiApplyLibraryPatch({previous_revision:data.previous_revision,revision:data.revision,media:[],sets:[]});
              if(sameOwner()&&lib===root.naiGetLibrary()&&lib.revision===data.revision)
                root.naiAdvanceOutfitSelection?.(data.previous_revision,data.revision);
            }
          }
        }
        const synced=writing&&sameOwner()&&lib===root.naiGetLibrary()&&lib.revision===data.revision;
        const reads=synced?[]:(writing||stale)?[true]:[false,true];
        for(const reload of reads){
          if(!sameOwner())throw Error('This profile changed. Reopen the queue.');
          if(reload)await root.naiReloadLibrary();
          if(!modal.open)return;
          if(!sameOwner())throw Error('This profile changed. Reopen the queue.');
          lib=root.naiGetLibrary();
          const revision=lib?.revision;
          if(!revision)throw Error(changed);
          [data,held]=await Promise.all([
            request('queue',{character_id:owner,action:'list'}),
            root.naiOutfitRequest('/api/review-sets?character_id='+encodeURIComponent(owner))
          ]);
          if(!modal.open)return;
          if(sameOwner()&&lib===root.naiGetLibrary()&&lib.revision===revision&&data.previous_revision===revision&&
             data.revision===revision)break;
          if(reload||!sameOwner())throw Error((writing?'Saved. More updates arrived. ':'')+changed);
        }
        if(writing&&!synced&&!verifiedSave(data,body,ack))throw Error(unverified);
        if(held)heldSets=held.sets;
        shownRevision=data.revision;
        instructionLimit=data.instructions_limit||0;
        stale=false;
        sourceRows(data.items,heldSets);
        blockHistory(data.block_history);
        checkDrafts();
        if(body.action==='queue'&&!sources.some(row=>row.key===focus&&!row.stale))throw Error(unverified);
        const past=gallery?.(lib,owner,data,heldSets);
        el('pastCount').textContent=past?('Past outfits and studies · '+past+' '+(past===1?'photo':'photos')+' marked automatically'):'';
        current=sources.find(row=>row.key===focus);
        let message=writing?(body.action==='cancel'?'Request cancelled.':'Saved to the local queue.'):'';
        if(revising){
          if(filter==='blocked')filter='';
          message='Revision saved. The blocked attempt is still in History.';
        }
        if(!writing&&start.ids?.length){
          const row=current;
          if(row&&!row.locked&&start.ids.every(id=>row.refs.includes(id))){
            if(!same(start.ids,baseline(row)))remember(row,start.ids.slice(),savedNote(row));
          }else if(!row||!row.locked){
            current=null;
            message='The selection includes unavailable photos. Check the references again.';
          }
        }
        overview();
        const rows=matching();
        if(current&&!rows.includes(current))current=null;
        if(current)listLimit=Math.max(listLimit,rows.indexOf(current)+1);
        el('work').dataset.detail=String(!!current);
        if(!start.ids&&!start.sid)current ||= rows[0];
        else if(!current&&!message)message='This source is unavailable. Choose another Set or solo photo.';
        mode='pick';
        list(rows);detail();
        if(!writing)el('list').querySelector('[aria-current=true]')?.scrollIntoView({block:'nearest'});
        hint(message);
        start={};
      }catch(error){
        stale=true;
        hint(error.message||'Cannot check the queue. Refresh to try again.',true);
      }finally{
        clearInterval(timer);
        busy=saving=false;
        el('progress').hidden=true;
        el('work').inert=el('states').inert=stale;
        el('showBlocks').disabled=stale;
        el('refresh').disabled=el('exit').disabled=false;
        actions();
      }
    }
    let heldSets=[];
    el('refresh').onclick=()=>{if(!busy)submit({action:'list'})};
    modal.showModal();submit({action:'list'});
  };
  const queueButton=document.createElement('button');
  queueButton.type='button';queueButton.id='naiOutfitQueue';queueButton.textContent='Outfit queue';
  queueButton.onclick=()=>root.naiOpenOutfitQueue();
  tools.querySelector('.glCommands').append(queueButton);
  tools.addEventListener('beforetoggle',()=>{
    queueButton.hidden=!root.naiGetLibrary()?.characters.some(c=>c.id===root.getElementById('characterSelect').value);
  });
})();
