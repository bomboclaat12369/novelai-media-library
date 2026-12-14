// Disposable, synthetic RGBA fixture. No real character artwork.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawnSync}=require('node:child_process'),crypto=require('node:crypto');
const api=require('./outfit.cjs');
let sharp;
try{sharp=require('sharp')}catch{sharp=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const write=(file,data)=>{const b=Buffer.isBuffer(data)?data:Buffer.from(JSON.stringify(data));fs.writeFileSync(file,b);return {file,sha256:hash(b)}};
const w=28,h=48;
async function tile(name,x,y,width,height,color=0xe41b47ff){
  const buf=Buffer.alloc(w*h*4);
  for(let j=y;j<y+height;j++)for(let i=x;i<x+width;i++)buf.writeUInt32BE(color,(j*w+i)*4);
  return write(name,await sharp(buf,{raw:{width:w,height:h,channels:4}}).png().toBuffer());
}
async function run(){
  fs.mkdirSync('.suite-private/art/locks',{recursive:true});
  const base=await tile('original.png',7,0,14,47,0x99aa99ff);
  const key='.suite-private/art/locks/fixture-front.json';
  const reg={subject:'fixture',view:'front',base,status:'trial',decision:'synthetic',
    record:write('source.json',{approved:true,output:base}),head:[6,0,16,12],contact:[9,15,10,5],
    waist:{x:14,top:20,bottom:26},shoeTop:39,width:w,height:h};
  write(key,reg);
  const layer={...await tile('suit.png',7,17,14,14),kind:'fabric',regions:[[7,17,14,14]],reason:'test',coversWaist:true};
  const plan={subject:'fixture',view:'front',baseSha256:base.sha256,layers:[layer]};
  write('plan.json',plan);
  const proof='.suite-private/proof';
  const report=await api.verify('plan.json',proof,true);
  assert.equal(report.headChanges,0);assert.equal(report.removed,0);
  assert.equal(report.layers[0].waistPixels,98);
  await assert.rejects(api.verify('plan.json',proof,true),/exist/);
  const test=async (item,expected)=>assert.rejects(api.render({...plan,layers:[{...layer,...item}]}),expected);
  await test({...await tile('chin.png',12,11,1,1),regions:[[12,11,1,1]],kind:'hair',coversWaist:false},/immutable head/);
  await test(await tile('thin.png',8,17,13,14),/Incomplete fitted waist/);
  await test({kind:'contact',coversWaist:false},/outside fitted bust/);
  await test({regions:[[7,17,13,14]]},/Undeclared/);
  await test({sha256:'0'.repeat(64)},/Source changed/);
  await assert.rejects(api.render({...plan,baseSha256:'invalid'}),/stale/);
  const hair={...await tile('hair.png',2,4,4,18),kind:'hair',reason:'outer hair',regions:[[2,4,4,18]]};
  const added=await api.render({...plan,layers:[layer,hair]});
  assert.equal(added.report.headChanges,0);assert.equal(added.report.removed,0);
  assert(!added.fit.equals(added.current));
  const behind={...await tile('behind.png',4,1,21,20),kind:'hairBehind',reason:'behind',regions:[[4,1,21,20]]};
  const under=await api.render({...plan,layers:[layer,behind]});
  assert.equal(under.report.headChanges,0);
  assert.equal(under.report.emptyHeadPixelsFilled,22);
  const testBuf=Buffer.from(under.fit);
  testBuf[4*(5*w+7)+3]=1;
  const old=Buffer.from(testBuf);
  const ctx=await api.loadBase(plan);
  api.paint(ctx,testBuf,behind,{w,h,data:Buffer.alloc(w*h*4).fill(255,4*(5*w+6),4*(5*w+8))});
  assert.equal(testBuf.readUInt32LE(4*(5*w+7)),old.readUInt32LE(4*(5*w+7)));
  assert.equal(testBuf[4*(5*w+6)+3],255);
  const edge=Buffer.from(under.fit),j=4*(5*w+7),k=j+6*4;
  edge[j+3]=128;edge[k+3]=253;
  const inner=edge.readUInt32LE(k),solid=edge.readUInt32LE(j+4);
  const edgeCtx={...ctx,base:{...ctx.base,data:Buffer.from(edge)}};
  const sheet={w,h,data:Buffer.alloc(w*h*4).fill(255,j,j+28)};
  api.paint(edgeCtx,edge,{...behind,edgeBlend:true},sheet);
  assert.equal(edge[j],Math.round(0x99*128/255+127));
  assert.equal(edge[j+3],255);
  assert.equal(edge.readUInt32LE(k),inner);
  assert.equal(edge.readUInt32LE(j+4),solid);
  assert.equal(api.audit(edgeCtx,{w,h,data:edge}).headFringe,1);
  // Simulate an ear corner. The closest clear canvas is diagonal and a thin
  // antialias line would isolate the tiny clear pocket in a binary flood.
  const corner=Buffer.alloc(w*h*4,255),pos=(x,y)=>4*(w*y+x);
  for(let x=0;x<=8;x++)corner[pos(x,3)+3]=0;
  corner[pos(9,3)+3]=5;
  corner[pos(10,3)+3]=0;
  corner[pos(12,6)+3]=71;
  corner[pos(13,5)+3]=240;
  corner[pos(14,7)+3]=85;
  const cctx={...await api.loadBase(plan),base:{w,h,data:Buffer.from(corner)}};
  const underlay=Buffer.alloc(w*h*4);
  for(const [x,y] of [[12,6],[13,5],[14,7]])underlay.writeUInt32BE(0x987655ff,pos(x,y));
  api.paint(cctx,corner,{...behind,edgeBlend:true},{w,h,data:underlay});
  assert.equal(corner[pos(12,6)+3],255);
  assert.equal(corner[pos(13,5)+3],240);
  assert.equal(corner[pos(14,7)+3],85);
  for(let j=0;j<under.fit.length;j+=4)if(under.fit[j+3])assert.equal(under.fit.readUInt32LE(j),under.current.readUInt32LE(j));
  assert.deepEqual(under.fit,(await api.render(plan)).current);
  const release=folder=>{
    write('decision.json',{approved:true,approvalEvidence:'test',receipt:hash(fs.readFileSync(folder+'/receipt.json')),plan:'plan.json',folder,
      subject:reg.subject,view:reg.view,sha256:report.files['outfit.png'],review:{face:true,head:true,body:true,waist:true,contact:true,edges:true}});
    return spawnSync(process.execPath,[path.join(__dirname,'outfit.cjs'),'release','decision.json'],{encoding:'utf8'});
  };
  assert.match(release(proof).stderr,/Provisional/);
  write(key,{...reg,status:'approved'});
  await assert.rejects(api.verify('plan.json',proof),/Stale receipt/);
  const accepted='.suite-private/accepted';
  await api.verify('plan.json',accepted,true);
  const ready=release(accepted);assert.equal(ready.status,0,ready.stderr);
  fs.copyFileSync('original.png',accepted+'/outfit.png');
  await assert.rejects(api.verify('plan.json',accepted),/not the exact build/);
  console.log('Base binding, waist, contact, protected head, outer hair, no overwrite, release and substitution checks passed.');
}
const here=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'suite-lock-'));
process.chdir(tmp);
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{
  process.chdir(here);
  if(path.dirname(tmp)===path.resolve(os.tmpdir())&&path.basename(tmp).startsWith('suite-lock-'))fs.rmSync(tmp,{recursive:true});
});
