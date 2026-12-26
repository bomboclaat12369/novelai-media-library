const assert=require('node:assert/strict');
const {chromium}=require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.NAI_CHROMIUM});
  try {
    for(const legacy of [false,true]){
      const page=await browser.newPage();
      page.setDefaultTimeout(4000);
      await page.addScriptTag({path:require.resolve('../download-video-review.js')});
      await page.evaluate(legacy=>{
        window.el=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text||''});
        window.button=(label,onclick)=>Object.assign(el('button',label),{onclick});
        window.accepted=[];
        window.items=Array.from({length:26},(_,i)=>({
          key:'key'+i,name:'Video '+i,eligible:true,digest:'digest'+i,stamp:'stamp'+i,
          verifiedRetry:i===24,hasAudio:i===24
        }));
        window.api=async (action,{offset,selections})=>{
          if(action.endsWith('-accept')){
            accepted.push(...selections);
            window.items=items.filter(item=>!selections.some(s=>s.key===item.key));
          }
          return {offset,items:items.slice(offset,offset+24),total:items.length,scanned:true,files:26};
        };
        window.openReview=downloadVideoReview(()=>'fixture',()=>{},legacy);
        openReview();
      },legacy);
      const check=i=>page.getByRole('checkbox',{name:'Video '+i,exact:true});
      const button=name=>page.getByRole('button',{name});
      const accept=button(/Accept selected/);
      for(const i of [0,1,2,3])await check(i).check();
      await button('Next videos').click();
      assert.ok(await accept.isDisabled());
      await check(24).check();
      await page.evaluate(legacy=>{
        items[1][legacy?'stamp':'digest']='replaced';
        items[2].eligible=false;
        if(!legacy)items[3].verifiedRetry=true;
      },legacy);
      await button('Previous videos').click();
      assert.ok(await check(0).isChecked());
      assert.equal(await check(1).isChecked(),false);
      assert.equal(await check(2).isChecked(),false);
      assert.equal(await check(3).isChecked(),legacy);
      await page.getByText(/1 on other pages/).waitFor();
      await button('Next videos').click();
      assert.ok(await check(24).isChecked());
      await accept.click();
      assert.deepEqual(await page.evaluate(()=>accepted),[legacy?{key:'key24',stamp:'stamp24'}:
        {key:'key24',digest:'digest24',verifiedRetry:true,hasAudio:true}]);
      await button('Previous videos').click();
      assert.ok(await check(0).isChecked());
      await button('Clear all checks').click();
      assert.ok(await accept.isDisabled());
      assert.equal(await check(0).isChecked(),false);
      await check(0).check();
      await button('Close').click();
      await page.waitForFunction(()=>!document.querySelector('input'));
      await page.evaluate(()=>openReview());
      assert.equal(await check(0).isChecked(),false);
      await page.close();
    }
    console.log('Held and older video review passed paging, stale checks, page-only acceptance, clear and close.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
