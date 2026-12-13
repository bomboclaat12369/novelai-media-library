// The original opens in its own dialog so the pack or album remains underneath.
let albumPhotoCards = [];
let photoView = null;
const photoDialog = document.createElement('dialog');
photoDialog.className = 'photo-dialog';
photoDialog.setAttribute('aria-label','Original photograph');
root.append(photoDialog);

function hasFavorite(photo) {
 return Object.hasOwn(save.favorite_photos || {}, photo);
}
function cardPhotos(c) {
 if (!save.owned[c.id] || boot.catalog.demo) return [];
 if (c.source === 'library') return c.original_available?[{media:c.id,label:c.name}]:[];
 const sideMap=derived[c.source+'s']?.[c.id];
 if (faces[c.source]) return Object.values(sideMap||{}).filter(f=>f.original_available&&f.media_id)
   .map(f=>({media:f.media_id,side:f.side,label:f.name,face:faces[c.source][f.side]}));
 return (evolutionOf(c.id)?.forms||[]).filter(f=>f.original_available&&f.media_id)
   .map(f=>({media:f.media_id,form:f.number,label:f.name,face:'Form '+f.number}));
}
function photoButton(c, side, form, index) {
 if (!cardPhotos(c).length) return '';
 return '<button class="photo-open" data-action="photo-open" data-card="'+escapeHTML(c.id)+'"'+
  (side?' data-side="'+side+'"':'')+(form?' data-form="'+form+'"':'')+
  (Number.isInteger(index)?' data-index="'+index+'"':'')+'>View photo</button>';
}
function openPhoto(trigger) {
 const {card:id,side,form,index}=trigger.dataset, pack=save.pending_pack;
 const fromPack=index!==undefined, hidden=unrevealedDiscoveries(), favoritesOnly=!fromPack && screen==='collection' && filter.status==='favorites';
 const entries=[];
 function include(c,slot,isNew,newPhotos){
  if(hidden.has(c.id))return;
  for(const art of cardPhotos(c)){
   if(!favoritesOnly||hasFavorite(art.media))entries.push({...art,id:c.id,slot,isNew,newPhoto:newPhotos?.includes(art.media)});
  }
 }
 if(fromPack){
  if(!pack||!pack.revealed?.includes(Number(index)))return;
  for(let i=0;i<pack.results.length;i++)if(pack.revealed.includes(i)){
   const row=pack.results[i];include(card(row.id),i,row.new,row.new_photos);
  }
 }else{
  const list=screen==='collection'&&albumPhotoCards.includes(id)?albumPhotoCards:[id];
  for(const key of list)include(card(key),null,save.last_pack_discoveries?.includes(key),save.last_pack_photos);
 }
 const match=e=>e.id===id&&(!fromPack||e.slot===Number(index));
 let selected=entries.findIndex(e=>match(e)&&(!side||e.side===side)&&(!form||e.form===Number(form)));
 if(selected<0)selected=entries.findIndex(match);
 if(selected<0)return;
 const scope=trigger.closest('dialog')||root;
 const selector=['card','side','form','index'].filter(k=>trigger.dataset[k]!==undefined)
    .map(k=>'[data-'+k+'="'+CSS.escape(trigger.dataset[k])+'"]').join('');
 photoView={entries,selected,fromPack,trigger,scope,selector:'[data-action="photo-open"]'+selector,
     x:window.scrollX,y:window.scrollY,modalTop:modal.scrollTop,dirty:false,token:boot.token,packId:pack?.id};
 photoDialog.showModal();
 drawPhoto();
 photoDialog.querySelector('[data-photo="close"]').focus({preventScroll:true});
}
function drawPhoto() {
 const v=photoView, e=v.entries[v.selected], c=card(e.id);
 const params=new URLSearchParams({original:'1'});
 if(e.side)params.set('side',e.side);
 if(e.form)params.set('form',e.form);
 const tag=e.newPhoto?(v.fromPack?'New photo':'New photo in last pack'):e.isNew?'New card':v.fromPack?'Extra copy':'';
 const previousFocus=photoDialog.querySelector(':focus')?.dataset.photo;
 photoDialog.innerHTML='<header><div><small>'+escapeHTML(person(c.owner).name)+(tag?' · '+tag:'')+'</small><h2>'+escapeHTML(e.label||c.name)+'</h2></div>'+
 '<button data-photo="close">'+(v.fromPack?'Back to pack':'Back')+'</button></header>'+
 '<div class="photo-stage"><img alt="'+escapeHTML(e.label||c.name)+'"></div>'+
 '<footer><div class="photo-paging"><button data-photo="prev" aria-label="Previous photo" '+(v.selected===0?'disabled':'')+'>←</button>'+
 '<span>'+(v.selected+1)+' / '+v.entries.length+(e.face?' · '+escapeHTML(e.face):'')+'</span>'+
 '<button data-photo="next" aria-label="Next photo" '+(v.selected+1===v.entries.length?'disabled':'')+'>→</button></div>'+
 '<div><button data-photo="zoom" aria-pressed="false">Actual size</button> <button data-photo="favorite"></button></div></footer>';
 const img=photoDialog.querySelector('img');
 img.onerror=()=>{const message=document.createElement('p');message.textContent='The original photo is unavailable.';img.replaceWith(message);photoDialog.querySelector('[data-photo="zoom"]').disabled=true;};
 img.src='/game/api/image/'+encodeURIComponent(e.id)+'?'+params;
 updateFavorite();
 const focus=previousFocus&&photoDialog.querySelector('[data-photo="'+previousFocus+'"]:not(:disabled)');
 (focus||photoDialog.querySelector('[data-photo="close"]')).focus({preventScroll:true});
}
function updateFavorite() {
 const active=hasFavorite(photoView.entries[photoView.selected].media), b=photoDialog.querySelector('[data-photo="favorite"]');
 b.textContent=active?'★ Favorited':'☆ Favorite';
 b.setAttribute('aria-pressed',String(active));
}
function movePhoto(step) {
 const next=photoView.selected+step;
 if(next>=0&&next<photoView.entries.length){photoView.selected=next;drawPhoto();}
}
function closePhoto() {
 const v=photoView;if(!v)return;
 photoView=null;photoDialog.close();photoDialog.replaceChildren();
 if(v.dirty)render();
 if(v.token!==boot.token||v.packId!==save?.pending_pack?.id)return;
 const target=v.trigger.isConnected?v.trigger:v.scope.querySelector(v.selector);
 target?.focus({preventScroll:true});modal.scrollTop=v.modalTop;window.scrollTo(v.x,v.y);
}
photoDialog.addEventListener('cancel',e=>{e.preventDefault();closePhoto();});
photoDialog.addEventListener('keydown',e=>{
 if(e.altKey||e.ctrlKey||e.metaKey)return;
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
  if(photoDialog.querySelector('.photo-stage.actual'))return;
  e.preventDefault();movePhoto(e.key==='ArrowLeft'?-1:1);
 }
});
photoDialog.addEventListener('click',async e=>{
 const button=e.target.closest('[data-photo]');if(!button)return;
 const action=button.dataset.photo;
 if(action==='close'){closePhoto();return;}
 if(action==='prev'||action==='next'){movePhoto(action==='prev'?-1:1);return;}
 if(action==='zoom'){
  const actual=photoDialog.querySelector('.photo-stage').classList.toggle('actual');
  button.textContent=actual?'Fit photo':'Actual size';button.setAttribute('aria-pressed',String(actual));return;
 }
 const view=photoView, art=view.entries[view.selected];
 button.disabled=true;
 await act('photo_favorite',{card:art.id,photo:art.media,favorite:!hasFavorite(art.media)},true);
 if(view===photoView){updateFavorite();button.disabled=false;}
});
