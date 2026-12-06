"""Exercise the working-copy connection offline through an isolated desktop."""
from pathlib import Path
import json, runpy, subprocess, sys, tempfile, uuid, concurrent.futures, gzip
from playwright.sync_api import sync_playwright, expect

folder = Path(__file__).resolve().parents[1]
Desk = runpy.run_path(str(folder / 'story-bridge.py'))['Desk']
transport = """() => {
  const channel = new BroadcastChannel('disposable-duplex');
  const pending=new Map(), memory={}; let receive;
  window.chrome.storage={local:{get:async()=>memory,set:async data=>Object.assign(memory,data)}};
  window.chrome.runtime={id:'test',onMessage:{addListener:fn=>receive=fn},
    sendMessage:m=>m.op==='bind'?Promise.resolve({ok:true}):new Promise(resolve=>{
      const id=crypto.randomUUID();pending.set(id,resolve);channel.postMessage({id,m});
    })};
  channel.onmessage=({data:{id,m,answer}})=>{
    if(m)receive(m,{},answer=>channel.postMessage({id,answer}));
    else {pending.get(id)?.(answer);pending.delete(id);}
  };
}"""
mock = r"""async setup=>{
  let rows=setup.initial||[{text:'Original spare copy',source:'story'}],hooks={},button=document.querySelector('#proof'),base;
  const set=b=>{button.textContent=b.text;button.onclick=b.callback;};
  window.sends=0;window.change=()=>{rows[0].text='Unseen remote change';};
  window.api={v1:{
    story:{id:async()=>setup.id},permissions:{has:async()=>true},
    hooks:{register:(key,fn)=>hooks[key]=fn},editor:{block:async()=>{}},
    document:{scan:async()=>rows.map(section=>({section})),sectionIds:async()=>rows.map((_,i)=>i),
      transaction:async fn=>fn(),removeParagraphs:async()=>rows.splice(1),
      updateParagraph:async(i,row)=>rows[i]=row,insertParagraphsAfter:async(i,a)=>rows.push(...a)},
    ui:{register:async a=>set(a[0]),update:async a=>set(a[0]),modal:{open:async m=>{
      const d=document.createElement('div');d.role='dialog';d.textContent=m.title;
      const close=document.createElement('button');close.onclick=()=>d.remove();
      const field=document.createElement('textarea'),stage=document.createElement('button');
      field.value=m.content[1].initialValue;field.oninput=()=>m.content[1].onChange(field.value);
      stage.textContent=m.content[2].text;stage.onclick=m.content[2].callback;
      d.append(close,field,stage);document.body.append(d);return {close:async()=>d.remove()};
    }}}
  }};
  await Function('return (async()=>{'+setup.script+'})()')();
  window.rows=()=>rows;
  for(const b of document.querySelectorAll('button[aria-label]'))b.onclick=async()=>{
    if(b.textContent==='Retry')rows=structuredClone(base);
    base=structuredClone(rows);
    const e={model:'fixture',continuityId:String(++sends)};
    if((await hooks.onContextBuilt(e))?.stopGeneration)return;
    await new Promise(r=>setTimeout(r,window.hold?3200:160));
    rows.push({text:'Answer '+sends,source:'story'});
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
        elif address.startswith(url):route.continue_()
        else:route.abort()
    ctx.route('**/*',local)
    site=ctx.new_page()
    site.goto(target)
    site.evaluate(mock,dict(script=setup['script'],id=identity))
    if not engine:
        site.evaluate(transport)
        src=(package/'site.js').read_text(encoding='utf-8').replace("location.origin==='https://novelai.net' && location.pathname==='/stories'", "true")
        site.evaluate("()=>{"+pair+"pair.site=location.href;"+src+"}")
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
    original=editor.input_value()
    split=original.index(" Mara opened")
    editor.focus()
    editor.evaluate("(e,p)=>e.setSelectionRange(p,p)",split)
    editor.press('Control+Shift+Enter')
    expect(editor).to_have_value(original[:split]+'\nAnswer 1'+original[split:],timeout=14000)
    assert site.evaluate('rows()[0].text')==original[:split]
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
    if engine:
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
        expect(editor).to_have_value(original)
        for _ in range(250):
            if desk.call('web-status')['phase']=='ready' and desk.call('web-status')['online'] and site.locator('#proof').is_visible():
                shell.wait_for_timeout(3000)
                if desk.call('web-status')['online']:break
            shell.wait_for_timeout(100)
        assert desk.call('web-status')['online'] and site.evaluate('sends')==0
        assert len([t for t in ctx.pages if t.url==target])==1
        print('Verified clean restart, background reopen, automatic pairing and no automatic generation.',flush=True)
    site.evaluate('change()')
    frame.locator('#continue').click()
    try:
        expect(frame.locator('[data-phase="failed"]').last).to_contain_text('working copy changed',timeout=24000)
    except AssertionError:
        print('Post-restart diagnostics:',desk.call('web-status'),[(j['phase'],j['error']) for j in desk.call('snapshot')['jobs']],site.evaluate('sends'),flush=True)
        raise
    assert site.evaluate('sends')==(0 if engine else 3) and editor.input_value()==original
    desk.call('web-resume',name='replace')
    frame.locator('#direction').fill('')
    frame.locator('#continue').click()
    expect(frame.locator('[data-phase="draft"] textarea').last).to_have_value('\nAnswer '+('1' if engine else '4'),timeout=16000)
    assert site.evaluate('sends')==(1 if engine else 4)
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
    with concurrent.futures.ThreadPoolExecutor() as pool:
        job,task=submit()
        assert complete(task)["phase"]=="review"
        result=desk.call('response',id=job)
        assert json.loads(result['request'])['path']=='website' and result['draft']==result['response']
        assert 'Mara opened' not in result['request']
        history=profile/'writing'
        def blob(key):return gzip.decompress((history/'objects'/key).read_bytes()).decode()
        record=json.loads(blob((history/'head').read_text()))
        saved=json.loads(blob(next(j['websiteBackup'] for j in record['jobs'] if j['id']==job)))
        assert saved and saved[0]['text']==original.split('\n')[0]
        desk.call("deliver",id=job,note="Checked the cursor.")
        expect(frame.locator('[data-job="'+job+'"] textarea')).to_have_value(result['response'])
        site.evaluate('window.hold=true')
        before=site.evaluate('sends')
        job,task=submit()
        site.wait_for_function('before=>window.sends>before',arg=before,timeout=12000)
        desk.call('web-cancel')
        assert complete(task)['phase']=='failed'
        assert not desk.call('response',id=job)['response']
        assert desk.call('snapshot')['text']==original
        assert editor.evaluate_all("fields=>fields.map(f=>f.value).join('')")==original
        assert site.evaluate('sends')==before+1
    print('Verified immutable backup, chat review, delivery, cancellation and no partial insertion.')
    print('Passed scoped setup, cursor suffix, native Retry, Undo, directions, conflict stop and no duplicate sends.')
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
