let phoneTab = 'calendar', phoneLead = null;
const deskRoles = {room:'Private room',lounge:'Lounge',train:'Training',rest:'Rest',studio:'Studio',resort:'Resort'};
const dateOffsets = [0,2,6];

function phoneButton(label,action,attrs='') {
 return '<button class="ghost small" data-action="'+action+'" '+attrs+'>'+esc(label)+'</button>';
}
function dateResult(receipt) {
 const shift = deskRoles[receipt.role], earned = money(receipt.earnings);
 return receipt.met ? shift+' · '+earned+' earned before the '+money(receipt.paid)+' fee'+(receipt.term==='album'?' and Standard pack voucher':'')
                    : shift+' · '+earned+' earned. The fee was missed.';
}
function phoneStrip() {
 const week=save.engagement, day=derived.week.date, last=save.reports.at(-1)?.engagement;
 if(save.night || week&&!day&&!last)return '';
 const title=last ? last.title+(last.met?' · '+money(last.paid)+' paid':' · missed')
     : week ? derived.week.routes[week.route].name : 'Who gets the weekend headline?';
 const sub=day ? (week.pending?'Tonight’s terms are booked.':day.recovery?'A makeup date is available from night '+day.due+'.':'Next date opens on night '+day.due+'.')
     : week?'Your week is filed in the phone.':'Back a regulars’ table or put a performer through rehearsal.';
 return '<section class="phone-strip"><div><strong>'+esc(title)+'</strong><small>'+esc(sub)+'</small></div><button class="ghost small" data-screen="phone">Open phone →</button></section>';
}
function termsCard(owner,route,term,offer,available) {
 const {shift,coverage}=derived.week.leads[owner], shifts=coverage[offer.role];
 const required=deskRoles[offer.role];
 const rules=offer.target ? 'Earn at least '+money(offer.target)+' from '+required.toLowerCase()+' work.' :
     offer.role==='train'?'Complete a training shift. Training costs $15 and uses the full shift.':'Work the signed '+required+' shift.';
 const attrs=' data-owner="'+esc(owner)+'" data-route="'+esc(route)+'" data-term="'+term+'"';
 let button='';
 if(available && save.phase==='prepare'){
  if(shifts)button=phoneButton('Book tonight · '+money(offer.fee)+(offer.voucher?' + voucher':''),'book-date',attrs+' data-shifts="'+esc(JSON.stringify(shifts))+'"');
 }
 const note=shifts===null?'Unavailable with the current reservations and coverage.':Object.keys(shifts).length
    ?'Tonight only: '+Object.entries(shifts).map(([p,r])=>person(p).name+' → '+deskRoles[r]).join(', ')+'.'
    :'Current assignment matches.';
 return '<article class="phone-offer"><small>'+esc(term==='album'?'Album deal':term==='stretch'?'Stretch fee':derived.week.routes[route].name)+'</small><h3>'+esc(offer.title)+'</h3><p>'+esc(rules)+'</p><p><b>'+money(offer.fee)+(offer.voucher?' + one Standard pack voucher':'')+'</b> on completion · '+esc(note)+'</p>'+button+'</article>';
}
function calendarPage() {
 const week=save.engagement, plan=derived.week;
 if(!week){
  const people=Object.keys(plan.leads);
  if(!people.includes(phoneLead))phoneLead=people.find(p=>plan.leads[p].shift==='lounge')||people[0];
  return '<h2>Choose a lead for the week</h2><p>There’s one headline date. Back one lead tonight, follow up two nights later, then play the weekend. You can start on a later night.</p><label>Lead <select id="phone-lead">'+people.map(p=>'<option value="'+esc(p)+'" '+(p===phoneLead?'selected':'')+'>'+esc(person(p).name)+' · '+deskRoles[plan.leads[p].shift]+'</option>').join('')+'</select></label><div class="phone-offers">'+plan.leads[phoneLead].routes.map(r=>termsCard(phoneLead,r,'standard',plan.routes[r].opening,true)).join('')+'</div>';
 }
 const stage=plan.date,route=plan.routes[week.route],lead=person(week.owner).name;
 const offsets=week.receipts[2]?.met===false?[...dateOffsets,7]:dateOffsets;
 const cards=offsets.map((offset,i)=>{
  const receipt=week.receipts[i],active=stage?.step===i,when=receipt?.day??(active?(week.pending?.day??Math.max(stage.due,save.day)):Math.max(week.start+offset,(week.receipts.at(-1)?.day||0)+1));
  const recovery=i>0 && week.receipts[i-1]?.met===false;
  const title=recovery?(i===1?'Rehearse a replacement set':'Play the makeup date'):route.dates[i];
  return '<li '+(active?'aria-current="step"':'')+'><small>Night '+when+' · '+(receipt?(receipt.met?'Completed':'Missed'):active?(week.pending?'Booked':save.day>=stage.due?'Ready to book':'Upcoming'):'Later')+'</small><strong>'+esc(title)+'</strong>'+(receipt?'<span>'+esc(dateResult(receipt))+'</span>':'')+'</li>';
 }).join('');
 let action='';
 if(stage && !week.pending){
  const available=save.day>=stage.due;
  action='<h3>'+(stage.recovery?'A way back in':available?'Choose tonight’s terms':'Coming up on night '+stage.due)+'</h3><div class="phone-offers">'+Object.entries(stage.terms).map(([t,v])=>termsCard(week.owner,week.route,t,v,available)).join('')+'</div>';
 } else if(week.pending){
  const offer=stage.terms[week.pending.term];
  action='<p>Booked for tonight · '+esc(deskRoles[offer.role])+' · '+money(offer.fee)+'. The fee depends on the shift actually worked.</p>';
 } else action='<p>Week complete · '+money(week.receipts.reduce((a,r)=>a+r.paid,0))+' in engagement fees.</p>';
 return '<h2>'+esc(route.name)+'</h2><p>'+esc(lead)+' · Night '+week.start+' through '+(stage?Math.max(week.start+offsets.at(-1),save.day):week.receipts.at(-1).day)+'</p><ol class="phone-dates">'+cards+'</ol>'+action;
}
function phonePeople() {
 const w=save.engagement;
 return '<h2>Your people</h2>'+Object.entries(save.people).map(([id,worker])=>{
  const involved=w?.owner===id, receipt=involved?w.receipts.at(-1):null;
  const covered=w?.receipts.filter(r=>r.covers.includes(id))||[];
  return '<article class="phone-contact"><h3>'+esc(person(id).name)+'</h3><p>'+deskRoles[derived.week.leads[id].shift]+' tonight · '+Math.round(worker.energy)+' energy</p>'+
   (covered.length?'<p>Covered for '+esc(person(w.owner).name)+' on night '+covered.at(-1).day+'.</p>':'')+
   (involved?'<p>'+esc(derived.week.routes[w.route].name)+' · '+(receipt?esc(dateResult(receipt)):'First date booked')+'</p>':'')+'</article>';
 }).join('');
}
function phoneAlbum() {
 const owner=save.collection_target, title=owner?person(owner).name+'’s collection':'Your collection';
 const hidden=unrevealedDiscoveries();
 const owned=Object.entries(save.owned).filter(([id])=>!hidden.has(id)&&(!owner||card(id).owner===owner));
 const latest=owned.reduce((day,[,item])=>Math.max(day,item.acquired_day||1),0);
 const picks=owned.filter(([,item])=>(item.acquired_day||1)===latest).slice(0,3);
 return '<h2>'+esc(title)+'</h2><p>'+owned.length+' distinct cards · '+save.pack_vouchers+' Standard pack vouchers</p>'+
  (picks.length?'<h3>Collected on night '+latest+'</h3><div class="actions">'+picks.map(([id])=>phoneButton(card(id).name,'inspect','data-card="'+esc(id)+'"')).join('')+'</div>':'')+
  '<div class="phone-orders"><button class="ghost small" data-screen="collection">Open collection →</button> '+
  (owner?phoneButton('Find a Spotlight pack','shop-spotlight','data-owner="'+esc(owner)+'"'):'<button class="ghost small" data-screen="packs">Visit pack shop →</button>')+'</div>';
}
function prizeName(gift) {
 return [gift.collectible,gift.name&&'Patricia · '+gift.name].filter(Boolean).join(' + ');
}
function storyKeepsake(preview=false,only=null) {
 return (derived.story_rewards||[]).filter(g=>only!==null?g.episode===only:preview||g.earned&&g.collectible).map(gift=>{
  const number=String(gift.episode+1).padStart(2,'0');
  const link=gift.earned?phoneButton('Reread scene','story-open','data-ep="'+gift.episode+'" data-para="0"'):'';
  let note=gift.earned?'Collected in this career.':'Mark scene '+number+' read to collect.';
  let wear='';
  if(gift.earned&&gift.outfit){
   if(derived.wardrobe[gift.owner]?.outfits.some(o=>o.id===gift.outfit&&o.unlocked)){
    wear=phoneButton('Open wardrobe','story-wardrobe','data-owner="'+esc(gift.owner)+'" data-outfit="'+esc(gift.outfit)+'"');
   }else note='Outfit reserved until Patricia joins the team.';
  }
  return '<section class="scene-keepsake '+(gift.earned?'earned':'')+'"><div class="bookmark-mark" aria-hidden="true">'+number+'</div>'+
   '<div><h3>Scene '+number+' · '+esc(prizeName(gift))+'</h3><p>'+esc(note)+'</p></div>'+link+wear+'</section>';
 }).join('');
}
function phone() {
 const bookings=save.contracts.filter(c=>c.status==='active'&&c.end>=save.day&&c.start<save.day+7);
 const signed=bookings.length?'<section class="phone-orders"><h3>Signed this week</h3>'+bookings.map(c=>'<p>Night '+c.start+'–'+c.end+' · '+esc(c.spec.name)+' · '+esc([c.owner,c.spec.costar].filter(Boolean).map(p=>person(p).name).join(' & '))+' <button class="ghost small" data-screen="'+c.department+'">View '+deskRoles[c.department]+'</button></p>').join('')+'</section>':'';
 return '<div class="phone-desk"><div class="pagehead"><div><div class="eyebrow">Night '+save.day+'</div><h1>Phone</h1></div><button class="ghost small" data-screen="club">Back to the Club</button></div><nav aria-label="Phone sections">'+['calendar','people','story','album'].map(t=>phoneButton(({calendar:'Calendar',people:'People',story:'Story',album:'Album'})[t],'phone-tab','data-tab="'+t+'" aria-pressed="'+(phoneTab===t)+'"')).join('')+'</nav>'+
 (phoneTab==='calendar'?calendarPage()+signed:phoneTab==='people'?phonePeople():phoneTab==='album'?phoneAlbum():'<h2>Original story</h2><p>Unlock the first selection by finishing a night or opening a pack. More selections open in source order as you play. Your reading place is saved with this career.</p>'+phoneButton('Open local reader','story-list')+storyKeepsake(true))+
 (phoneTab==='calendar'?'<section class="phone-orders"><h3>Routine nights</h3><p>Advance the live venues to the next decision. For this mode, choose how to handle private-room extras.</p>'+phoneButton(save.pass_routine_extras?'Private extras: pass automatically':'Private extras: ask me','toggle-orders')+' '+phoneButton('Play to next decision →','next_choice',pendingDecision()?'disabled':'')+' '+phoneButton('View night reports','phone-reports')+'</section>':'')+'</div>';
}
let readerRequest=0;
async function reader(ep=null, paragraph=0) {
 const seq=++readerRequest;
 const response=await fetch('/game/api/story'+(ep===null?'':'?episode='+ep),{headers:{'X-Game-Token':boot.token},cache:'no-store'});
 const data=await response.json();
 if(seq!==readerRequest)return;
 const close=phoneButton('Close','close-modal');
 let content='';
 if(data.status!=='ready'){
  content='<p>'+({missing:'The local story files are unavailable. Your reading credits are saved.',unverified:'The local files differ from the verified story. Reading is paused until the source matches.',locked:'This selection is still locked.'}[data.status]||'The reader is unavailable.')+'</p>';
 }else if(ep===null){
  const read=save.reading?.read||[], place=save.reading?.place;
  content=(place && data.episodes[place[0]]?phoneButton('Resume reading','story-open','data-ep="'+place[0]+'" data-para="'+place[1]+'"'):'')+
   (data.episodes.length?'<ol class="reader-list">'+data.episodes.map(item=>'<li>'+phoneButton(item.label,'story-open','data-ep="'+item.number+'" data-para="0"')+' <small>'+(read.includes(item.number)?'Read':'Unread')+(derived.story_rewards?.some(g=>g.episode===item.number)?' · Reward':'')+'</small></li>').join('')+'</ol>':'<p>Finish a night or open a pack to unlock the first selection.</p>')+'<small>'+data.episodes.length+' of '+data.total+' available</small>';
 }else{
  const item=data.episodes[ep],p=Math.max(0,Math.min(paragraph,data.paragraphs.length-1));
  await act('reading_place',{episode:ep,paragraph:p},true);
  if(seq!==readerRequest)return;
  const attrs='data-ep="'+ep+'" data-para="';
  content='<h3>'+esc(item.label)+'</h3><p class="reader-prose">'+esc(data.paragraphs[p])+'</p><div class="actions">'+(p?phoneButton('Previous','story-open',attrs+(p-1)+'"'):'')+'<small>Paragraph '+(p+1)+' of '+data.paragraphs.length+'</small>'+
   (p+1<data.paragraphs.length?phoneButton('Next paragraph','story-open',attrs+(p+1)+'"'):phoneButton(ep+1<data.episodes.length?'Mark read & continue':'Mark read','story-complete',attrs+p+'" data-next="'+(ep+1<data.episodes.length)+'"'))+'</div>';
 }
 modal.innerHTML='<div class="modal-head"><h2>Original story</h2>'+close+'</div><div class="phone-reader">'+content+'</div>';
 if(!modal.open)modal.showModal();
}
async function phoneAction(b,a) {
 const d=b.dataset;
 switch(a){
 case 'phone-tab':phoneTab=d.tab;render();break;
 case 'phone-reports':screen='reports';render();break;
 case 'toggle-orders':await act('routine_orders',{pass_extras:!save.pass_routine_extras});break;
 case 'book-date':await act('engagement',{owner:d.owner,route:d.route,term:d.term,shifts:JSON.parse(d.shifts)});break;
 case 'next_choice':await act(a);break;
 case 'story-list':await reader();break;
 case 'story-open':await reader(Number(d.ep),Number(d.para));break;
 case 'story-wardrobe':
  wardrobeSelection.set(d.owner,d.outfit);
  showWardrobe(d.owner);break;
 case 'story-complete':
  const gift=derived.story_rewards?.find(g=>g.episode===Number(d.ep));
  await act('reading_place',{episode:Number(d.ep),paragraph:Number(d.para),complete:true},true);
  if(gift&&!gift.earned&&derived.story_rewards.some(g=>g.episode===gift.episode&&g.earned)){
   modal.innerHTML='<div class="modal-head"><h2>Story reward earned</h2>'+phoneButton('Close','close-modal')+'</div>'+
    storyKeepsake(false,gift.episode)+ (d.next==='true'?phoneButton('Continue reading','story-open','data-ep="'+(Number(d.ep)+1)+'" data-para="0"'):phoneButton('Back to scenes','story-list'));
   break;
  }
  await reader(d.next==='true'?Number(d.ep)+1:null);break;
 default:return false;
 }
 return true;
}
