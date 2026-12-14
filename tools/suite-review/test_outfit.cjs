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
  await assert.rejects(api.render({...plan,hairIntent:'loose',layers:[layer,hair]}),/one continuous/);
  const style={...await tile('wig.png',4,1,20,17),kind:'hairStyle',regions:[[4,1,20,17]],reason:'continuous hair'};
  const withStyle={...plan,hairIntent:'loose',layers:[layer,style]};
  const contour='.suite-private/art/locks/fixture-front-hair.json';
  const profile={subject:plan.subject,view:plan.view,baseSha256:base.sha256,
    protectedRows:[[3,11,16],[5,9,18],[10,10,17],[11,12,15]],rootZones:[[9,1,4,2],[15,1,4,2]]};
  write(contour,{...profile,baseSha256:'wrong'});
  await assert.rejects(api.render(withStyle),/Stale facial/);
  write(contour,profile);
  await assert.rejects(api.render({...plan,layers:[{...hair,kind:'hairStyle'}]}),/Missing hair/);
  const styled=await api.render(withStyle);
  assert.equal(styled.report.faceChanges,0);
  assert(styled.report.styledHeadPixels>0);
  assert(styled.fit.equals((await api.render(plan)).current));
  for(const [x,y] of [[14,3],[9,5],[18,5],[14,11]])assert.equal(styled.current.readUInt32BE(4*(x+y*w)),0x99aa99ff);
  for(const [x,y] of [[14,1],[7,6],[20,6]])assert.equal(styled.current.readUInt32BE(4*(x+y*w)),0xe41b47ff);
  const skin={...await tile('strap.png',10,13,3,4),kind:'surface',regions:[[10,13,3,4]],reason:'exposed shoulder'};
  await assert.rejects(api.render({...plan,layers:[skin,layer]}),/garment effect/);
  const exposed=await api.render({...plan,layers:[{...skin,effect:'exposure'},layer]});
  assert.equal(exposed.report.headChanges,0);
  assert.equal(exposed.report.removed,0);
  const shoeData=Buffer.alloc(w*(h+4)*4);
  shoeData.writeUInt32BE(0x080808ff,4*(w*(h+1)+12));
  const shoeFile=write('shoes.png',await sharp(shoeData,{raw:{width:w,height:h+4,channels:4}}).png().toBuffer());
  const shoes={...shoeFile,kind:'shoes',reason:'platform',regions:[[10,h,4,4]]};
  const tall={...plan,shoeExtension:4,layers:[layer,shoes,hair]};
  const projected=await api.render(tall);
  assert.deepEqual(projected.current.subarray(0,w*h*4),added.current);
  assert.equal(projected.report.shoePixels,1);
  assert.equal(projected.fit.length,w*h*4);
  write('tall.json',tall);
  await api.verify('tall.json','.suite-private/tall',true);
  await api.verify('tall.json','.suite-private/tall');
  await assert.rejects(api.render({...tall,layers:[layer,hair]}),/Only shoes/);
  await assert.rejects(api.render({...tall,layers:[layer,shoes,{...shoes,kind:'drape'}]}),/Canvas changed/);
  const evidence={fit:report.files['fit.png'],outfit:report.files['outfit.png'],references:[{...base,purpose:'test'}],unresolved:[],
    observations:Object.fromEntries(['identity','proportions','lightAndDark','displaySize','requestedDetails','cutAndFit','colorAndPrint','materialAndShadows','partToEnds','templesAndEars','toneAndVolume'].map(k=>[k,{pass:true,note:'fixture'}]))};
  assert.throws(()=>api.presentation(withStyle,report,evidence),/replace the original crown/);
  assert.throws(()=>api.presentation(plan,report,{...evidence,unresolved:['bad fit']}),/Unresolved/);
  assert.throws(()=>api.presentation(plan,report,{...evidence,outfit:'old'}),/must match/);
  assert.throws(()=>api.presentation(plan,report,{...evidence,observations:{...evidence.observations,colorAndPrint:{pass:false,note:'wrong scale'}}}),/colorAndPrint/);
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
  const jaw=Buffer.from(edgeCtx.base.data);
  const jawCtx={...ctx,guide:{inside:()=>true},base:{...ctx.base,data:Buffer.from(jaw)}};
  jawCtx.base.data[k+3]=jaw[k+3]=110;
  const veil={w,h,data:Buffer.alloc(w*h*4).fill(255,j-4,k+4)};
  api.paint(jawCtx,jaw,behind,veil);
  assert.deepEqual(jaw,jawCtx.base.data);
  api.paint(jawCtx,jaw,{...behind,edgeBlend:true},veil);
  assert.equal(jaw.readUInt32LE(j-4),0xffffffff);
  assert.equal(jaw.readUInt32LE(j),edge.readUInt32LE(j));
  assert.equal(jaw.readUInt32LE(k),jawCtx.base.data.readUInt32LE(k));
  assert.equal(jaw.readUInt32LE(j+4),solid);
  assert.equal(api.audit(jawCtx,{w,h,data:jaw}).faceChanges,0);
  assert.equal(jawCtx.faceUnderlay.size,2);
  jaw[j]^=1;
  assert.equal(api.audit(jawCtx,{w,h,data:jaw}).faceChanges,1);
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
    write('decision.json',{approved:true,approvalEvidence:'test',receipt:hash(fs.readFileSync(folder+'/receipt.json')),plan:'plan.json',folder,presentation:write('assessment.json',{...evidence,plan:'plan.json',folder}),
      subject:reg.subject,view:reg.view,sha256:report.files['outfit.png'],review:{face:true,head:true,body:true,waist:true,contact:true,edges:true}});
    return spawnSync(process.execPath,[path.join(__dirname,'outfit.cjs'),'release','decision.json'],{encoding:'utf8'});
  };
  assert.match(release(proof).stderr,/Provisional/);
  write(key,{...reg,status:'approved'});
  await assert.rejects(api.verify('plan.json',proof),/Stale receipt/);
  const accepted='.suite-private/accepted';
  await api.verify('plan.json',accepted,true);
  const ready=release(accepted);assert.equal(ready.status,0,ready.stderr);
  // A whole-figure clothing edit changed the eyes and complexion as well.
  // Even exactly registered features cannot justify copying the redrawn head.
  const clean=(await sharp('original.png').raw().toBuffer());
  const edited=Buffer.from(clean);
  for(const [x,y,color] of [[9,5,0x321234ff],[11,7,0x777777ff],[10,15,0x98a995ff],[10,23,0xff8888ff],[9,35,0xffff00ff]])
    edited.writeUInt32BE(color,4*(w*y+x));
  const full=async (file,buf)=>write(file,await sharp(buf,{raw:{width:w,height:h,channels:4}}).png().toBuffer());
  const makePlan=patch=>({subject:reg.subject,view:reg.view,baseSha256:base.sha256,
    integrated:{purpose:'clothing',clearNeck:true,waist:'fitted',band:[12,17],...patch}});
  const edit=await full('raw.png',edited);
  const originalReg={...reg,status:'approved'};
  write(key,{...originalReg,contact:[9,18,10,2]});
  const outfit=makePlan(edit);
  const fixed=await api.render(outfit);
  assert.deepEqual(fixed.current.subarray(0,13*w*4),clean.subarray(0,13*w*4));
  assert.deepEqual(fixed.current.subarray(17*w*4),edited.subarray(17*w*4));
  assert.equal(fixed.report.headChanges,0);
  await assert.rejects(api.render({...outfit,hairIntent:'loose'}),/clothing edit only/);
  await assert.rejects(api.render(makePlan({...edit,band:[9,17]})),/below chin/);
  await assert.rejects(api.render(makePlan({...edit,clearNeck:false})),/bare neck/);
  const bad=async (x,y,rgba,expected)=>{
    const pixels=Buffer.from(edited);
    pixels.writeUInt32BE(rgba,4*(y*w+x));
    await assert.rejects(api.render(makePlan(await full('bad.png',pixels))),expected);
  };
  await bad(13,14,0xff0011ff,/Lighting or trim/);
  await bad(3,15,0xffffffff,/intersects neck/);
  await bad(12,15,0x99aa99c8,/Gap in neck/);
  await bad(14,24,0,/Missing body/);
  write('integrated.json',outfit);
  const saved=await api.verify('integrated.json','.suite-private/newfit',true);
  await api.verify('integrated.json','.suite-private/newfit');
  const assessment={...evidence,fit:saved.files['fit.png'],outfit:saved.files['outfit.png'],
    observations:{...evidence.observations}};
  for(const key of ['eyes','skinTone','neckTransition','bodyOutline']){
    assert.throws(()=>api.presentation(outfit,saved,assessment),new RegExp(key));
    assessment.observations[key]={pass:true,note:'fixture'};
  }
  api.presentation(outfit,saved,assessment);
  fs.copyFileSync('raw.png','.suite-private/newfit/outfit.png');
  await assert.rejects(api.verify('integrated.json','.suite-private/newfit'),/not the exact build/);
  write(key,originalReg);
  fs.copyFileSync('original.png',accepted+'/outfit.png');
  await assert.rejects(api.verify('plan.json',accepted),/not the exact build/);
  console.log('Base binding, waist, contact, facial contour, roots, shoe extension, presentation, no overwrite, release and substitution checks passed.');
}
const here=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'suite-lock-'));
process.chdir(tmp);
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{
  process.chdir(here);
  if(path.dirname(tmp)===path.resolve(os.tmpdir())&&path.basename(tmp).startsWith('suite-lock-'))fs.rmSync(tmp,{recursive:true});
});
