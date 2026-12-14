// Read-only RGBA comparison of a saved revision to independent clean and previous sources.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const assert=require('node:assert/strict');
let sharp;
try { sharp=require('sharp') }
catch {sharp=require(path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}
async function decode(src) {
  const file=fs.realpathSync(src.file), rel=path.relative(process.cwd(),file);
  assert(!rel.startsWith('..')&&!path.isAbsolute(rel),'Use project sources');
  const bytes=fs.readFileSync(file);
  assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),src.sha256,'Source changed');
  const im=sharp(bytes);
  const meta=await im.metadata();
  assert(meta.format==='png'&&(!meta.orientation||meta.orientation===1)&&!meta.pages,'Use a registered single PNG');
  const {data,info}=await im.toColourspace('srgb').ensureAlpha().raw().toBuffer({resolveWithObject:true});
  return {file,data,w:info.width,h:info.height};
}
function compare(base,candidate,regions,locks) {
  const {w,h}=base;
  assert.equal(w,candidate.w);assert.equal(h,candidate.h);
  assert(base.file!==candidate.file,'Cannot compare against the same file');
  const state=new Uint8Array(w*h);
  for(const [list,value] of [[regions,1],[locks,2]])for(const box of list){
    assert(Array.isArray(box)&&box.length===4&&box.every(Number.isSafeInteger),'Invalid box');
    const [x,y,a,b]=box;
    assert(x>=0&&y>=0&&a>0&&b>0&&x+a<=w&&y+b<=h,'Box outside image');
    for(let row=y;row<y+b;row++)state.fill(value,row*w+x,row*w+x+a);
  }
  let changed=0,alpha=0,outside=0,protectedArea=0,first=null;
  for(let i=0;i<state.length;i++){
    const j=i*4;
    if(state[i]!==1)protectedArea++;
    if(base.data.readUInt32LE(j)===candidate.data.readUInt32LE(j))continue;
    changed++;
    if(base.data[j+3]!==candidate.data[j+3])alpha++;
    if(state[i]!==1){outside++;first??=[i%w,Math.floor(i/w)]}
  }
  assert(protectedArea>0,'No protected pixels');
  return {changed,alpha,protectedArea,outside,first};
}
async function review(plan) {
  assert(plan.baselines?.length&&plan.candidate,'Provide source and candidate');
  const candidate=await decode(plan.candidate);
  const reports=[];
  for(const spec of plan.baselines){
    assert(spec.label&&Array.isArray(spec.allow),'Name each independent baseline and its allowed regions');
    reports.push({label:spec.label,...compare(await decode(spec),candidate,spec.allow,spec.protect||[])});
  }
  return reports;
}
if(require.main===module)review(JSON.parse(fs.readFileSync(process.argv[2],'utf8').replace(/^\uFEFF/,''))).then(results=>{
  console.log(JSON.stringify(results,null,2));
  if(results.some(r=>r.outside))process.exitCode=1;
  console.log('Visual inspection still required for inherited defects and intentional changes.');
}).catch(e=>{console.error(e.message);process.exitCode=1});
module.exports={compare,review};
