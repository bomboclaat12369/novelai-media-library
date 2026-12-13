'use strict';

let playLead = null;
let restPreview = false;
let morningDay = null;
let quickDay = null;
let morePacks = false;

const benefit = {
 efficiency:'Uses less energy at the Club.',
 service:'Helps turn Club visits into paid bookings.',
 loyalty:'Builds customer loyalty with each Club booking.',
 tips:'Earns more per Club booking.'
};
function cardBenefit(c) {
 return benefit[c.specialty] || specialties[c.specialty];
}
function playNav() {
 const main = [['play','Play'],['packs','Packs'],['collection','Collection']];
 const secondary = [['manage','Manage'],['saves','Saves & new career']];
 const links = rows=>rows.map(([id,name])=>'<button data-screen="'+id+'" '+(screen===id?'class="active" aria-current="page"':'')+'>'+name+'</button>').join('');
 return '<div class="main-links">'+links(main)+'</div><div class="more-links">'+links(secondary)+'</div>';
}
function manage() {
 const choices = {
  club:'Watch bookings, set prices and adjust tonight’s plan.',
  team:'Assign shifts, change cards and hire staff.',
  studio:'Cast a shoot and plan the production.',
  resort:'Reserve stays and handle guest requests.',
  expansion:'Add rooms and upgrade your venues.',
  phone:'Check your calendar, people, story and album.',
  reports:'Review earnings, costs and decisions.'
 };
 return '<div class="play-hub"><div class="eyebrow">Night '+save.day+'</div><h1>Manage</h1><div class="manage-grid">'+
 Object.entries(choices).map(([id,note])=>'<button data-screen="'+id+'"><strong>'+esc(navigation.find(n=>n[0]===id)[2])+'</strong><span>'+note+'</span></button>').join('')+
 '</div><div class="actions"><button class="ghost" data-screen="saves">Saves & backups</button><button class="ghost" data-action="new-career">New career</button></div></div>';
}

function lineupPreview(assignments, selected) {
 const resting=derived.suggested_rest||[];
 const rows=Object.keys(save.people).map(id=>{
  const worker=save.people[id],role=assignments[id],tired=restPreview&&resting.includes(id);
  const label=tired?'Rest tonight':assignmentNames[role];
  return '<button class="shift-person" data-action="preview-lead" data-owner="'+esc(id)+'" aria-pressed="'+(id===selected)+'"><span><strong>'+esc(person(id).name)+'</strong><small>'+esc(label)+'</small></span><span>'+Math.round(worker.energy)+' energy</span></button>';
 }).join('');
 let suggestion='';
 if(!save.night&&resting.length){
  const names=resting.map(p=>person(p).name).join(', ');
  suggestion='<div class="rest-offer"><p>'+esc(names)+(restPreview?' will rest tonight.':' could rest tonight because of low energy or limited space.')+' Your usual lineup returns tomorrow.</p><button class="ghost small" data-action="preview-rest">'+(restPreview?'Keep my lineup':'Use suggested lineup')+'</button></div>';
 }
 return '<div class="quick-lineup"><div class="lineup-heading"><h2>Tonight’s team</h2><button class="ghost small" data-screen="team">Edit team</button></div><div class="shift-list" data-scroll-key="play-lineup">'+rows+'</div>'+suggestion+'</div>';
}

function playPhoto(owner) {
 const c=card(save.people[owner].card), art=displayedArt(c.id);
 const available=!unrevealedDiscoveries().has(c.id)&&!boot.catalog.demo&&(art?.original_available??c.original_available);
 const side=faces[c.source]?selectedSide(c.id):null;
 const suffix=side?'&side='+side:art?.number?'&form='+art.number:'';
 const url='/game/api/image/'+encodeURIComponent(c.id)+'?original=1'+suffix;
 const illustrationArt=illustration(owner);
 const content=available?'<img class="booking-photo" data-venue-src="'+esc(url)+'" alt="'+esc(person(owner).name)+'">':
    illustrationArt?.image?'<img data-venue-src="'+esc(illustrationArt.image)+'" alt="'+esc(person(owner).name)+'">':
    '<span class="play-initial">'+esc(person(owner).name[0])+'</span>';
 return '<aside class="play-portrait"><div class="play-frame" data-venue-media-key="play-'+esc(available?url:owner)+'">'+content+'</div>'+
  '<div class="play-caption"><div><h2>'+esc(person(owner).name)+'</h2><small>'+esc(cardBenefit(c))+'</small></div>'+
  (available?photoButton(c,side,art?.number):'')+'</div></aside>';
}

function bossNotice(shift) {
 const active=Object.values(shift.meetings||{}).find(m=>m.boss&&!m.completed);
 const visit=active||shift.booking_history?.find(m=>m.boss);
 if(!visit)return '';
 const round=active?'Round '+Math.min(2,visit.finish_count+1)+' of 2':'Two rounds complete';
 return '<div class="boss-notice"><strong>♛ Boss client · '+esc(person(visit.owner).name)+'</strong>'+
  '<span>'+round+' · '+money(visit.base_value)+' total</span><small>Includes '+money(visit.boss.bonus)+' bonus · '+visit.boss.energy+' extra energy used</small></div>';
}
function morningSummary(report) {
 const cost=boot.packs.standard.price,canShop=save.pack_vouchers||save.cash>=cost+derived.recurring;
 return '<div class="eyebrow">Night '+report.day+' complete</div><h1 class="net-result">'+(report.profit<0?'−':'+')+money(Math.abs(report.profit))+' net</h1>'+
 '<p>'+money(report.revenue)+' earned · '+money(report.expenses)+' in costs</p>'+
 bossNotice(report)+'<div class="daily-balance">Cash now <strong>'+money(save.cash)+'</strong></div>'+
 (canShop?'<button class="primary play-next" data-screen="packs">Choose a pack →</button>':'<p>Keep '+money(derived.recurring)+' for the next night’s wages and upkeep.</p>')+
 '<div class="actions"><button class="'+(canShop?'ghost':'primary')+'" data-action="continue-planning">Plan night '+save.day+'</button>'+
 '<button class="ghost" data-action="last-report">Full report</button></div>';
}
function play() {
 const n=save.night,report=save.reports.at(-1),roles=n?.assignments||derived.assignments;
 const morning=!n&&report&&morningDay===report.day;
 const pending=pendingDecision();
 const owner=(pending?.worker&&save.people[pending.worker]?pending.worker:null)||
  (save.people[playLead]?playLead:null)||Object.keys(save.people).find(p=>!['rest','train'].includes(roles[p]))||Object.keys(save.people)[0];
 const blocked=derived.staffing_conflicts?.length&&!(restPreview&&derived.suggested_rest?.length);
 const trained=Object.values(roles).filter(r=>r==='train').length;
 let body;
 if(morning)body=morningSummary(report);
 else if(n){
  body='<div class="eyebrow">Night '+save.day+' · '+money(n.revenue)+' earned</div>'+bossNotice(n)+
    (pending?opportunities():'<h1>'+(n.paused?'Night paused':'Doors open')+'</h1><p>'+n.served+' paid bookings so far</p>'+
     '<button class="primary play-next" data-action="quick-play">Play to next decision →</button>')+
    '<div class="actions"><button class="ghost" data-screen="club">Watch in the Club</button></div>';
 }else{
  const cost=derived.recurring+trained*15;
  const working=Object.keys(roles).some(id=>!['train','rest'].includes(roles[id])&&!(restPreview&&derived.suggested_rest.includes(id)));
  body='<div class="eyebrow">Night '+save.day+' · '+esc(derived.demand)+' demand</div><h1>Tonight at the Club</h1>'+
   '<p>Cash <strong>'+money(save.cash)+'</strong> · '+money(cost)+' in planned costs'+(trained?' including training':'')+'</p>'+
   (!working?'<p>Everyone is resting or training. You’ll still pay tonight’s costs.</p>':'')+
   (blocked?'<p>More staff than open positions. Adjust the lineup before playing.</p>':
    '<button class="primary play-next" data-action="quick-play">Play tonight →</button><small>Jump to the next decision or the night’s earnings.</small>')+
   (save.cash<derived.recurring?'<p>Cash is below wages and upkeep. <button data-screen="club" class="ghost small">See recovery options</button></p>':'')+
   '<div class="actions"><button class="ghost small" data-screen="club">Watch in the Club</button>'+
   (report?'<button class="ghost small" data-action="last-report">Last night · '+money(report.profit)+' net</button>':'')+'</div>';
 }
 return '<section class="illustrated-venue play-stage"><div class="play-plan">'+body+
  (morning?'':lineupPreview(roles,owner))+'</div>'+playPhoto(owner)+'</section>';
}

async function playAction(b) {
 const a=b.dataset.action;
 if(a==='quick-play'){
  if(busy||pendingDecision()||!b.isConnected)return true;
  b.disabled=true;
  quickDay=save.day;
  const body={day:quickDay};
  if(!save.night&&restPreview)body.rest=derived.suggested_rest;
  await act('next_choice',body);
  restPreview=false;
  return true;
 }
 if(a==='decision'&&screen==='play'){
  const day=save.day;
  if(busy||b.disabled||!b.isConnected)return true;
  b.disabled=true;
  await act('decision',{decision:b.dataset.decision,choice:b.dataset.choice});
  if(screen==='play'&&save.day===day&&quickDay===day&&save.night&&!pendingDecision())await act('next_choice',{day});
  return true;
 }
 if(a==='preview-lead')playLead=b.dataset.owner;
 else if(a==='preview-rest')restPreview=!restPreview;
 else if(a==='continue-planning')morningDay=null;
 else if(a==='last-report'){bookingReportDay=save.reports.at(-1)?.day;screen='reports';}
 else if(a==='toggle-packs')morePacks=!morePacks;
 else return false;
 render();
 return true;
}
