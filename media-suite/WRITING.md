# NovelAI Writing

Open **Mode → NovelAI Writing** and type directly in the manuscript. The editor saves on this PC. Open the book menu at the top left to switch passages, choose **Reading mode** or open **Manuscript** for TXT import and export. Import retains the original bytes and the previous working copy. **Switch to previous working copy** reopens it.

**Ctrl+Shift+Enter** or the pen beside the cursor generates at that position. Xialong sees the prose through the insertion point. The result goes straight into the manuscript with the following text preserved. **Alt+R** retries from the original position, **Alt+Z** undoes the insertion and **Alt+Y** redoes it. If the source changes during generation the response stays a separate draft. **Ctrl+Enter** requests a draft at the end of the current passage.

Type **{** to open an Instruct Block. Press Enter or type the closing brace to write below it. Shift+Enter adds another line inside the box. Edit it directly, backspace from an empty box or use its remove button. Each direction stays in its original position among the story paragraphs, including across passage boundaries. A fresh direction opens an empty reply. Earlier directions stay in context until the token window moves past them. These can trigger Lorebook entries. Accepted TXT exports contain prose only. Import reads brace-delimited directions through the selected final line. On upgrade the Suite recovers audited directions on passages that still match the verified reader copy.

**Alt+E** toggles the Story sidebar. **Alt+L** opens Lorebook Quick Access. Search names, keys or entry text. Use the sliders tab for generation settings and Advanced for the token and reader preferences. Switching panels or closing the sidebar saves changes.

In **Writing settings**, paste a persistent NovelAI API token once. Windows protects it for the current user with DPAPI. Import a Xialong preset here or adjust temperature and output length. **Test Xialong** sends one short railway-station prompt. **Continue with NovelAI** sends the recent accepted story, Memory, Author’s Note, activated Lorebook entries and the optional direction. Each generation requires an explicit action. [NovelAI account settings](https://docs.novelai.net/en/text/usersettings/account/) · [Official text API](https://text.novelai.net/docs/index.html)

**Story context** edits Memory and Author’s Note and imports a NovelAI Lorebook. The writing section checks enabled entries and categories, activation keys, always-on entries and cascading keys. Scene directions can activate a character before their first appearance in the passage. The bridge returns the entries selected for a plan. The saved request records the exact token IDs and sampling parameters sent. The private response file also includes readable messages for review.

### Xialong context

The Suite tokenizes locally with the GLM-4.6 vocabulary and sends the request to NovelAI’s official `/oa/v1/completions` endpoint. Ordinary writing uses Xialong’s standard system message, Memory and the opening instruction, story turns, active lore and Author’s Note. No extra writing plan is added. With the edited Default preset the output allowance is 250 tokens. The [model window](https://docs.novelai.net/en/text/models/) starts at 28,672 tokens including output and can grow by 8,192 before a fresh trim.

A disposable comparison matched every token and generation setting of an inline request and verified a streamed response. Long previews matched the tested paragraph boundaries. The Suite estimates the website’s trimming margin, Lorebook search depth and placement from these previews. It keeps a local start position for rollover. Exact cutoff positions can differ with edits, multiple active entries or a different generation history. No browser session is needed for normal use.

Drafts appear beneath their source passage. **Keep** appends a continuation or applies a proposed replacement. **Undo Keep** is available until another story edit. **Set aside** and **Restore** preserve alternatives. A draft based on older accepted text or context remains editable and can be retried. Write a new direction in the box below the drafts before choosing **Retry or revise**.

## Website connection in Edge

**Upgrading from 1.8.0** — Open Writing once to refresh the existing extension folder. Reload **Media Suite · Writing Link** at `edge://extensions`, then refresh Writing. In Advanced, expand **Link a dedicated working copy** and use **Copy story script** to update the existing story-only script in the duplicate to 1.1. Open a fresh tab with **Open linked working copy**. Keep the same link and folder. No new duplicate or pairing is needed.

Writing Link 1.1 keeps matching paragraphs and applies changes in batches of at most 48. It checks the staged prose and instructions before allowing Send. Keep the linked tab open during transfer and delivery. A reconnected Writing tab can collect a pending response without another Send. After a delivery timeout the Suite waits up to five more minutes for a verified result in that session. A late result goes to a draft or chat review, even for cursor insertion. **Resume** ends that wait. Closing the website document or restarting the desktop host can prevent recovery.

Use **Writing settings → Advanced → Link a dedicated working copy**. The API stays available until you enable the website connection. The two paths are independent. A failed website request never switches to the API.

1. In NovelAI, duplicate the story so the new copy has its own story ID. Check its model, preset, Memory, Author’s Note and Lorebook. Use an unmistakable title for the duplicate. Every website Send backs up its prior text and instruction positions locally and replaces its editor contents. Never link the original.
2. Paste the duplicate’s direct link ending in `/stories?id=<story-id>` into Advanced. Confirm that the copy can be replaced and choose **Prepare Edge link**. Copy the extension directory shown there.
3. In your normal Edge profile, open `edge://extensions`, enable Developer mode and use **Load unpacked** with that directory. The extension is generated locally for this Suite address and the selected story link.
4. Choose **Copy story script** in Advanced. In the duplicate, use **Advanced → Edit User Scripts**. Create a script scoped to this story, paste, save and enable it. Open **Open linked working copy** from the Suite in a fresh tab and click **Suite … Allow**. The script requests permission to modify that document. Reload the Suite once after installing the extension.
5. Confirm that Advanced shows the connection. Leave the linked tab open in the background. Subsequent browser sessions remember the pairing and can reopen that tab automatically. If you deliberately close it, use **Open linked working copy**. A sign-in prompt must be completed in Edge.

The Suite sends recent whole passages through the selected point, including all Instruct Blocks within that context. The text after the cursor stays local. NovelAI stores line breaks within one instruction as spaces. The Suite keeps the original multiline block. The website copy controls generation settings and lore. Changes to the Suite’s local API settings do not update the website.

Use **Ctrl+Shift+Enter** for an immediate insertion, **Alt+R** to retry the latest insertion in that website session, or **Ctrl+Enter** for a separate draft. Retry after a lost website session requires a new continuation. The Suite verifies the complete response before inserting it. Use **Advanced → Cancel generation** to withhold partial results. Cancellation cannot retract a request already processed by NovelAI. If a conflict pauses the connection, check the working copy, save any changes you want there, then choose **Resume**. Only check the replacement option if the next Send may replace changed website text. Resume never sends by itself.

When changing the linked story or local Suite address, prepare the link again, reload the extension and install the matching story script in the new duplicate. To stop using the link, select **NovelAI API**, disable the story script and remove the extension. The link folder, backup records and story data are private local files.

## Chat workflow

**Background use from 1.8.2.** Leave one Suite tab in Writing and the dedicated website copy open in the same Edge profile. Both may be behind other tabs. The desktop event stream prompts the editor to fetch new drafts and wakes the connection when a request is queued. Only an explicit generation request can send text. If Edge suspends a document completely, delivery can pause until it resumes. Keep the website document open to preserve Retry and pending results.

For an authorized desktop update, run `story-bridge.py update-suite` from the active installation. It checks for a verified launcher release, asks each open Suite tab to save, and reports the new running version or a reason for deferral. Open work, an unresolved edit, or a pending response can block the restart. No tab needs to be selected. The normal Mode menu still checks all connected programs. Writing Link 1.1.0 continues to work without reinstallation.

The installed launcher hosts the editor and its authenticated loopback API. Open the Suite once. The shipped `story-bridge.py` uses Python’s standard library. It reads the local launcher port and obtains a Suite session token. The NovelAI credential stays inside the Windows host.

For a specific insertion, put the caret in the manuscript and choose **Mark for chat**. Run `context --marked --out <private-context.json>`. Copy the returned `page`, `offset` and `blockIndex` into the plan. The offset counts UTF-16 units in the passage and the index counts preceding instruction boxes. Read `accepted` and `instructions` separately. The remaining passage is available for continuity checks. Changes to the manuscript invalidate the mark. The reviewed draft appears at the marked position and stays editable until Keep.

From the source checkout, use `python media-suite/story-bridge.py`. On an updated installation, the same script lives beside the active launcher under `%LOCALAPPDATA%\NovelAI Media Suite\updates\versions\<version>`. For a fresh installation, use `%LOCALAPPDATA%\Programs\Media Suite\story-bridge.py`.

1. Run `story-bridge.py status` through Python to see the current passage ID, revision and account setup. Save `context --out <private-context.json>`. An optional `--direction-file <private-direction.txt>` includes Lorebook activations for the proposed scene. Check the accepted text and the relevant private evidence before planning.
2. Write a private JSON plan with `page`, `base` (the returned `storyVersion`), `contextVersion`, `direction`, optional `lore` and local `evidence` references. Use `intent` of `continue` or `revise`. For a revision of an existing draft, set `parent` to its ID. Provide the same 32-character hex UUID as `id` when resubmitting an identical plan. Run `plan <private-plan.json>` to stage it.
3. On Walker’s explicit generation request, run `generate <id>` once, or use **Generate plan** in the Suite. In website mode use a continuation with an optional direction and no separate lore override. The duplicate supplies lore. Run `response <id> --out <private-response.json>` to review the original response, request, current revision and draft against the accepted evidence. Website requests record the rows staged for NovelAI. Record continuity issues or request a revision before delivery.
4. Run `deliver <id> --note-file <private-review.txt>`. Add `--text-file <private-edited-draft.txt>` to deliver an edited version while retaining the original output. The open editor picks up the draft automatically. Walker decides when to keep it.

## Private storage

The Suite reads the workspace pointer in its local application-data folder. On first use it can import the verified reader copy in that checkout’s ignored `novelai-story/private/writing-seed/<source-id>/`. It checks the full original, audited byte prefix and reader digest recorded in `source.json`. Optional `memory.txt`, `authors-note.txt`, `lorebook.lorebook` and `generation.preset` alongside the seed initialize its private settings.

The working copy is kept in `%LOCALAPPDATA%\NovelAI Media Suite\writing`. Its atomic head points to immutable, checksum-verified history records for imports, personal edits, generation inputs and outputs, reviews and Keep decisions. Back up this folder as a unit for complete history. Copy the original source and evidence folder separately. On a different Windows account, enter a new local credential. TXT export transfers the accepted prose.
