# Working on Media Library and Media Workbench

- Walker’s standing instruction (2026-11-13) is to test, push, publish and
  verify requested updates in the same task. Honor an explicit instruction
  to hold publication. For new or revised card artwork, show the draft in
  Media Library & Battles and wait for Walker to approve the final design.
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

For every new outfit, hairstyle, accessory or styling trial, use the [fitting workflow](tools/suite-review/OUTFIT.md). Keep the person's recognizable features, face shape and overall build. The old hairstyle, clothing silhouette and lighting are not part of identity. Refit the whole hairstyle from roots to ends. Allow realistic drape, support, shadows, contact and changes in visible skin. When preservation rules degrade quality, investigate their scope and repair it. Reject a mechanically correct result if the styling looks wrong. Compare the finished look with the original references, the strongest prior styling and the base at native and actual display sizes before presentation. Keep rejected artwork for diagnosis only. No automatic approval.
