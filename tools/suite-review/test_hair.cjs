// Synthetic fixtures only. Run with node tools/suite-review/test_hair.cjs.
const {assemble,run,inspect}=require('./hair.cjs'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),crypto=require('node:crypto');
let sharp;
try{sharp=require('sharp')}catch{sharp=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp'))}
async function test(){
 const w=40,h=48,src={w,h,data:Buffer.alloc(w*h*4,255)},raw={w,h,data:Buffer.from(src.data)};
 for(let j=0;j<raw.data.length;j+=4)raw.data.writeUInt32BE(0xbfa273ff,j);
 raw.data.fill(0,4*(2*w+18),4*(2*w+21));
 const plan={frame:[0,0,w,h],strips:[
  {reason:'part and old crown',rows:[[0,0,40,2],[10,0,40,2]]},
  {reason:'side',rows:[[6,0,9,2],[34,0,10,2]]}],
  visible:{leftEye:[11,14,7,5],rightEye:[22,14,7,5],skin:[12,20,6,4],nose:[18,19,4,6],
   mouth:[15,26,10,3],chin:[17,30,6,3],costume:[10,35,20,10]}};
 const proof=assemble(src,raw,plan);
 let changed=0;
 for(let j=0;j<proof.data.length;j+=4)if(proof.data.readUInt32LE(j)!==src.data.readUInt32LE(j))changed++;
 assert.equal(proof.changed,changed);
 assert.equal(proof.data.readUInt32BE(4*(2*w+19)),0,'vacated crown');
 assert.equal(proof.data.readUInt32BE(4*(15*w+4)),0xbfa273ff);
 assert.equal(proof.guards.leftEye.rawRgbDeltaOver10,35);
 assert.equal(proof.guards.leftEye.finalRgbaChanges,0);
 assert.deepEqual(proof.data.subarray(35*w*4),src.data.subarray(35*w*4));
 const crossing={reason:'unsafe',rows:[[11,11,16,1],[20,11,16,1]]};
 assert.throws(()=>assemble(src,raw,{...plan,strips:[crossing]}),/leftEye/);
 assert.throws(()=>assemble(src,raw,{...plan,visible:{}}),/Missing/);
 const fringe={reason:'temple',rows:[[15,28,35,1],[18,28,35,1]]};
 const narrow={...plan,strips:[...plan.strips,fringe]};
 assert.throws(()=>assemble(src,raw,narrow),/rightEye/);
 const reviewed={reason:'temple outside the lash',firstRow:15,widths:[1,1,1]};
 const contact=(e)=>assemble(src,raw,{...narrow,templeContacts:{rightEye:e}});
 // Only a documented outer margin may overlap. It never drives compositing.
 const kept=contact(reviewed);
 assert.equal(kept.guards.rightEye.reviewedContact,3);
 assert.equal(kept.guards.rightEye.visibleRgbaChanges,0);
 assert.equal(kept.guards.rightEye.finalRgbaChanges,3);
 assert.throws(()=>contact({...reviewed,widths:[1,0,1]}),/Unreviewed/);
 assert.throws(()=>contact({...reviewed,widths:[2,1,1]}),/Excessive/);
 assert.throws(()=>assemble(src,raw,{...plan,templeContacts:{nose:reviewed}}),/Unknown/);
 const skull={w,h,data:Buffer.from(src.data)};
 for(let y=0;y<12;y++)for(let x=0;x<w;x++){
  if(y<4||x<5||x>=35)skull.data[(y*w+x)*4+3]=0;
 }
 const visible={axis:20,band:[6,11],crest:[20,20],limits:{height:1,balance:1,part:1,hairline:1},
  profile:{part:[4,4],hairline:[9,9]},
  locks:[{side:'left',points:[[4,15],[4,16],[4,17]]},{side:'right',clear:'tucked back'}]};
 const look={...proof,data:Buffer.from(skull.data)};
 for(let y=15;y<=17;y++)look.data.writeUInt32BE(0xbfa273ff,4*(w*y+4));
 const issues=()=>inspect(skull,raw,plan,look,visible).problems;
 assert.deepEqual(issues(),[]);
 visible.profile.hairline[1]=11;
 assert.deepEqual(issues(),['hairline height']);
 visible.profile.hairline[1]=9;
 for(let y=2;y<4;y++)look.data[(y*w+20)*4+3]=255;
 for(let y=6;y<=11;y++)for(let x=1;x<5;x++)look.data[(y*w+x)*4+3]=255;
 look.data.writeUInt32BE(0xffffffff,4*(16*w+4));
 assert.deepEqual(issues(),['crown height','crown balance','left strand loss']);
 assert.throws(()=>inspect(skull,raw,plan,look,{...visible,locks:visible.locks.slice(0,1)}),/both temples/);
 async function save(file,data){
  const b=await sharp(data,{raw:{width:w,height:h,channels:4}}).png().toBuffer();
  fs.writeFileSync(file,b);return {file,sha256:crypto.createHash('sha256').update(b).digest('hex')};
 }
 plan.base=await save('baseline.png',src.data);
 plan.edit=await save('edit.png',raw.data);
 fs.writeFileSync('trial.json',JSON.stringify(plan));
 fs.mkdirSync('.suite-private');
 const dir='.suite-private/proof',go=mode=>run(mode,'trial.json',dir);
 await go('build');await go('check');await assert.rejects(go('build'),/exist/);
 fs.copyFileSync('edit.png',dir+'/styled.png');
 await assert.rejects(go('check'),/Saved proof differs/);
 fs.copyFileSync('baseline.png','edit.png');
 await assert.rejects(go('check'),/Changed input/);
 console.log('Hair proof: crown, raw face drift, eye overlap, unchanged costume, replay and substitution checks passed');
}
const prev=process.cwd(),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'suite-hair-'));
process.chdir(tmp);
test().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>{
 process.chdir(prev);
 if(path.dirname(tmp)===path.resolve(os.tmpdir())&&path.basename(tmp).startsWith('suite-hair-'))fs.rmSync(tmp,{recursive:true});
});
