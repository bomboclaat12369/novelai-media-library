"""Exercise the installed writing mode and the shipped chat bridge using fixture data."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def verify_instruction_spacing(frame):
    # A restored direction follows a newline. A TXT import may also have
    # a newline after the braces. Neither should create an extra display row.
    frame.evaluate(r"""() => {
        const probe = manuscriptEditor();
        const root = probe.root;
        root.style.cssText = 'position:absolute;top:80px;width:680px;left:32px;background:var(--paper);z-index:4';
        document.body.append(root);
        const check = (v, label) => { if(!v) throw Error(label); };
        try {
            for (const n of [0,1,2]) {
                const left = 'Railway.' + '\n'.repeat(n), right = '\n'.repeat(n) + 'Dawn.';
                const value = {text:left+right,blocks:[{offset:left.length,text:'Show the station.'}]};
                probe.write(value);
                const [a,box,b] = root.children;
                const line = parseFloat(getComputedStyle(a).lineHeight);
                const above = box.getBoundingClientRect().top-a.getBoundingClientRect().top;
                const below = b.getBoundingClientRect().top-box.getBoundingClientRect().bottom;
                check(Math.abs(above - Math.max(1,n)*line) <= 1, 'Incorrect gap before box: '+above);
                check(Math.abs(below + (n ? line : 0)) <= 1, 'Incorrect gap below box: '+below);
                check(JSON.stringify(probe.read()) === JSON.stringify(value), 'Spacing changed saved text');
                if(n===1) {
                    probe.focusAt({offset:left.length,blockIndex:0});
                    check(!a.classList.contains('join-end'), 'Hidden cursor before box');
                    probe.focusAt({offset:left.length,blockIndex:1});
                    check(!b.classList.contains('join-start'), 'Hidden cursor after box');
                    check(probe.position().offset===left.length && probe.position().blockIndex===1,'Cursor moved');
                    b.blur();
                    check(b.classList.contains('join-start'), 'Blank row left behind after blur');
                }
            }
        } finally { root.remove(); }
    }""")
    print('Verified instruction spacing, deliberate empty lines and editable boundary positions.', flush=True)


def verify_writing(page, address, root, section):
    frame = section("Writing", "NovelAI Writing")
    profile = root / "Suite profile"
    helper = Path(__file__).resolve().parents[1] / "story-bridge.py"

    def bridge(*args):
        result = subprocess.run([sys.executable, str(helper), "--profile", str(profile), *map(str, args)],
                                capture_output=True, text=True, timeout=25)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def toggle_reader():
        frame.locator("#menu").click()
        frame.locator("#edit").click()

    expect(frame.get_by_role("textbox", name="Edit accepted passage")).to_have_value("The keeper wound the clock.\nThe third bell sounded.")
    assert frame.evaluate("""async () => {
        await document.fonts.ready;
        return ['Source Sans Pro','Eczar'].every(name => [...document.fonts].some(f =>
            f.family.replaceAll('"','') === name && f.status === 'loaded'));
    }""")
    expect(frame.locator("#passage")).to_contain_text("The third bell sounded.")
    assert frame.locator("#passage p").first.evaluate("p => getComputedStyle(p).fontFamily.includes('Georgia')")
    expect(frame.locator("#setup-note")).to_be_visible()
    verify_instruction_spacing(frame)
    assert page.request.post(address + "api/writing/export", data={}).status == 403
    frame.locator("#continue").click()
    expect(frame.locator("#advanced-dialog")).to_be_visible()
    frame.locator("#api-token").fill("fixture-credential")
    frame.locator("#save-token").click()
    expect(frame.locator("#setup-note")).to_be_hidden()
    frame.locator("#context").click()
    expect(frame.locator("#memory")).to_have_value("The keeper wears blue.")
    expect(frame.locator("#authors-note")).to_have_value("Use short sentences.")
    expect(frame.locator("#lore-summary")).to_contain_text("Clock")
    frame.locator("#lore-search").fill("tower")
    expect(frame.locator("#lore-results summary")).to_have_text("Clock")
    frame.locator("#edit-preset").click()
    expect(frame.locator("#temperature")).to_have_value("1")
    expect(frame.locator("#tokens")).to_have_value("250")
    expect(frame.locator("#top-k")).to_have_value("250")
    expect(frame.locator("#top-p")).to_have_value("0.95")
    frame.locator("#collapse").click()
    expect(frame.locator("#sidebar")).to_be_hidden()
    editor = frame.get_by_role("textbox", name="Edit accepted passage")
    editor.fill("A bell sounded. The keeper set down the key.")
    toggle_reader()
    expect(frame.locator("#passage")).to_be_visible()
    expect(frame.locator("#passage")).to_have_text("A bell sounded. The keeper set down the key.")
    status = bridge("status")
    language = root / "fixture-plan.json"
    language.write_text(json.dumps({"base": status["storyVersion"], "page": status["page"], "contextVersion":status["contextVersion"],
                                   "direction":"Introduce a timetable.", "lore":"The station is still open."}))
    plan = bridge("plan", language)["id"]
    card = frame.locator(f'[data-job="{plan}"]')
    expect(card).to_contain_text("Planned generation")
    assert bridge("generate", plan)["phase"] == "review"
    expect(card).to_contain_text("Awaiting chat review")
    expect(card.locator("textarea")).to_have_count(0)
    response = root / "fixture-response.json"
    bridge("response", plan, "--out", response)
    assert json.loads(response.read_text(encoding="utf-8"))["response"].startswith(" A folded timetable")
    toggle_reader()
    editor.fill("A bell sounded. The keeper pocketed the key.")
    note = root / "fixture-note.txt"
    note.write_text("Checked against the station record.")
    bridge("deliver", plan, "--note-file", note)
    expect(card.get_by_role("textbox", name="Edit draft")).to_be_visible()
    expect(editor).to_have_value("A bell sounded. The keeper pocketed the key.")
    expect(card).to_contain_text("has changed since this request")
    expect(card.get_by_role("button", name="Keep", exact=True)).to_have_count(0)
    toggle_reader()
    frame.locator("#continue").click()
    direct = frame.locator('[data-phase="draft"]').filter(has=frame.get_by_role("button", name="Keep", exact=True))
    direct.get_by_role("textbox", name="Edit draft").fill(" The envelope arrived.")
    direct.get_by_role("button", name="Keep", exact=True).click()
    expect(frame.locator("#passage")).to_contain_text("The keeper pocketed the key. The envelope arrived.")
    # A fresh Edge profile verifies persistence independently of the reader's browser storage.
    # Edge exposes its native download flyout to Playwright as a browser_ui target.
    export_profile = page.context.browser.new_context()
    try:
        reopened = export_profile.new_page()
        reopened.goto(address)
        reader = reopened.frame_locator('iframe[name="suite-Writing"]')
        expect(reader.locator("#passage")).to_contain_text("The envelope arrived.")
        expect(reader.locator(f'[data-job="{plan}"]')).to_contain_text("Checked against the station record.")
        reader.locator("#menu").click()
        reader.locator("#files").click()
        with reopened.expect_download() as download:
            reader.locator("#export").click()
        assert Path(download.value.path()).read_text(encoding="utf-8") == "A bell sounded. The keeper pocketed the key. The envelope arrived."
        session = export_profile.new_cdp_session(reopened)
        tab = session.send("Target.getTargetInfo")["targetInfo"]
        targets = session.send("Target.getTargets")["targetInfos"]
        user_tabs = [t["targetId"] for t in targets if t["type"] == "page" and t.get("browserContextId") == tab["browserContextId"]]
        assert user_tabs == [tab["targetId"]], "Export opened an additional browser tab."
    finally:
        export_profile.close()
    assert page.context.pages == [page], [p.url for p in page.context.pages]
    toggle_reader()
    editor.fill("Dawn. The bell sounded later.")
    editor.evaluate("e => e.setSelectionRange(5,5)")
    editor.press("{")
    box = frame.get_by_role("textbox", name="Instruct Block")
    expect(box).to_be_focused()
    box.fill("Show the empty platform.")
    box.press("Enter")
    expect(editor.last).to_be_focused()
    expect(editor.last).to_have_value(" The bell sounded later.")
    editor.last.press("Control+Shift+Enter")
    inserted = " A folded timetable rested on the sill."
    expect(editor.last).to_have_value(inserted + " The bell sounded later.")
    expect(editor.last).to_be_focused()
    assert editor.last.evaluate("e => e.selectionStart") == len(inserted)
    expect(frame.locator("#undo")).to_be_enabled()
    first_insert = bridge("status")["storyVersion"]
    editor.last.press("Alt+r")
    frame.wait_for_function("version => state.storyVersion > version || !document.querySelector('#message').hidden", arg=first_insert, timeout=6000)
    expect(frame.locator("#message")).to_be_hidden(timeout=500)
    expect(editor.last).to_have_value(inserted + " The bell sounded later.")
    frame.locator("#undo").click()
    frame.wait_for_function("version => state.storyVersion >= version + 2", arg=first_insert)
    frame.locator("#undo").click()
    expect(editor.last).to_have_value(" The bell sounded later.")
    frame.locator("#redo").click()
    expect(editor.last).to_have_value(inserted + " The bell sounded later.")
    editor.first.fill("Morning.")
    editor.last.focus()
    editor.last.evaluate("e => e.setSelectionRange(0,0)")
    frame.locator("#mark").click()
    expect(frame.locator("#mark")).to_have_text("Marked for chat")
    target = root / "point.json"
    bridge("context", "--marked", "--out", target)
    context = json.loads(target.read_text(encoding="utf-8"))
    assert context["accepted"] == "Morning." and context["instructions"] == ["Show the empty platform."]
    assert not context["entries"] and context["offset"] == 8 and context["blockIndex"] == 1
    language.write_text(json.dumps({"base":context["storyVersion"],"page":context["page"],"offset":8,
                                    "blockIndex":1, "direction":"Add a timetable."}))
    inline = bridge("plan",language)["id"]
    assert bridge("generate",inline)["phase"] == "review"
    bridge("response",inline,"--out",response)
    review = json.loads(response.read_text(encoding="utf-8"))
    assert json.loads(review["request"])["prompt"][:4] == [151331, 151333, 151335, 198]
    prompt = "\n".join(m["content"] for m in review["messages"])
    assert "Show the empty platform." in prompt and "sounded later" not in prompt and "three bells" not in prompt
    bridge("deliver",inline,"--note-file",note)
    pending = frame.locator(f'.manuscript-input > [data-job="{inline}"]')
    expect(pending).to_be_visible()
    pending.get_by_role("button",name="Keep",exact=True).click()
    expect(editor.last).to_have_value(inserted * 2 + " The bell sounded later.")
    # Edge exposes its downloads flyout as another target in the main profile.
    # Check the persisted instruction and export together after a fresh reopen.
    with page.context.browser.new_context() as check:
        restored = check.new_page()
        restored.goto(address)
        manuscript = restored.frame_locator('iframe[name="suite-Writing"]')
        expect(manuscript.get_by_role("textbox", name="Instruct Block")).to_have_value("Show the empty platform.")
        manuscript.locator("#menu").click()
        manuscript.locator("#files").click()
        with restored.expect_download() as download:
            manuscript.locator("#export").click()
        assert Path(download.value.path()).read_text(encoding="utf-8") == "Morning." + inserted * 2 + " The bell sounded later."
    assert page.context.pages == [page], [p.url for p in page.context.pages]
    print("Verified Instruct, cursor insertion, Retry, Undo, Redo, cursor-aware chat, inline review and clean export.", flush=True)
    print("Verified the Suite Mode menu, Reader, protected setup, chat bridge, live draft delivery while editing, stale draft, Keep, TXT export and reopen.", flush=True)


def verify_continuous(page, address, root):
    # Local disposable writing host only. All requests go to FixtureNovelAI.
    page.goto(address)
    frame = page.locator('iframe[name="suite-Writing"]').element_handle().content_frame()
    expect(frame.locator('#title')).to_be_visible()
    frame.evaluate("async()=>{await api('configure',{token:'fixture-credential'});await refresh(true)}")
    paragraphs = [f"Platform {i}. " + "The train rolled into the station. " * 4 for i in range(5550)]
    directions = [f"Describe the platform at stop {i}." for i in range(963)]
    lines = [p + ("{" + directions[i // 5] + "}" if i % 5 == 0 and i // 5 < len(directions) else "")
             for i,p in enumerate(paragraphs)]
    source = root / 'Long railway.txt'
    source.write_bytes("\n".join(lines).encode())
    frame.locator('#menu').click()
    frame.locator('#files').click()
    frame.locator('#import-file').set_input_files(source)
    frame.locator('#all-lines').click()
    frame.locator('#import').click()
    frame.wait_for_function("()=>sections.size>=130 && !opening",timeout=30000)
    assert frame.locator('#pages').count() == 0
    chunks = frame.locator('#story-editor > [data-section]')
    count = chunks.count()
    def prose(i):
        return chunks.nth(i).locator('.manuscript-input > .prose')
    def content():
        return frame.evaluate("""()=>state.pages.map(id=>pageEditor(id).manuscript.read().text).join('')""")
    assert content() == "\n".join(paragraphs)
    assert frame.locator('.instruction textarea').evaluate_all("a=>a.map(t=>t.value)") == directions
    expect(prose(-1).last).to_be_in_viewport()
    frame.locator('#menu').click()
    frame.locator('#beginning').click()
    expect(prose(0).first).to_be_in_viewport()
    mid = count // 2
    before, after = prose(mid-1).last, prose(mid).first
    before.evaluate("e=>e.scrollIntoView({block:'end'})")
    at = frame.evaluate("scrollY")
    page.mouse.move(600,400)
    page.mouse.wheel(0,650)
    frame.wait_for_function('y=>scrollY>y+350',arg=at)
    expect(after).to_be_in_viewport()
    before.focus()
    before.evaluate("e=>e.setSelectionRange(e.value.length,e.value.length)")
    before.press("ArrowRight")
    expect(after).to_be_focused()
    after.press("ArrowLeft")
    expect(before).to_be_focused()
    first,second = before.input_value(),after.input_value()
    before.fill(first+"West. ")
    after.fill("East. "+second)
    after.evaluate("e=>e.setSelectionRange(6,6)")
    after.press("Control+Shift+Enter")
    expect(after).to_have_value("East.  A folded timetable rested on the sill."+second,timeout=15000)
    expect(before).to_have_value(first+"West. ")
    frame.locator('#undo').click()
    expect(after).to_have_value("East. "+second)
    correct = content()
    assert correct == "\n".join(paragraphs).replace(first+second,first+"West. East. "+second,1)
    after.evaluate("e=>e.scrollIntoView({block:'center'})")
    frame.wait_for_timeout(420)
    page.reload()
    frame = page.locator('iframe[name="suite-Writing"]').element_handle().content_frame()
    frame.wait_for_function("()=>sections.size>=130 && !opening",timeout=30000)
    chunks = frame.locator('#story-editor > [data-section]')
    assert content()==correct
    expect(prose(mid).first).to_be_in_viewport()
    prose(mid).first.press("Control+Home")
    expect(prose(0).first).to_be_focused()
    prose(0).first.press("Control+End")
    expect(prose(-1).last).to_be_focused()
    prose(mid).first.press('Control+Enter')
    expect(chunks.last.locator('[data-phase=draft]')).to_be_visible(timeout=15000)
    assert content()==correct
    frame.locator('#menu').click()
    frame.locator('#ending').click()
    expect(prose(-1).last).to_be_in_viewport()
    frame.locator('#menu').click()
    frame.locator('#edit').click()
    expect(frame.locator('#passage')).to_be_visible()
    assert frame.locator('#passage > div').count()==count
    frame.locator('#menu').click()
    frame.locator('#files').click()
    frame.locator('#restore-import').click()
    frame.wait_for_function("()=>sections.size===1")
    print(f"Verified scrolling through {count} stored sections and 963 boxes, cross-boundary editing, inline generation, Undo, resume, true end continuation, reading and restore.",flush=True)


if __name__ == "__main__":
    dotnet, dll = sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="SuiteWritingEdge-") as scratch:
        with subprocess.Popen([dotnet,dll,"--writing-host",scratch], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
            try:
                address = host.stdout.readline().strip()
                assert address.startswith("http://127.0.0.1:")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        context = browser.new_context(viewport={"width":1440,"height":920})
                        page = context.new_page()
                        page.goto(address)
                        def section(name, label):
                            page.locator("#mode-toggle").click()
                            page.get_by_role("button",name=label,exact=True).click()
                            tag = page.locator(f'iframe[name="suite-{name}"]')
                            tag.wait_for(state="visible")
                            return tag.element_handle().content_frame()
                        verify_writing(page,address,Path(scratch),section)
                        verify_continuous(page,address,Path(scratch))
                    finally:
                        browser.close()
            finally:
                host.communicate("\n",timeout=20)
            assert host.returncode == 0
