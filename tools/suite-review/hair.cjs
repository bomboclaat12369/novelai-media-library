// Private hairstyle proof. Apply a registered contextual edit only within
// positive strand, root and contact footprints. Checks reject edits, never
// clip around a face. No warping, feature transfer or automatic approvals.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const assert=require('node:assert/strict');
let sharp;
try{sharp=require('sharp')}catch{sharp=require(path.join(require('os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
function bytes(file){
 const p=fs.realpathSync(file),r=path.relative(process.cwd(),p);
 assert(!r.startsWith('..')&&!path.isAbsolute(r),'Use workspace files');
 return fs.readFileSync(p);
}
function pinned(ref){
 const b=bytes(ref.file);assert(hash(b)===ref.sha256,'Changed input: '+ref.file);return b;
}
const parse=b=>JSON.parse(b.toString().replace(/^\uFEFF/,''));
async function rgba(ref,w,h){
 const image=sharp(pinned(ref),{limitInputPixels:32000000}),m=await image.metadata();
 assert(m.format==='png'&&!m.pages&&m.channels===4&&m.depth==='uchar'&&m.space==='srgb'&&(!m.orientation||m.orientation===1),'Expected sRGB RGBA PNG');
 if(w){assert(m.width*h===m.height*w&&m.width>=w,'Wrong framing or resolution');image.resize({width:w,height:h,kernel:'lanczos3'})}
 const {data,info}=await image.raw().toBuffer({resolveWithObject:true});
 return {data,w:info.width,h:info.height};
}
function box(rect,base){
 assert(Array.isArray(rect)&&rect.length===4&&rect.every(Number.isSafeInteger),'Invalid rectangle');
 const [x,y,w,h]=rect;
 assert(x>=0&&y>=0&&w>0&&h>0&&x+w<=base.w&&y+h<=base.h,'Outside canvas');return rect;
}
// Each independently tapered strip follows the new hair in the editor's
// own coordinates. Edges are feathered into the unchanged surrounding scene.
function weights(strips,w,h){
 assert(Array.isArray(strips)&&strips.length,'Missing hair footprints');
 const out=new Float32Array(w*h);
 const ramp=d=>{const t=Math.max(0,Math.min(1,d));return t*t*(3-2*t)};
 for(const {reason,rows} of strips){
  assert(reason?.trim()&&Array.isArray(rows)&&rows.length>1,'Describe each strip');
  let prev;
  for(const row of rows){
   assert(row.length===4&&row.every(Number.isFinite),'Expected y, left, right, feather');
   const [y,l,r,f]=row;
   assert(Number.isInteger(y)&&y>=0&&y<=h&&l>=0&&l<=r&&r<=w&&f>=1,'Invalid hair bounds');
   if(prev){
    const [v,a,b,k]=prev;assert(y>v,'Hair rows out of order');
    for(let j=v;j<y;j++){
     const t=(j+.5-v)/(y-v),left=a+(l-a)*t,right=b+(r-b)*t,soft=k+(f-k)*t;
     const end=Math.min(rows[0][0]===0?soft:j+.5-rows[0][0],rows.at(-1)[0]-j-.5);
     for(let x=Math.floor(left);x<right;x++){
      const q=ramp(Math.min(x+.5-left,right-x-.5,end)/soft);
      out[j*w+x]=Math.max(out[j*w+x],q);
     }
    }
   }
   prev=row;
  }
 }
 return out;
}
function assemble(src,raw,plan){
 const [x,y,w,h]=box(plan.frame,src);
 assert(raw.w===w&&raw.h===h,'Frame mismatch');
 const matte=weights(plan.strips,w,h),data=Buffer.from(src.data);
 let changed=0;
 for(let v=0;v<h;v++)for(let u=0;u<w;u++){
  const i=v*w+u,t=matte[i]; if(t===0)continue;
  const j=((v+y)*src.w+x+u)*4,k=i*4;
  const a=src.data[j+3]*(1-t),b=raw.data[k+3]*t;
  if(t===1)raw.data.copy(data,j,k,k+4);
  else if(a+b){
   for(let c=0;c<3;c++)data[j+c]=Math.round((src.data[j+c]*a+raw.data[k+c]*b)/(a+b));
   data[j+3]=Math.round(a+b);
  }
  if(data.readUInt32LE(j)!==src.data.readUInt32LE(j))changed++;
 }
 assert(changed>0,'No hair change');
 const guards={};
 for(const label of ['leftEye','rightEye','skin','nose','mouth','chin','costume'])assert(Object.hasOwn(plan.visible,label),'Missing visible control: '+label);
 for(const [label,rect] of Object.entries(plan.visible)){
  const [l,top,r,d]=box(rect,src);let drift=0,final=0,overlap=0,opaque=0;
  assert(l>=x&&top>=y&&l+r<=x+w&&top+d<=y+h,'Control outside edit frame');
  for(let v=top;v<top+d;v++)for(let u=l;u<l+r;u++){
   const j=(v*src.w+u)*4,k=(v-y)*w+u-x;
   if(src.data[j+3]>=128)opaque++;
   if(matte[k])overlap++;
   if(data.readUInt32LE(j)!==src.data.readUInt32LE(j))final++;
   if([0,1,2].some(c=>Math.abs(raw.data[4*k+c]-src.data[j+c])>10))drift++;
  }
  assert(opaque>=r*d*.9,'Control covers background: '+label);
  assert(!overlap&&!final,'Review hair contact at '+label+' ('+overlap+' overlapping pixels)');
  guards[label]={area:r*d,rawRgbDeltaOver10:drift,finalRgbaChanges:final};
 }
 return {data,guards,changed};
}
async function run(mode,file,dir){
 assert(['build','check'].includes(mode),'Use build or check, a plan, and a private proof directory');
 const rawPlan=bytes(file),plan=parse(rawPlan);
 const holdsFile='.agents/skills/media-suite-character-likeness/references/revision-holds.json';
 const holds=fs.existsSync(holdsFile)?parse(bytes(holdsFile)):{};
 assert(!holds[plan.base.sha256]&&!holds[plan.edit.sha256],'Held input. Return to the clean source.');
 const base=await rgba(plan.base),[, ,w,h]=box(plan.frame,base);
 assert(plan.base.sha256!==plan.edit.sha256,'Need distinct sources');
 const raw=await rgba(plan.edit,w,h),result=assemble(base,raw,plan);
 const folder=path.resolve(dir);
 if(mode==='build'){
  assert(folder.startsWith(path.resolve('.suite-private')+path.sep)&&fs.realpathSync(path.dirname(folder))===path.dirname(folder),'Use a fresh private folder');
  fs.mkdirSync(folder);
  const png=await sharp(result.data,{raw:{width:base.w,height:base.h,channels:4}}).png().toBuffer();
  fs.writeFileSync(path.join(folder,'styled.png'),png,{flag:'wx'});
 }
 const output=bytes(path.join(folder,'styled.png')),saved=await sharp(output,{limitInputPixels:32000000}).raw().toBuffer({resolveWithObject:true});
 assert(saved.info.width===base.w&&saved.info.height===base.h&&saved.data.equals(result.data),'Saved proof differs');
 const receipt={plan:hash(rawPlan),base:plan.base.sha256,edit:plan.edit.sha256,output:hash(output),changed:result.changed,visible:result.guards,status:'Private comparison only. Inspect actual overlaps, skin tone and full styling.'};
 const p=path.join(folder,'receipt.json');
 if(mode==='build')fs.writeFileSync(p,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
 assert.deepEqual(parse(bytes(p)),receipt,'Stale review');
 return receipt;
}
if(require.main===module)run(...process.argv.slice(2)).then(r=>console.log(JSON.stringify(r))).catch(e=>{console.error('HOLD:',e.message.slice(0,300));process.exitCode=1});
module.exports={assemble,run};
