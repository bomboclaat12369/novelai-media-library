const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require(process.env.CODEX_PRIMARY_RUNTIME_NODE_MODULES+'/playwright');

async function run(expand){
  const args=['duplicate-review/tests/serve_organizer.py','--partial-outfit'];
  if(expand)args.push('--review-warning');
  const server=spawn(process.env.NAI_PYTHON||'python3',args,{stdio:['pipe','pipe','inherit']});
  const done=once(server,'exit');
  let browser;
  try{
    const lines=createInterface({input:server.stdout});
    const info=JSON.parse(await Promise.race([once(lines,'line').then(([s])=>s),done.then(([code])=>{throw Error('Server exit '+code)})]));
    browser=await chromium.launch({executablePath:process.env.NAI_CHROMIUM,headless:true});
    const page=await browser.newPage({viewport:{width:1280,height:820}});
    page.setDefaultTimeout(8000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(info.url);
    await page.waitForFunction(()=>data?.job&&view?.images.length&&!busy);
    await page.getByRole('button',{name:'Auto-match Sets',exact:true}).click();
    await page.getByRole('heading',{name:'Additions for my Sets',exact:true}).waitFor();
    const picker=page.getByRole('combobox',{name:'Suggestion range'});
    await picker.selectOption('shoots');
    const dialog=page.getByRole('region',{name:'Suggested shoots'});
    const approve=dialog.getByRole('button',{name:/^Approve group/});
    await page.waitForFunction(()=>!busy&&document.querySelector('select[aria-label="Suggestion range"]')?.disabled===false);
    await approve.waitFor();
    await dialog.locator('[data-pane="group"]').waitFor();
    const original=await page.evaluate(()=>data.sets.length);
    const related=page.locator('#matchRelated');
    if(expand){
      const [,before,warned,after]=info.ids.slice(12,17).sort();
      const box=id=>related.locator('input[type=checkbox][value="'+id+'"]');
      const warning=related.getByText('Check outfit · 1',{exact:true});
      await warning.waitFor();
      assert.equal(await box(warned).count(),1);
      assert.equal(await box(info.ids[17]).count(),0);
      await related.getByRole('button',{name:/^Show all/}).click();
      await box(info.ids[17]).waitFor();
      assert(await warning.isVisible());
      await box(before).click();
      await box(after).click({modifiers:['Shift']});
      await dialog.getByRole('button',{name:'Checked (8)',exact:true}).waitFor();
      assert.equal(await box(warned).isChecked(),false);
      assert.equal(await page.evaluate(()=>data.sets.length),original);
      await box(before).waitFor({state:'detached'});
      await box(warned).check();
      await dialog.getByRole('button',{name:'Checked (9)',exact:true}).waitFor();
      await dialog.getByRole('button',{name:'Approve selected (9)',exact:true}).click();
      await page.waitForFunction(n=>data.sets.length===n+1&&!busy,original);
      const receipt=once(lines,'line');
      server.stdin.end('\n');
      const [line]=await Promise.race([receipt,done.then(()=>{throw Error('Missing decision')})]);
      const evidence=JSON.parse(line);
      assert.equal(evidence.focused,false);
      assert.equal(evidence.check_outfit,true);
      assert.equal(evidence.outfit_check_source,'photo');
      assert.deepEqual(errors,[]);
      console.log('Verified Show all, Shift-click, explicit approval and saved outfit warning.');
      return;
    }
    const compare=related.getByRole('button',{name:/^Compare group .*5 of 6 strong/});
    await compare.waitFor();
    await related.getByRole('button',{name:/^Show all/}).click();
    const sibling=related.getByRole('button',{name:/^View all 6 photos in Group /}).first();
    await sibling.click();
    await related.getByText('Check individually · 6',{exact:true}).waitFor();
    assert.equal(await related.locator('input:checked').count(),0);
    assert.equal(await related.getByRole('button',{name:/strong|Approve both/}).count(),0);
    const separate=related.getByRole('button',{name:'Keep separate'});
    const one=related.locator('.match-photo').first().getByRole('checkbox');
    await one.check();
    assert(await separate.isDisabled());
    await one.uncheck();
    await separate.click();
    await dialog.getByText(/Kept groups separate/).waitFor();
    await related.getByRole('button',{name:'Show best'}).waitFor();
    assert.equal(await sibling.count(),0);
    assert.equal(await page.evaluate(()=>data.sets.length),original);
    await dialog.getByRole('button',{name:'Undo last review'}).click();
    await sibling.waitFor();
    await related.getByRole('button',{name:'Show best'}).click();
    await compare.waitFor();
    const mode=page.locator('#matchQueue').getByRole('combobox',{name:'Suggestion mode'});
    await mode.selectOption('outfit');
    await sibling.waitFor();
    await sibling.click();
    await related.getByText('Check individually · 6',{exact:true}).waitFor();
    assert.equal(await related.getByRole('button',{name:/strong|Approve both/}).count(),0);
    await mode.selectOption('photoshoot');
    await compare.waitFor();
    assert.equal(await related.getByRole('button',{name:/^Approve both/}).count(),0);
    await compare.click();
    const photos=related.locator('.match-photo');
    assert.equal(await photos.count(),6);
    assert.equal(await photos.locator('input:checked').count(),0);
    await related.getByText('Check individually · 1',{exact:true}).waitFor();
    await page.setViewportSize({width:390,height:844});
    if(!await related.isVisible())await dialog.getByRole('button',{name:'Find the rest',exact:true}).click();
    assert(await related.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await related.getByRole('button',{name:'Check 5 strong'}).click();
    await page.setViewportSize({width:1280,height:820});
    const checked=dialog.getByRole('button',{name:'Checked (11)',exact:true});
    await checked.waitFor();
    assert.equal(await photos.locator('input:checked').count(),5);
    const other=photos.last().getByRole('checkbox');
    assert.equal(await other.isChecked(),false);
    await other.check();
    await dialog.getByRole('button',{name:'Checked (12)',exact:true}).waitFor();
    await other.uncheck();
    await checked.waitFor();
    assert.equal(await page.evaluate(()=>data.sets.length),original);
    await related.getByRole('button',{name:'Back to matches'}).click();
    await related.locator('.comparison-tools').waitFor({state:'detached'});
    await checked.waitFor();
    await dialog.getByRole('button',{name:/^Approve /}).first().click();
    await page.waitForFunction(n=>data.sets.length===n+1&&!busy,original);
    assert(await page.evaluate(()=>data.sets.some(s=>s.members.length===11)));
    await dialog.getByRole('button',{name:'Undo last review'}).click();
    await page.waitForFunction(n=>data.sets.length===n&&!busy,original);
    // Split the disposable comparison into two sections. Both use real
    // offered photo IDs, so selection, approval and undo still hit the server.
    const splitSections=async route=>{
      const request=route.request().postDataJSON();
      if(!request.related||!request.focused)return route.continue();
      const response=await route.fetch(),json=await response.json();
      const part=json.comparisons?.[0];
      if(part?.photos.length===6){
        const section=(photos,number,individual)=>({...part,photos,number,individual,
          key:'section-'+number,ids:photos.map(p=>p.id),strong:photos.map(p=>p.id)});
        json.comparisons=[section(part.photos.slice(0,3),10,false),section(part.photos.slice(3),11,true)];
      }
      await route.fulfill({response,json});
    };
    await page.route('**/likely-groups',splitSections);
    const queue=page.locator('#matchQueue .match-queue-row');
    await queue.nth(1).click();
    await page.waitForFunction(()=>document.querySelectorAll('#matchQueue .match-queue-row')[1]?.getAttribute('aria-current')==='true');
    await queue.first().click();
    const multi=related.getByRole('button',{name:'Review 2 related groups'});
    await multi.click();
    assert.equal(await photos.count(),6);
    assert.equal(await related.getByRole('button',{name:/^Check .*strong/}).count(),1);
    await related.getByRole('button',{name:'Check 3 strong in group 10'}).click();
    await photos.nth(3).getByRole('checkbox').check();
    await photos.nth(5).getByRole('checkbox').click({modifiers:['Shift']});
    assert.equal(await photos.nth(4).getByRole('checkbox').isChecked(),false);
    await checked.waitFor();
    await related.getByRole('button',{name:'Back to matches'}).click();
    await related.locator('.comparison-tools').waitFor({state:'detached'});
    await checked.waitFor();
    await page.unroute('**/likely-groups',splitSections);
    await dialog.getByRole('button',{name:/^Approve /}).first().click();
    await page.waitForFunction(n=>data.sets.length===n+1&&!busy,original);
    assert(await page.evaluate(()=>data.sets.some(s=>s.members.length===11)));
    await dialog.getByRole('button',{name:'Undo last review'}).click();
    await page.waitForFunction(n=>data.sets.length===n&&!busy,original);
    // A conflict is still individually selectable, outside the main grid.
    await page.route('**/likely-groups',async route=>{
      const request=route.request().postDataJSON();
      if(request.related?!request.focused:request.breadth!=='shoots')return route.continue();
      const response=await route.fetch(),json=await response.json();
      if(!request.related&&json.additions?.[0]?.photos.length>=3){
        json.additions[0].photos[1].check_outfit=true;
      }else if(request.related&&json.images?.length){
        json.images[0].check_outfit=true;
        json.fragments=[];json.comparisons=[];
      }
      await route.fulfill({response,json});
    });
    await page.locator('#matchQueue .match-queue-row').nth(1).click();
    const warning=related.getByText('Check outfit · 1',{exact:true});
    await warning.waitFor();
    const cautious=related.locator('.related-photo-grid').last();
    assert.equal(await cautious.locator('.match-photo').count(),1);
    assert.equal(await cautious.locator('input:checked').count(),0);
    await cautious.getByRole('checkbox').check();
    await dialog.getByRole('button',{name:'Checked (7)',exact:true}).waitFor();
    assert.equal(await page.evaluate(()=>data.sets.length),original);
    // Exercise the same sidebar renderer beyond a full focused page.
    const offsets=await page.evaluate(()=>{
      const area=document.createElement('div'),seen=[];
      document.body.append(area);
      function draw(offset){
        const count=Math.min(90,93-offset);
        paintRelatedResults(area,{sets:[],posts:[],total:93,offset,page_size:90,images:Array.from({length:count},(_,i)=>({id:offset+i}))},
          {inline:true,focused:true,tile:p=>document.createTextNode(String(p.id)),goPage:draw});
        seen.push(offset);
      }
      draw(0);
      for(const action of ['Next','Previous']){
        const control=[...area.querySelectorAll('button')].find(b=>b.textContent===action);
        control.click();
      }
      area.remove();
      return seen;
    });
    assert.deepEqual(offsets,[0,90,0]);
    await page.locator('#matchQueue .match-queue-row').first().click();
    await dialog.getByRole('button',{name:/^Possible additions/}).click();
    const extras=dialog.locator('.likely-additions');
    const flagged=extras.locator('.likely-strip').filter({hasText:'Check outfit ·'});
    await flagged.waitFor();
    assert.equal(await flagged.getByRole('button',{name:/^Select /}).count(),0);
    assert.equal(await extras.getByRole('button',{name:/^Select all /}).count(),0);
    const choices=extras.getByRole('checkbox');
    await choices.nth(0).check();
    await choices.nth(2).click({modifiers:['Shift']});
    assert.equal(await flagged.getByRole('checkbox').isChecked(),false);
    await flagged.getByRole('checkbox').check();
    assert.equal(await flagged.getByRole('checkbox').isChecked(),true);
    assert.deepEqual(errors,[]);
    console.log('Verified partial group comparison, individual checks, narrow view, Back, approval and Undo.');
  }finally{if(browser)await browser.close();if(!server.stdin.writableEnded)server.stdin.end('\n');await done}
}
run(false).then(()=>run(true)).catch(err=>{console.error(err);process.exitCode=1});
