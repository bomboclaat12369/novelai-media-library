"""Exercise the working-copy connection offline through an isolated desktop."""
from pathlib import Path
import json, os, runpy, subprocess, sys, tempfile, uuid, concurrent.futures, gzip
from playwright.sync_api import sync_playwright, expect

folder = Path(__file__).resolve().parents[1]
Desk = runpy.run_path(str(folder / 'story-bridge.py'))['Desk']
transport = """() => {
  const channel = new BroadcastChannel('disposable-duplex');
  const pending=new Map(), memory={}; let receive;
  window.chrome.storage={local:{get:async()=>memory,set:async data=>Object.assign(memory,data)}};
  window.chrome.runtime={id:'test',onMessage:{addListener:fn=>receive=fn},
    sendMessage:m=>['bind','settle'].includes(m.op)?Promise.resolve({ok:true}):new Promise(resolve=>{
      const id=crypto.randomUUID();pending.set(id,resolve);channel.postMessage({id,m});
    })};
  channel.onmessage=({data:{id,m,answer}})=>{
    if(m)receive(m,{},answer=>channel.postMessage({id,answer:m.op==='run'?undefined:answer}));
    else {pending.get(id)?.(answer);pending.delete(id);}
  };
}"""
mock = r"""async setup=>{
  let rows=setup.initial||[{text:'Original spare copy',source:'story'}],hooks={},button=document.querySelector('#proof'),base;
  const set=b=>{button.textContent=b.text;button.onclick=b.callback;};
  window.sends=0;window.change=()=>{rows[0].text='Unseen remote change';};
  let ids=rows.map((_,i)=>i+1),next=rows.length;
  window.edits=[];
  function record(type,n){
    if(!n || n>48)throw Error('Unbounded document edit');
    edits.push({type,n});
  }
  window.api={v1:{
    story:{id:async()=>setup.id},permissions:{has:async()=>true},
    hooks:{register:(key,fn)=>hooks[key]=fn},editor:{block:async()=>{}},
    document:{scan:async()=>rows.map(section=>({section})),sectionIds:async()=>ids.slice(),
      transaction:async fn=>fn(),removeParagraphs:async batch=>{
        record('remove',batch.length);
        for(let id of batch){let pos=ids.indexOf(id);if(pos<0)throw Error();ids.splice(pos,1);rows.splice(pos,1)}
      },
      updateParagraphs:async batch=>{
        record('update',batch.length);
        for(let change of batch)rows[ids.indexOf(change.sectionId)]=change.section;
      },insertParagraphsAfter:async(id,a)=>{
        record('insert',a.length);const at=id?ids.indexOf(id)+1:0;
        rows.splice(at,0,...a);ids.splice(at,0,...a.map(()=>++next));
      }},
    ui:{register:async a=>set(a[0]),update:async a=>set(a[0]),modal:{open:async m=>{
      const d=document.createElement('div');d.role='dialog';d.textContent=m.title+m.content[0].text;
      const close=document.createElement('button');close.onclick=()=>d.remove();
      const field=document.createElement('textarea'),stage=document.createElement('button');
      field.value=m.content[1].initialValue;field.oninput=()=>m.content[1].onChange(field.value);
      stage.textContent=m.content[2].text;stage.onclick=m.content[2].callback;
      d.append(close,field,stage);document.body.append(d);return {close:async()=>d.remove()};
    }}}
  }};
  await Function('return (async()=>{'+setup.script+'\nwindow.batchCheck=replaceRows;})()')();
  window.rows=()=>rows;
  for(const b of document.querySelectorAll('button[aria-label]'))b.onclick=async()=>{
    if(b.textContent==='Retry'){rows=structuredClone(base);ids=ids.slice(0,rows.length);}
    base=structuredClone(rows);
    const e={model:'fixture',continuityId:String(++sends)};
    if((await hooks.onContextBuilt(e))?.stopGeneration)return;
    await new Promise(r=>setTimeout(r,window.slow?6400:window.hold?3200:160));
    rows.push({text:'Answer '+sends,source:'story'});ids.push(++next);
    hooks.onResponse({...e,final:true});await hooks.onGenerationEnd(e);
  };
}"""
def run(browser, url, root, engine=None):
    profile=root/'Website'
    desk=Desk(profile)
    identity=str(uuid.uuid4())
    setup=desk.call('web-setup',text='https://novelai.net/stories?id='+identity)
    package=Path(setup['folder'])
    pair=(package/'pair.js').read_text(encoding='utf-8')
    original_version=desk.call('snapshot')['contextVersion']
    (package/'desk.js').write_text('// stale extension',encoding='utf-8')
    assert desk.call('web-files')==setup
    assert desk.call('snapshot')['contextVersion']==original_version
    assert (package/'pair.js').read_text(encoding='utf-8')==pair
    assert 'chrome.runtime' in (package/'desk.js').read_text(encoding='utf-8')
    manifest=json.loads((package/'manifest.json').read_text(encoding='utf-8'))
    assert manifest['permissions']==['storage'] and identity in manifest['content_scripts'][1]['include_globs'][0]
    if engine:
        ctx=engine.launch_persistent_context(str(root/'blank-browser'),channel="msedge",headless=True,
            args=['--host-resolver-rules=MAP novelai.net ~NOTFOUND',f'--disable-extensions-except={package}',f'--load-extension={package}'])
        target='https://novelai.net/stories?id='+identity
    else:
        ctx=browser.new_context()
        target=url+'fixture'
    def local(route):
        address=route.request.url
        if address==target:
            route.fulfill(content_type='text/html',body='<div class="conversation"><button id="proof"></button><button aria-label="Send">Send</button><button aria-label="Retry">Retry</button></div>')
        elif address==url+'api/open/Library':
            route.fulfill(json={'url':url+'library-fixture'})
        elif address==url+'library-fixture':
            route.fulfill(content_type='text/html',body=f"""<div id="nai-media-host"></div>
                <script>document.querySelector('div').attachShadow({{mode:'open'}}).innerHTML=
                '<input aria-label="Library search"><dialog>Busy review</dialog>'</script>
                <script src="/library-update.js" data-parent="{url.rstrip('/')}" data-mode="Library"></script>""")
        elif address==url+'library-update.js':
            route.fulfill(content_type='text/javascript',path=folder/'browser'/'update-frame.js')
        elif address.startswith(url):route.continue_()
        else:route.abort()
    ctx.route('**/*',local)
    site=ctx.new_page()
    site.goto(target)
    big=[dict(text='Railway platform '+str(i)+' x'*55,source='instruction' if i%9==0 else 'story') for i in range(8874)]
    site.evaluate(mock,dict(script=setup['script'],id=identity,initial=big))
    site.evaluate("""async()=>{
      const before=structuredClone(rows()),extended=before.slice();
      extended.splice(18,0,...before.slice(81,328));
      await batchCheck(before,extended);
      if(JSON.stringify(rows())!==JSON.stringify(extended) || edits.length!==6)throw Error('Incorrect batch insertion');
      await batchCheck(extended,extended);
      if(edits.length!==6)throw Error('Rewrote exact match');
      await batchCheck(extended,before);
      if(JSON.stringify(rows())!==JSON.stringify(before) || edits.length!==12)throw Error('Incorrect batch removal');
      edits.length=0;
    }""")
    if not engine:
        site.evaluate(transport)
        src=(package/'site.js').read_text(encoding='utf-8').replace("location.origin==='https://novelai.net' && location.pathname==='/stories'", "true")
        site.evaluate("()=>{"+pair+"pair.site=location.href;"+src+"}")
    if engine:
        # An older Library-only tab at the exact Suite origin must not monopolize Writing.
        idle=ctx.new_page()
        idle.route(url,lambda r:r.fulfill(content_type='text/html',body='<main>Library fixture</main>'))
        idle.goto(url)
        expect(idle.locator('main')).to_have_text('Library fixture')
    shell=site.context.new_page()
    shell.goto(url)
    frame=shell.frame_locator('iframe[name="suite-Writing"]')
    editor=frame.get_by_role('textbox',name='Edit accepted passage')
    expect(editor).to_be_visible()
    if not engine:
        shell.evaluate(transport)
        shell.evaluate("()=>{"+pair+(package/'desk.js').read_text(encoding='utf-8')+"}")
    for _ in range(230):
        if desk.call('web-status')['online']:break
        shell.wait_for_timeout(100)
    if not desk.call('web-status')['online'] and engine:
        print('worker bindings', [w.evaluate("async()=>Object.keys(await chrome.storage.session.get(null))") for w in ctx.service_workers])
        print('workspace guard',frame.locator("html").evaluate("e=>e.dataset.link?.length"),'site marker',site.locator('#proof').inner_text()[:5])
    assert desk.call('web-status')['online'], ('online timeout',len(ctx.service_workers),desk.call('web-status'))
    if engine: print('Connected through the actual unpacked MV3 extension in a blank Edge profile.',flush=True)
    if engine:
        assert not idle.is_closed()
        print('Older non-Writing tab did not block pairing.',flush=True)
    original=editor.input_value()
    split=original.index(" Mara opened")
    editor.focus()
    editor.evaluate("(e,p)=>e.setSelectionRange(p,p)",split)
    editor.press('Control+Shift+Enter')
    expect(editor).to_have_value(original[:split]+'\nAnswer 1'+original[split:],timeout=14000)
    assert site.evaluate('rows()[0].text')==original[:split]
    assert site.evaluate("edits.filter(e=>e.type==='remove').reduce((sum,e)=>sum+e.n,0)")==len(big)-1
    assert site.evaluate("Math.max(...edits.map(e=>e.n))")<=48
    print('Verified 8,874-section replacement in bounded operations.',flush=True)
    frame.locator('#retry').click()
    expect(editor).to_have_value(original[:split]+'\nAnswer 2'+original[split:],timeout=14000)
    frame.locator('#undo').click()
    expect(editor).to_have_value(original[:split]+'\nAnswer 1'+original[split:])
    frame.locator('#undo').click()
    expect(editor).to_have_value(original)
    frame.locator('#direction').fill('Show a distant light.\nKeep it brief.')
    frame.locator('#continue').click()
    expect(frame.locator('[data-phase="draft"] textarea').last).to_have_value('\nAnswer 3',timeout=14000)
    assert site.evaluate('rows().at(-2)')=={'source':'instruction','text':'Show a distant light. Keep it brief.'}
    def choose(label):
        shell.locator('#mode-toggle').click()
        shell.get_by_role('dialog',name='Choose a mode').get_by_role('button',name=label,exact=True).click()
    def library_test(cold):
        library=shell.frame_locator('iframe[name="suite-Library"]')
        search=library.get_by_label('Library search')
        expect(search).to_be_visible()
        expect(shell.locator('#panel-Writing')).to_be_hidden()
        if cold:
            assert shell.frame(name='suite-Writing').evaluate('!state && !editors.size && !!document.documentElement.dataset.link')
        search.fill('uninterrupted')
        before=site.evaluate('sends')
        snap=desk.call('snapshot')
        job=uuid.uuid4().hex
        desk.call('plan',id=job,base=snap['storyVersion'],page=snap['page'],contextVersion=snap['contextVersion'],
                  direction='Wait at the clock.',offset=split,blockIndex=0,chatReview=True)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            task=pool.submit(desk.call,'generate',id=job)
            search.press('End')
            search.press_sequentially(' search')
            for _ in range(180):
                if task.done():break
                shell.wait_for_timeout(100)
            assert task.done() and task.result()['phase']=='review'
        desk.call('deliver',id=job,note='Check arrival after returning to Writing.')
        assert site.evaluate('sends')==before+1 and desk.call('export')['text']==original
        expect(search).to_be_focused()
        expect(search).to_have_value('uninterrupted search')
        assert shell.locator('#Library').get_attribute('aria-current')=='page'
        if cold:
            assert shell.frame(name='suite-Writing').evaluate('!state && !editors.size')
            dialog=library.locator('dialog')
            dialog.evaluate('d=>d.showModal()')
            staged=subprocess.run([sys.executable,str(folder/'story-bridge.py'),'--profile',str(profile),
                                   'update-suite','--stage-only'],capture_output=True,text=True,check=True,timeout=15)
            assert json.loads(staged.stdout)['phase']=='staged' and not (root/'handoff').exists()
            expect(dialog).to_be_visible()
            assert desk.post('updates/launcher',{})['phase']=='checking'
            for _ in range(120):
                shell.wait_for_timeout(100)
                status=desk.post('updates/launcher-status',{})
                if status['phase']=='deferred':break
            assert status['phase']=='deferred' and 'next Suite launch' in status['message'] and 'Library' in status['message'],status
            expect(dialog).to_be_visible()
            assert not (root/'handoff').exists()
            dialog.evaluate('d=>d.close()')
        choose('NovelAI Writing')
        expect(frame.locator('[data-job="'+job+'"] textarea')).to_have_value('\nAnswer '+str(before+1),timeout=9000)
        desk.call('dismiss',id=job)
        expect(frame.locator('[data-job="'+job+'"]')).to_have_attribute('data-phase','dismissed-draft')
        assert site.evaluate('sends')==before+1
        print('Verified undisturbed Library search and single background generation on '+('cold start with deferred restart.' if cold else 'mode switch.'),flush=True)
    if engine:
        choose('Media Library')
        shell.wait_for_timeout(20500)
        assert desk.call('web-status')['online']
        library_test(False)
        choose('Media Library')
        expect(shell.frame_locator('iframe[name="suite-Library"]').get_by_label('Library search')).to_be_visible()
        shell.evaluate('()=>remember')
        initial=site.evaluate('rows()')
        ctx.close()
        ctx=engine.launch_persistent_context(str(root/'blank-browser'),channel="msedge",headless=True,
            args=['--host-resolver-rules=MAP novelai.net ~NOTFOUND',f'--disable-extensions-except={package}',f'--load-extension={package}'])
        ctx.route('**/*',local)
        shell=ctx.new_page()
        with ctx.expect_page(timeout=30000) as restored:
            shell.goto(url)
        site=restored.value
        # Edge may begin the worker-created tab's first navigation before Playwright
        # can intercept it. DNS for the real site is disabled in this profile.
        site.wait_for_load_state()
        if site.url.startswith('chrome-error:'):
            # Retry only the navigation Edge chose, now that routing is installed.
            # No explicit URL is supplied. Only the exact target has a mock route.
            site.reload()
        site.wait_for_url(target,timeout=5000)
        assert site.url==target, 'Wrong working copy opened'
        expect(site.locator('#proof')).to_be_attached()
        site.evaluate(mock,dict(script=setup['script'],id=identity,initial=initial))
        frame=shell.frame_locator('iframe[name="suite-Writing"]')
        editor=frame.get_by_role('textbox',name='Edit accepted passage')
        for _ in range(250):
            if desk.call('web-status')['phase']=='ready' and desk.call('web-status')['online'] and site.locator('#proof').is_visible():
                shell.wait_for_timeout(3000)
                if desk.call('web-status')['online']:break
            shell.wait_for_timeout(100)
        assert desk.call('web-status')['online'] and site.evaluate('sends')==0
        assert len([t for t in ctx.pages if t.url==target])==1
        print('Verified clean restart, background reopen, automatic pairing and no automatic generation.',flush=True)
        library_test(True)
        expect(editor.first).to_have_value(original)
    site.evaluate('change()')
    frame.locator('#continue').click()
    try:
        expect(frame.locator('[data-phase="failed"]').last).to_contain_text('working copy changed',timeout=24000)
    except AssertionError:
        print('Post-restart diagnostics:',desk.call('web-status'),[(j['phase'],j['error']) for j in desk.call('snapshot')['jobs']],site.evaluate('sends'),flush=True)
        raise
    assert site.evaluate('sends')==(1 if engine else 3) and editor.input_value()==original
    desk.call('web-resume',name='replace')
    frame.locator('#direction').fill('')
    frame.locator('#continue').click()
    expect(frame.locator('[data-phase="draft"] textarea').last).to_have_value('\nAnswer '+('2' if engine else '4'),timeout=16000)
    assert site.evaluate('sends')==(2 if engine else 4)
    # Keep an unrelated tab in front for chat delivery, Retry and the update.
    # Headless Chromium can report every page as visible. In that case model
    # hidden documents explicitly. Stop the page's recurring timer as well.
    foreground=ctx.new_page()
    foreground.goto('about:blank')
    foreground.bring_to_front()
    background=all(doc.evaluate("document.hidden") for doc in (shell,site,shell.frame(name='suite-Writing')))
    if os.environ.get('SUITE_REQUIRE_BACKGROUND'):
        assert background, 'Disable driver focus emulation before the real background test'
        print('Edge reports both tabs and the Writing frame hidden.',flush=True)
    for doc in (shell,site,shell.frame(name='suite-Writing')):
        doc.evaluate("""()=>{
          if(!document.hidden)Object.defineProperty(document,'hidden',{value:true,configurable:true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
    def freeze_poll():
        shell.frame(name='suite-Writing').evaluate("""()=>{
          const timer=window.setTimeout;
          window.setTimeout=(fn,ms,...args)=>fn.name==='poll'?0:timer(fn,ms,...args);
          if(!document.hidden)Object.defineProperty(document,'hidden',{value:true,configurable:true});
        }""")
    freeze_poll()
    shell.wait_for_timeout(1800)
    def submit():
        snap=desk.call("snapshot")
        job=uuid.uuid4().hex
        desk.call("plan",id=job,base=snap["storyVersion"],page=snap["page"],contextVersion=snap["contextVersion"],
                  direction="Keep the station quiet.",offset=split,blockIndex=0,chatReview=True)
        return job, pool.submit(desk.call,"generate",id=job)
    def complete(task):
        for _ in range(170):
            if task.done():return task.result()
            shell.wait_for_timeout(100)
        raise AssertionError('No completed website task')
    def sent(before):
        # Background tabs suspend requestAnimationFrame, including Playwright's
        # default wait_for_function poller. Check from the external test driver.
        for _ in range(120):
            if site.evaluate('window.sends')>before:return
            shell.wait_for_timeout(100)
        raise AssertionError(('No native click',desk.call('web-status')))
    with concurrent.futures.ThreadPoolExecutor() as pool:
        # A reviewed extension is a new Send at the original cursor. No step
        # commits a temporary copy to the manuscript or exposes a partial draft.
        from urllib.error import HTTPError
        assert site.evaluate('rows()[0].text')==original.split('\n')[0]
        first,task=submit()
        assert complete(task)["phase"]=="review"
        start=desk.call("snapshot")
        point=dict(base=start['storyVersion'],contextVersion=start['contextVersion'],page=start['page'],
                   offset=split,blockIndex=0,chatReview=True)
        carry=desk.call('response',id=first)['draft']+' (reviewed)'
        parent=first
        for guide in ('Move to the next platform.', 'End at the clock.'):
            step=uuid.uuid4().hex
            plan=dict(id=step,parent=parent,direction=guide,carry=carry,**point)
            for wrong in [dict(plan,offset=split-1),dict(plan,carry='')]:
                try:desk.call('plan',**wrong)
                except HTTPError as e:assert e.code in (400,409)
                else:raise AssertionError('Invalid carry accepted')
            assert desk.call('plan',**plan)['phase']=='planned'
            assert desk.call('plan',**plan)['phase']=='planned'
            before=site.evaluate('sends')
            assert complete(pool.submit(desk.call,'generate',id=step))['phase']=='review'
            part=desk.call('response',id=step)
            request=json.loads(part['request'])
            assert not request.get('retryOf') and site.evaluate('sends')==before+1
            expected=[dict(text=t,source='story') for t in (original[:split]+carry).split('\n')]
            assert request['rows']==expected+[dict(text=guide,source='instruction')]
            assert part['draft']==carry+part['response'] and desk.call('export')['text']==original
            assert desk.call('response',id=parent)['phase']=='continued'
            assert all(j['id']!=parent for j in desk.call('snapshot')['jobs'])
            parent,carry=step,part['draft']
        desk.call('deliver',id=parent,note='Checked the route.')
        expect(frame.locator('[data-job="'+parent+'"] textarea')).to_have_value(carry,timeout=10000)
        draft=next(j for j in desk.call('snapshot')['jobs'] if j['id']==parent)
        desk.call('keep',id=parent,hash=draft['hash'])
        assert desk.call('export')['text']==original[:split]+carry+original[split:]
        desk.call('undo-keep',id=parent)
        assert desk.call('export')['text']==original
        print('Verified three linked steps, private intermediate reviews, one combined draft, Keep and Undo.',flush=True)
        prior_rows=site.evaluate('rows().map(({text,source})=>({text,source}))')
        job,task=submit()
        assert complete(task)["phase"]=="review"
        result=desk.call('response',id=job)
        # An unpacked extension runs in an isolated world, so the page's
        # simulated visibility override cannot alter its real receipt.
        assert ('background' if background or not engine else 'foreground') in result['note']
        assert json.loads(result['request'])['path']=='website' and result['draft']==result['response']
        assert 'Mara opened' not in result['request']
        history=profile/'writing'
        def blob(key):return gzip.decompress((history/'objects'/key).read_bytes()).decode()
        record=json.loads(blob((history/'head').read_text()))
        saved=json.loads(blob(next(j['websiteBackup'] for j in record['jobs'] if j['id']==job)))
        assert saved and saved==prior_rows
        desk.call("deliver",id=job,note="Checked the cursor.")
        expect(frame.locator('[data-job="'+job+'"] textarea')).to_have_value(result['response'],timeout=8500)
        print('Verified chat generation and draft delivery with hidden documents and the editor timer suspended.',flush=True)
        # Delay a real native Retry beyond the test host's delivery window.
        # The result must be collected once as a review, never auto-inserted.
        before=site.evaluate('sends')
        site.evaluate('window.slow=true')
        retry=uuid.uuid4().hex
        snap=desk.call('snapshot')
        desk.call("plan",id=retry,base=snap["storyVersion"],page=snap["page"],contextVersion=snap["contextVersion"],
                  direction="Keep the station quiet.",offset=split,blockIndex=0,chatReview=True,parent=job)
        task=pool.submit(desk.call,"generate",id=retry)
        sent(before)
        if engine:
            # Kill the desk document after the native click. Reconnect by ID only.
            shell.reload()
            expect(editor.first).to_be_visible()
            freeze_poll()
            assert editor.evaluate_all("fields=>fields.map(f=>f.value).join('')")==original
        assert complete(task)['phase']=='failed'
        for _ in range(160):
            recovered=desk.call('response',id=retry)
            if recovered['phase']=='review':break
            shell.wait_for_timeout(100)
        assert recovered['phase']=='review' and 'native Retry' in recovered['note'] and 'recovered' in recovered['note'], (recovered['phase'],desk.call('web-status'))
        assert recovered['response']=='\nAnswer '+str(before+1) and site.evaluate('sends')==before+1
        assert desk.call('snapshot')['text']==original and desk.call('web-status')['phase']=='ready'
        site.evaluate('window.slow=false')
        print('Recovered late Retry with no second click, insertion or lost review boundary.',flush=True)
        site.evaluate('window.hold=true')
        before=site.evaluate('sends')
        job,task=submit()
        sent(before)
        desk.call('web-cancel')
        assert complete(task)['phase']=='failed'
        assert not desk.call('response',id=job)['response']
        assert desk.call('snapshot')['text']==original
        assert editor.evaluate_all("fields=>fields.map(f=>f.value).join('')")==original
        assert site.evaluate('sends')==before+1
    print('Verified immutable backup, chat review, delivery, cancellation and no partial insertion.')
    print('Passed scoped setup, cursor suffix, native Retry, Undo, directions, conflict stop and no duplicate sends.')
    expect(frame.locator('[data-job="'+job+'"]')).to_have_attribute('data-phase','failed',timeout=8000)
    files=frame.locator('#files-dialog')
    files.evaluate('d=>d.showModal()')
    check=subprocess.Popen([sys.executable,str(folder/'story-bridge.py'),'--profile',str(profile),'update-suite'],
                           stdout=subprocess.PIPE,text=True)
    try:
        for _ in range(100):
            if check.poll() is not None:break
            shell.wait_for_timeout(100)
        assert check.poll()==0
        refused=json.loads(check.stdout.read())
        assert refused['phase']=='deferred' and 'writing dialog' in refused['message'],refused
        assert not (root/'handoff').exists()
    finally:
        if check.poll() is None:check.terminate()
        check.wait(timeout=5)
    files.evaluate('d=>d.close()')
    # Preserve an unsaved draft while allowing a background restart.
    draft=frame.locator('[data-phase="draft"] textarea').first
    draft.evaluate("""d=>{d.value='Saved before handoff';d.dispatchEvent(new Event('input',{bubbles:true}))}""")
    assert desk.post('updates/launcher',{})['phase']=='checking'
    for _ in range(130):
        if (root/'handoff').exists():break
        shell.wait_for_timeout(100)
    assert (root/'handoff').read_text()=='isolated-launcher'
    record=json.loads(blob((history/'head').read_text()))
    assert any(j.get('draft') and blob(j['draft'])=='Saved before handoff' for j in record['jobs'])
    assert site.evaluate('sends')==before+1 and not foreground.is_closed()
    print('Verified deferred update for open work and background handoff after saving the latest draft.',flush=True)
    site.context.close()

with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
    with subprocess.Popen([*sys.argv[1:], '--website-host', temp],stdout=subprocess.PIPE,text=True) as host:
        try:
            url=host.stdout.readline().strip()
            assert url.startswith('http://127.0.0.1:')
            if __import__('os').environ.get('SUITE_REAL_EXTENSION'):
                run(None,url,Path(temp),p.chromium)
            else:
                browser=p.chromium.launch(channel='msedge',headless=True)
                try:run(browser,url,Path(temp))
                finally:browser.close()
        finally:
            host.terminate()
            host.wait(timeout=8)
