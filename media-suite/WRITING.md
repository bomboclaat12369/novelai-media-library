# NovelAI Writing

Open **Mode → NovelAI Writing**. Reading, editing, draft review and TXT import/export work locally. **Edit passage** saves as you type. **Manuscript** exports the accepted story as a UTF-8 TXT and imports a website TXT through a selected final line. Import retains the original bytes and the previous working copy. **Switch to previous working copy** reopens it.

In **Writing settings**, paste a persistent NovelAI API token once. Windows protects it for the current user with DPAPI. Import a Xialong preset here or adjust temperature and output length. **Test Xialong** sends one short railway-station prompt. **Continue with NovelAI** sends the recent accepted story, Memory, Author’s Note, activated Lorebook entries and the optional direction. Each generation requires an explicit action. [NovelAI account settings](https://docs.novelai.net/en/text/usersettings/account/) · [Official text API](https://text.novelai.net/docs/index.html)

**Story context** edits Memory and Author’s Note and imports a NovelAI Lorebook. The writing section checks enabled entries and categories, recent-text search ranges, activation keys, always-on entries and cascading keys. Scene directions can activate a character before their first appearance in the passage. The bridge returns the entries selected for a plan. The saved request records the exact context and sampling parameters sent.

Drafts appear beneath their source passage. **Keep** appends a continuation or applies a proposed replacement. **Undo Keep** is available until another story edit. **Set aside** and **Restore** preserve alternatives. A draft based on older accepted text or context remains editable and can be retried. Write a new direction in the box below the drafts before choosing **Retry or revise**.

## Chat workflow

The installed launcher hosts the editor and its authenticated loopback API. Open the Suite once. The shipped `story-bridge.py` uses Python’s standard library. It reads the local launcher port and obtains a Suite session token. The NovelAI credential stays inside the Windows host.

From the source checkout, use `python media-suite/story-bridge.py`. On an updated installation, the same script lives beside the active launcher under `%LOCALAPPDATA%\NovelAI Media Suite\updates\versions\<version>`. For a fresh installation, use `%LOCALAPPDATA%\Programs\Media Suite\story-bridge.py`.

1. Run `story-bridge.py status` through Python to see the current passage ID, revision and account setup. Save `context --out <private-context.json>`. An optional `--direction-file <private-direction.txt>` includes Lorebook activations for the proposed scene. Check the accepted text and the relevant private evidence before planning.
2. Write a private JSON plan with `page`, `base` (the returned `storyVersion`), `contextVersion`, `direction`, optional `lore` and local `evidence` references. Use `intent` of `continue` or `revise`. For a revision of an existing draft, set `parent` to its ID. Provide the same 32-character hex UUID as `id` when resubmitting an identical plan. Run `plan <private-plan.json>` to stage it.
3. On Walker’s explicit generation request, run `generate <id>` once, or use **Generate plan** in the Suite. Run `response <id> --out <private-response.json>` to review the original response, exact request, current revision and draft against the accepted evidence. Record continuity issues or request a revision before delivery.
4. Run `deliver <id> --note-file <private-review.txt>`. Add `--text-file <private-edited-draft.txt>` to deliver an edited version while retaining the original output. The open editor picks up the draft automatically. Walker decides when to keep it.

## Private storage

The Suite reads the workspace pointer in its local application-data folder. On first use it can import the verified reader copy in that checkout’s ignored `novelai-story/private/writing-seed/<source-id>/`. It checks the full original, audited byte prefix and reader digest recorded in `source.json`. Optional `memory.txt`, `authors-note.txt`, `lorebook.lorebook` and `generation.preset` alongside the seed initialize its private settings.

The working copy is kept in `%LOCALAPPDATA%\NovelAI Media Suite\writing`. Its atomic head points to immutable, checksum-verified history records for imports, personal edits, generation inputs and outputs, reviews and Keep decisions. Back up this folder as a unit for complete history. Copy the original source and evidence folder separately. On a different Windows account, enter a new local credential. TXT export transfers the accepted prose.
