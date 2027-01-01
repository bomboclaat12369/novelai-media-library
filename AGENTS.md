# Working on Media Library and Media Workbench

- Walker’s standing instruction (2026-11-13) is to test, push, publish and
  verify requested updates in the same task. Honor an explicit instruction
  to hold publication. For new or revised card artwork, show the draft in
  Card Art and wait for Walker to approve the final design.
  A feature using already approved artwork follows the ordinary update rule.
  Follow Walker’s directions about sending work to other chats.
- For any publishing work, read `tools/PUBLISHING.md` first. Use the source
  release workflow or authenticated Git from disk. Never copy generated HTML,
  encoded artwork, ZIPs or Base64 release payloads into chat/tool arguments.
- Read source modules selected by the current release configs. Keep tool output
  bounded; report paths, sizes, hashes and short error summaries, not bundled
  documents or full source dumps. Base64 is not a workaround for a tool limit.
- Run focused checks for the change and affected integrations. Use browser
  checks for UI changes and broader coverage for shared code and data risks.
  Reuse passing results on unchanged code. Let release CI run the pipeline
  suite once unless the pipeline itself changed or a failure needs investigation.
  Keep required publication and payload checks. Packaging alone cannot prove UI behavior.
- Preserve approved artwork and its quality. Do not shrink or regenerate card
  art to work around the upload transport. Do not disable failing checks to ship.
- Announce an update ready only after the published manifest and downloadable
  payload have been verified. Keep failed publication distinct from failed
  verification after a successful push, and preserve the release receipt.
- Preserve useful source, identity, relationship, decision, membership and analysis
  evidence when adding workflows. Use the durable tracking journal and existing
  transaction/outbox helpers; Undo and rebuildable caches are not history stores.
  Keep unknown facts unknown, version derivations, and carry evidence through
  export/transfer/restore. Do not add routine UI clutter or click telemetry.

## Coordinating work

- Keep discussion and decisions with the coordinator. Prefer the existing
  specialist for hands-on work. Keep it here when that avoids a second
  investigation or requires coordinating a shared change. Preserve useful
  context. Chat length alone is no reason to switch.
- Give one owner the change and one owner the integration check. They may be
  the same person. Record the latest decision, remaining limits and next
  action once. Link to the owner's evidence instead of copying every trial.
- During coordinated runs, wait for assigned workers together when possible.
  Check changed results, blockers and suspected stalls. Recheck live state at
  milestones and before reporting. Keep the coordinator out of its own wait
  list. Preserve required usage checks, approvals, deadlines and stop rules.

## Troubleshooting and project skills

Investigate likely causes before asking the user to troubleshoot. Locate the
first stage where the output differs from the intended result. Check source
selection, conflicting evidence, earlier versions, transformations and display
as relevant. Distinguish observed failures from hypotheses and verify the
smallest correction. Ask about preferences, approval or genuinely missing
evidence when the answer will affect the result.

For work in this checkout use the relevant project skill. Character likeness
covers face, build and attachment. Card Art covers illustrations and frames.
Development covers verification and releases. Matching covers labeled
duplicate and Set examples. Wardrobe covers Library clothing descriptions.
Story Content covers optional source-linked rewards. Read
[the review tools](tools/suite-review/GUIDE.md) when using the local checks.
Keep private evidence under ignored storage. Only the user approves artwork.

## Fixed character models

For every character, follow the [photo grading procedure](tools/suite-review/grading.md) before choosing references. Record S primary, A supplementary, B verification only or C excluded by feature and angle. For a new default, rebuild or new reference angle, stop if a required feature lacks an S primary and ask for the specific missing view. Show the exact shortlist and wait for the user's decision before rendering. Reuse approved models for routine styling. Keep grades and photos private.

Use the [character fitting workflow](tools/suite-review/OUTFIT.md) for every styling trial. For a clothing change with the same hairstyle and pose, keep the original upper image intact and fit one integrated clothing edit below the chin using the reviewed neck transition. Compare skin tone, eyes, visible proportions and clothing contact against the original. Stop if a collar, hair or poor registration prevents a clean transition. Review new hairstyles independently. Never trace a face-shaped hole, fit a warped garment or chain outfit drafts. Only the user approves artwork.
