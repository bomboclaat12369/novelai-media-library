// Registered layers only. Never output a redrawn figure or alter an existing master.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const assert=require('node:assert/strict');
let sharp;
try{sharp=require('sharp')}catch{sharp=require(path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const json=b=>JSON.parse(b.toString().replace(/^\uFEFF/,''));
const id=s=>{assert(typeof s==='string'&&/^[a-z0-9][a-z0-9-]*$/.test(s),'Invalid subject or view');return s};
const local=file=>{
  const f=fs.realpathSync(file),rel=path.relative(process.cwd(),f);
  assert(!path.isAbsolute(rel)&&!rel.startsWith('..'),'File must be in this workspace');
  return f;
};
const bytes=file=>fs.readFileSync(local(file));
function source(ref) {
  const b=bytes(ref.file);
  assert(hash(b)===ref.sha256,'Source changed: '+ref.file);
  return b;
}
async function png(b) {
  const image=sharp(b,{limitInputPixels:32e6}),m=await image.metadata();
  assert(m.format==='png'&&!m.pages&&m.channels===4&&m.depth==='uchar'&&m.space==='srgb'&&(!m.orientation||m.orientation===1),'Expected native single 8-bit RGBA PNG');
  return {w:m.width,h:m.height,data:await image.raw().toBuffer()};
}
const equalSize=(a,b)=>assert(a.w===b.w&&a.h===b.h,'Canvas changed. Never rescale a fitted figure.');
function box(r,w,h) {
  assert(Array.isArray(r)&&r.length===4&&r.every(Number.isSafeInteger),'Invalid rectangle');
  const [x,y,a,b]=r;
  assert(x>=0&&y>=0&&a>0&&b>0&&x+a<=w&&y+b<=h,'Rectangle outside canvas');
  return (u,v)=>u>=x&&v>=y&&u<x+a&&v<y+b;
}
function torso(base,waist){
  const {x,top,bottom}=waist;
  assert([x,top,bottom].every(Number.isSafeInteger)&&x>0&&x<base.w-1&&top>0&&bottom>top&&bottom<base.h,'Invalid waist guide');
  const spans=new Map();
  for(let y=top;y<=bottom;y++){
    const visible=u=>base.data[4*(y*base.w+u)+3]>=128;
    let l=x,r=x;
    assert(visible(x),'Missing torso center');
    while(l>0&&visible(l-1))l--;
    while(r<base.w-1&&visible(r+1))r++;
    assert(l>0&&r<base.w-1&&r>l,'Cannot isolate torso');
    spans.set(y,[l,r]);
  }
  return spans;
}
async function loadBase(plan) {
  const file='.suite-private/art/locks/'+id(plan.subject)+'-'+id(plan.view)+'.json';
  const raw=bytes(file),reg=json(raw);
  assert(reg.subject===plan.subject&&reg.view===plan.view&&reg.base.sha256===plan.baseSha256,'Wrong or stale base for this character and view');
  assert(['trial','approved'].includes(reg.status)&&reg.decision?.trim(),'Missing base decision');
  const evidence=json(source(reg.record));
  assert((evidence.output?.sha256||evidence.sha256)===reg.base.sha256,'Decision record refers to different art');
  if(evidence.character)assert(evidence.character.toLowerCase()===reg.subject,'Wrong character record');
  if(evidence.view)assert(evidence.view===reg.view,'Wrong approval view');
  if(reg.status==='approved')assert(evidence.approved===true||evidence.approvedBy,'Missing explicit base approval');
  const holdsFile='.agents/skills/media-suite-character-likeness/references/revision-holds.json';
  const holds=fs.existsSync(holdsFile)?json(bytes(holdsFile)):{};
  assert(!holds[reg.base.sha256],'Base is on hold');
  const base=await png(source(reg.base));
  assert(base.w===reg.width&&base.h===reg.height,'Wrong native dimensions');
  const isHead=box(reg.head,base.w,base.h), contact=box(reg.contact,base.w,base.h);
  assert(reg.head[1]===0&&reg.head[3]<=reg.contact[1]&&reg.contact[1]+reg.contact[3]<=reg.waist.top,'Overlapping anatomy guides');
  assert(Number.isSafeInteger(reg.shoeTop)&&reg.shoeTop>reg.waist.bottom&&reg.shoeTop<base.h,'Invalid footwear guide');
  const spans=torso(base,reg.waist);
  return {reg,base,spans,holds,isHead,contact,registryHash:hash(raw)};
}
// A profile belongs to the base, never to the garment or proposed hairstyle.
// Native scanline boundaries include the face, but leave the actual hair editable.
function faceGuide(ctx,spec) {
  const {reg,base}=ctx,{protectedRows:rows,rootZones:zones}=spec;
  assert(spec.subject===reg.subject&&spec.view===reg.view&&spec.baseSha256===reg.base.sha256,'Stale facial contour');
  const [left,,width,bottom]=reg.head;
  assert(Array.isArray(rows)&&rows.length>=3&&rows.at(-1)[0]===bottom-1,'Guide must run through chin');
  const spans=new Map();
  let last;
  for(const row of rows){
    assert(Array.isArray(row)&&row.length===3&&row.every(Number.isSafeInteger),'Invalid face landmarks');
    const [y,l,r]=row;
    assert(y>=0&&y<bottom&&l>=left&&r<left+width&&l<r&&(!last||last[0]<y),'Invalid row on head');
    if(last)for(let v=last[0];v<y;v++){
      const t=(v-last[0])/(y-last[0]);
      spans.set(v,[Math.floor(last[1]+(l-last[1])*t),Math.ceil(last[2]+(r-last[2])*t)]);
    }
    last=row;
  }
  spans.set(bottom-1,last.slice(1));
  const inside=(x,y)=>{const s=spans.get(y);return !!s&&x>=s[0]&&x<=s[1]};
  assert(Array.isArray(zones)&&zones.length>=2,'Identify the existing roots on both sides');
  for(const z of zones){
    box(z,base.w,base.h);
    const [x,y,w,h]=z;
    for(let v=y;v<y+h;v++)for(let u=x;u<x+w;u++)
      assert(ctx.isHead(u,v)&&!inside(u,v)&&base.data[(v*base.w+u)*4+3]>=128,'Root anchor must be on existing hair outside face');
  }
  return {inside,zones};
}
function setupStyle(ctx,plan){
  const styles=plan.layers?.filter(l=>l.kind==='hairStyle')||[];
  const intent=plan.hairIntent;
  if(intent!=null)assert(['loose','restyle','retainRoots'].includes(intent),'Unknown hair intention');
  if(intent==='retainRoots')assert(!styles.length,'Choose restyle when replacing the crown');
  if(styles.length||intent==='loose'||intent==='restyle'){
    if(plan.layers)assert(styles.length===1,'Use one continuous registered front hairstyle');
    const {reg}=ctx;
    const raw=bytes('.suite-private/art/locks/'+reg.subject+'-'+reg.view+'-hair.json');
    ctx.guide=faceGuide(ctx,json(raw));ctx.guideHash=hash(raw);ctx.stylePixels=new Set();
    if(styles.length)assert(plan.layers.findLastIndex(l=>l.kind==='hairBehind')<plan.layers.indexOf(styles[0]),'Place background hair before the full style');
  }
}
function rootCoverage(guide,img){
  return guide.zones.map(([x,y,w,h])=>{
    let covered=0;
    for(let v=y;v<y+h;v++)for(let u=x;u<x+w;u++)
      if(img.data[(v*img.w+u)*4+3]>=128)covered++;
    assert(covered/(w*h)>=.7,'Missing hair over a registered root or temple at '+[x,y]+'. Check the actual hairstyle.');
    return covered;
  });
}
const kinds=['contact','fabric','surface','drape','shoes','accessory','hair','hairBehind','hairStyle'];
const fitKinds=['contact','fabric','surface'];
// Near-opaque values can occur throughout a painted face. Only allow antialiasing
// within four native pixels of clear, exterior-connected canvas.
function exterior(base){
  const {w,h,data}=base,open=new Uint8Array(w*h),queue=new Uint32Array(w*h);
  let end=0;
  function visit(i){
    // A nearly transparent antialias seam can isolate a clear pixel under an ear.
    // Use faint neighbors for connectivity only. Distances still start at zero alpha.
    if(!open[i]&&data[i*4+3]<=8){open[i]=1;queue[end++]=i}
  }
  for(let x=0;x<w;x++){visit(x);visit((h-1)*w+x)}
  for(let y=0;y<h;y++){visit(y*w);visit(y*w+w-1)}
  for(let n=0;n<end;n++){
    const i=queue[n];
    if(i%w)visit(i-1);
    if(i%w<w-1)visit(i+1);
    if(i>=w)visit(i-w);
    if(i<w*(h-1))visit(i+w);
  }
  const fringe=new Uint8Array(w*h);
  // Expand from clear boundary pixels, including diagonal and concave contours.
  for(let n=0;n<end;n++){
    const i=queue[n];
    if(data[i*4+3])continue;
    const x=i%w,y=Math.floor(i/w);
    if(x>0&&x<w-1&&y>0&&y<h-1&&!(data[4*(i-1)+3]||data[4*(i+1)+3]||
       data[4*(i-w)+3]||data[4*(i+w)+3]))continue;
    for(let dy=-4;dy<=4;dy++)for(let dx=-4;dx<=4;dx++){
      if(dx*dx+dy*dy<=16&&x+dx>=0&&x+dx<w&&y+dy>=0&&y+dy<h)fringe[i+dy*w+dx]=1;
    }
  }
  const edge=(x,y)=>fringe[y*w+x];
  edge.clear=(x,y)=>open[y*w+x]&&!data[4*(y*w+x)+3];
  return edge;
}
function paint(ctx,buf,layer,img){
  const {reg,base,spans,isHead,contact}=ctx;
  const {kind,regions}=layer;
  equalSize(img,kind==='shoes'&&ctx.extended?ctx.extended:base);
  const {w,h}=img;
  assert(kinds.includes(kind)&&layer.reason?.trim()&&Array.isArray(regions)&&regions.length,'Missing region, kind or reason');
  assert(layer.coversWaist===undefined||typeof layer.coversWaist==='boolean','Expected boolean coversWaist');
  if(layer.edgeBlend!==undefined)assert(kind==='hairBehind'&&typeof layer.edgeBlend==='boolean','Edge blending is only for background hair');
  if(layer.edgeBlend){ctx.edge??=exterior(base);ctx.blended??=new Set()}
  const contains=regions.map(r=>box(r,w,h));
  const fitted=fitKinds.includes(kind);
  if(kind==='surface')assert(['fit','shadow','support','exposure'].includes(layer.effect),'Describe the garment effect on the surface');
  if(kind==='hairStyle'){
    assert(ctx.guide,'Registered face guide required');
    ctx.roots=rootCoverage(ctx.guide,img);
  }
  let n=0,waistPixels=0;
  for(let y=0;y<h;y++){
    const span=spans.get(y);
    for(let x=0;x<w;x++){
      const j=(y*w+x)*4,opacity=img.data[j+3];
      const onTorso=span&&x>=span[0]&&x<=span[1];
      if(onTorso&&layer.coversWaist===true&&opacity!==255)
        throw Error('Incomplete fitted waist at '+[x,y]+'. Fit the print to both original edges.');
      if(!opacity)continue;
      n++;
      if(!contains.some(f=>f(x,y)))throw Error('Undeclared layer content at '+[x,y]);
      const protectedFace=ctx.guide?.inside(x,y);
      if(protectedFace&&kind==='hairStyle')continue;
      // Optional destination-over at the outer fringe only. Never modify source pixels.
      if(kind==='hairBehind'){
        const a=buf[j+3];
        // The facial contour rounds outwards. Only an exterior underlay can
        // show through its clear margin or antialias pixels, never front hair.
        if(protectedFace&&(!layer.edgeBlend||!(base.data[j+3]?ctx.edge(x,y):ctx.edge.clear(x,y))))continue;
        if(!a)img.data.copy(buf,j,j,j+4);
        else if(layer.edgeBlend&&a<240&&base.data[j+3]>0&&base.data[j+3]<240&&ctx.edge(x,y)){
          const under=opacity*(255-a),total=a*255+under;
          for(let c=0;c<3;c++)buf[j+c]=Math.round((buf[j+c]*a*255+img.data[j+c]*under)/total);
          buf[j+3]=Math.round(total/255);
          ctx.blended.add(j);
        }else continue;
        if(protectedFace)(ctx.faceUnderlay??=new Map()).set(j,buf.readUInt32LE(j));
        continue;
      }
      if(kind==='hairStyle'){
        if(isHead(x,y))ctx.stylePixels.add(j);
      }else{
        if(isHead(x,y))throw Error('Layer hits immutable head at '+[x,y]);
        if(y<reg.head[3]&&(kind!=='hair'||base.data[j+3]))throw Error('Use a registered hairstyle for hair across the crown');
      }
      if(kind==='contact'&&!contact(x,y))throw Error('Contact change outside fitted bust');
      if(kind==='shoes'&&y<reg.shoeTop)throw Error('Footwear cannot move legs');
      if(kind==='fabric'&&layer.coversWaist&&span&&!onTorso&&base.data[j+3]>=128)
        throw Error('Separate the fitted waist from arms at '+[x,y]);
      if(onTorso){
        if(kind==='fabric')waistPixels++;
        if(kind==='fabric'&&!layer.coversWaist)throw Error('Waist contact requires a fitted waist layer');
        if(kind==='contact')throw Error('Contact cannot change the waist');
      }
      // A fitted material changes color only, preserving every opacity and silhouette pixel.
      const old=buf[j+3];
      if(fitted&&!old)continue;
      const alpha=fitted?old:opacity+old*(1-opacity/255);
      const k=fitted?opacity/255:opacity/alpha;
      for(let c=0;c<3;c++)buf[j+c]=Math.round(img.data[j+c]*k+buf[j+c]*(1-k));
      buf[j+3]=Math.round(alpha);
    }
  }
  assert(n>0&&n<w*h,'Missing or flattened layer');
  if(layer.coversWaist)assert(kind==='fabric'&&waistPixels,'Expected fitted waist material');
  return {kind,pixels:n,waistPixels};
}
function audit(ctx,candidate) {
  const {base,isHead,spans}=ctx;
  equalSize(base,candidate);
  let headChanges=0,removed=0,changed=0,emptyHeadPixelsFilled=0,headFringe=0,styled=0,faceChanges=0;
  for(let j=0;j<base.data.length;j+=4){
    if(base.data.readUInt32LE(j)===candidate.data.readUInt32LE(j))continue;
    changed++;
    if(isHead((j/4)%base.w,Math.floor(j/4/base.w))){
      if(ctx.faceUnderlay?.get(j)===candidate.data.readUInt32LE(j)){
        if(base.data[j+3])headFringe++;else emptyHeadPixelsFilled++;
      }
      else if(ctx.guide?.inside((j/4)%base.w,Math.floor(j/4/base.w))){faceChanges++;headChanges++}
      else if(ctx.stylePixels?.has(j))styled++;
      else if(!base.data[j+3]&&candidate.data[j+3])emptyHeadPixelsFilled++;
      else if(ctx.blended?.has(j))headFringe++;
      else headChanges++;
    }
    if(candidate.data[j+3]<base.data[j+3])removed++;
  }
  return {headChanges,removed,changed,waistRows:spans.size,...(emptyHeadPixelsFilled?{emptyHeadPixelsFilled}:{}),
    ...(ctx.guide?{faceChanges,styledHeadPixels:styled,rootCoverage:ctx.roots,guide:ctx.guideHash}:{}),
    ...(ctx.faceUnderlay?{faceUnderlayPixels:ctx.faceUnderlay.size}:{}),
    ...(ctx.blended?{headFringe,blendPixels:ctx.blended.size}:{})};
}
async function render(plan) {
  const ctx=await loadBase(plan),{base,reg}=ctx;
  assert(Array.isArray(plan.layers)&&plan.layers.length,'Require separate registered layers');
  const extra=plan.shoeExtension??0;
  assert(Number.isSafeInteger(extra)&&extra>=0&&extra<=base.h*.15,'Invalid shoe extension');
  if(extra)assert(plan.layers.some(l=>l.kind==='shoes'),'Only shoes can extend the canvas');
  const current=Buffer.alloc(4*base.w*(base.h+extra)),layers=[];
  base.data.copy(current);
  ctx.extended={w:base.w,h:base.h+extra};
  const native=current.subarray(0,base.data.length);
  setupStyle(ctx,plan);
  let fit=null;
  for(const layer of plan.layers){
    assert(!ctx.holds[layer.sha256]&&layer.sha256!==reg.base.sha256,'Cannot use held or flattened art as a layer');
    if(!fitKinds.includes(layer.kind))fit??=Buffer.from(native);
    else assert(!fit,'Fit before hair, accessories or drape');
    const before=hash(current);
    const report=paint(ctx,current,layer,await png(source(layer)));
    assert(before!==hash(current),'Layer has no effect');
    layers.push({...report,sha256:layer.sha256});
  }
  fit??=Buffer.from(native);
  const stats=audit(ctx,{...base,data:native});
  if(extra){
    let shoePixels=0;
    for(let j=native.length+3;j<current.length;j+=4)if(current[j])shoePixels++;
    assert(shoePixels,'Shoe extension unused');
    stats.shoePixels=shoePixels;
    stats.shoeExtension=extra;
  }
  assert(!stats.headChanges&&!stats.removed&&(stats.changed||stats.shoePixels),'Requires an actual fit with intact identity');
  if(ctx.guide)assert(stats.styledHeadPixels>0,'New lengths leave the original hairstyle untouched');
  if(stats.emptyHeadPixelsFilled)assert(plan.layers.some(x=>x.kind==='hairBehind'),'Unexpected head overlap');
  for(let j=3;j<fit.length;j+=4)assert(fit[j]===base.data[j],'Fitted layer changed body geometry');
  return {reg,base,fit,current,canvas:ctx.extended,report:{...stats,layers,registry:ctx.registryHash,base:reg.base.sha256,
      subject:reg.subject,view:reg.view,baseStatus:reg.status,visualApproval:'pending'}};
}
async function encode(data,base){
  const pngBytes=await sharp(data,{raw:{width:base.w,height:base.h,channels:4}}).png().toBuffer();
  assert((await png(pngBytes)).data.equals(data),'Export changed pixels');
  return pngBytes;
}
async function verify(file,dir,write=false) {
  const raw=bytes(file),plan=json(raw);
  const {report,base,fit,current,canvas}=await render(plan);
  const folder=path.resolve(dir);
  if(write){
    const parent=local(path.dirname(folder));
    assert(parent===path.dirname(folder)&&folder.startsWith(path.resolve('.suite-private')+path.sep),'Use a fresh private directory');
    fs.mkdirSync(folder);
  }
  const receipt={...report,plan:hash(raw),files:{}};
  for(const [name,data,size] of [['fit.png',fit,base],['outfit.png',current,canvas]]){
    const output=path.join(folder,name);
    if(write)fs.writeFileSync(output,await encode(data,size),{flag:'wx'});
    const b=bytes(output),saved=await png(b);
    equalSize(saved,size);
    assert(saved.data.equals(data),name+' is not the exact build from the pinned base and layers');
    receipt.files[name]=hash(b);
  }
  const manifest=path.join(folder,'receipt.json');
  if(write)fs.writeFileSync(manifest,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
  assert.deepEqual(json(bytes(manifest)),receipt,'Stale receipt');
  return receipt;
}
// A pixel test can reject a fit. It cannot judge visual fidelity. Bind the
// reviewer's observations to this exact output and the references they saw.
function presentation(plan,r,assessment){
  assert(assessment?.outfit===r.files['outfit.png']&&assessment.fit===r.files['fit.png'],'Visual review must match both saved files');
  const hasHair=plan.layers.some(l=>['hairStyle','hair','hairBehind'].includes(l.kind));
  const hasGarment=plan.layers.some(l=>fitKinds.includes(l.kind)||l.kind==='drape');
  const checks=['identity','proportions','lightAndDark','displaySize','requestedDetails'];
  if(hasHair){
    assert(['loose','restyle','retainRoots'].includes(plan.hairIntent),'State whether this style actually keeps the original roots');
    if(plan.hairIntent!=='retainRoots')assert(r.styledHeadPixels>0&&r.faceChanges===0,'The new style must replace the original crown');
    checks.push('partToEnds','templesAndEars','toneAndVolume');
  }
  if(hasGarment)checks.push('cutAndFit','colorAndPrint','materialAndShadows');
  assert(Array.isArray(assessment.references)&&assessment.references.length,'Compare against the actual references');
  for(const ref of assessment.references){
    assert(ref.purpose?.trim()&&!Object.values(r.files).includes(ref.sha256),'Use an independent style reference');
    source(ref);
  }
  assert(assessment.unresolved?.length===0&&Array.isArray(assessment.unresolved),'Unresolved visual defects or missing details');
  for(const k of checks){
    const entry=assessment.observations?.[k];
    assert(entry?.pass===true&&typeof entry.note==='string'&&entry.note.trim(),'Missing or failed visual review: '+k);
  }
}
async function main([mode,arg,dir]) {
  if(mode==='inspect'){
    const ctx=await loadBase(json(bytes(arg)));
    const stats=audit(ctx,await png(bytes(dir)));
    console.log(JSON.stringify(stats));
    assert(!stats.headChanges&&!stats.removed,'Changed head or inward outline. Hold for diagnosis.');
    console.log('Diagnostic only. Unverified inputs cannot qualify as a fit.');
  } else if(mode==='present'){
    const assessment=json(bytes(arg));
    const r=await verify(assessment.plan,assessment.folder);
    presentation(json(bytes(assessment.plan)),r,assessment);
    console.log('Visual review recorded for the checked draft. User approval remains separate.');
  } else if(mode==='release'){
    const decision=json(bytes(arg));
    assert(decision.approved===true&&decision.approvalEvidence?.trim(),'User approval required for this exact outfit');
    const {receipt,plan,folder}=decision;
    const r=await verify(plan,folder);
    assert(r.baseStatus==='approved','Provisional body cannot be released');
    presentation(json(bytes(plan)),r,json(source(decision.presentation)));
    assert(receipt===hash(bytes(path.join(folder,'receipt.json'))),'Outfit changed after approval');
    assert(decision.sha256===r.files['outfit.png']&&decision.subject===r.subject&&decision.view===r.view,'Wrong outfit approval');
    assert(['face','head','body','waist','contact','edges'].every(k=>decision.review?.[k]===true),'Missing fit review');
    console.log(JSON.stringify({subject:r.subject,view:r.view,sha256:decision.sha256}));
  } else if(mode==='check'||mode==='build'){
    const r=await verify(arg,dir,mode==='build');
    console.log(JSON.stringify(r,null,2));
    console.log('Mechanical check only. Inspect fit.png without hair, then outfit.png. User approval is separate.');
  } else if(mode==='preflight'){
    const plan=json(bytes(arg)),c=await loadBase(plan);
    setupStyle(c,plan);
    console.log(c.reg.status,c.reg.base.sha256,c.spans.size,'waist rows',c.guide?.zones.length||0,'hair anchors');
  } else throw Error('Use preflight PLAN, inspect PLAN PNG, build PLAN NEW_DIR, check PLAN DIR, present ASSESSMENT or release DECISION');
}
if(require.main===module)main(process.argv.slice(2)).catch(e=>{console.error('HOLD:',e.message.slice(0,350));process.exitCode=1});
module.exports={verify,loadBase,render,paint,torso,audit,presentation};
