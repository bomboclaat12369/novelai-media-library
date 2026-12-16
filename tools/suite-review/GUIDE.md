# Private Suite review tools

Run from the Suite root with Python 3.11+ or Node with sharp. Keep plans, local paths, reviews and originals under the ignored `.suite-private/` or existing private storage. A sheet includes local file URLs. Never publish the generated output. None of these commands sends an image to a generator or changes a master. For standing figures read [the review method](fronts.md).

## Sources

Keep the local connection in the ignored `.suite-private/art/reference-library.json`. Its `file` is the absolute path to the active library.json and `store` is its verified `_tracking_store`. Never publish either. Use `review.reference_pool(root, character_id)` for Library discovery across Set and Main photos. Re-read it at recommendation time. Verify original bytes, availability, owner, holds, family and angle before use. Each Library plan must include `library_character_id` and each Library original must carry `library_media_id` and `sha256`. For crops retain the original item and its frame provenance. Record known aliases in the grade book. Keep uncertain matches separate for inspection.

Run `shortlist` again before confirmation and `route` immediately before handoff. Old applies across roles including verification. Removing Old permits a fresh evaluation. Never treat a saved sheet, a cached score or an earlier approval as live eligibility. Keep historical grades as evidence.

Before a new default, portrait from photos or reference angle, follow [reference grading](grading.md). Run `grades` and `shortlist` before `route`. Preserve the user's actual selection separately from approval of the finished drawing. Use `history` for earlier studies.

For clothing and hair changes follow the [fitting workflow](OUTFIT.md) and route the registered view with purpose `outfit` or `hairstyle`. Clothing references guide style and garment only. For clothing alone verify the saved head against the original and inspect the neck before sharing.

`python tools/suite-review/review.py route plan.json` checks an ordered proposal before an edit. Compare the resulting file list with the actual tool inputs. Run again with the recorded `sent` hashes after the request. A pass verifies the record, not which features a model actually used. Independently check approval, identity, orientation and crop contents. Always record roles from the visible original. The script does not infer posture or permissions from pixels.

Use a JSON object with a single subject, an items list and ordered send entries. The following example omits real files and shortens the checksum for illustration.

For a completed repair run `python tools/suite-review/review.py history plan.json` to audit the original and supplied bytes against the recorded `sent` order. It labels every result as historical and reports known defects on the input or its parent. It never clears a hold. The normal route command still refuses held sources. Use the character repair workflow's scoped preflight for targeted source repairs.

```json
{
  "subject":"subject-1",
  "items":[{"id":"A","subject":"subject-1","file":".suite-private/front.jpg","sha256":"…","role":"Cheek contour","avoid":"Body scale","allows":["identity"],"risks":["lean"],"use":"input","family":"shoot-1-frame-3"}],
  "send":[{"ref":"A","for":["identity"]}]
}
```

- Keep hashes as lowercase SHA-256. Add `exclude` for barred source and crop hashes. Retain the same family on near-duplicates or crops. A review-only family must stay independent. If sending an existing crop add `frame` to that send entry with file, sha256, source hash in `source` and original pixel rectangle `box`. A frame inherits the parent’s risks. Use the existing character approval checker for edits. Never promote a historical source based on a route check.
- Use `input` for a source, `target` for a visual goal, `check` for independent evidence, `review` for a candidate and `history` or `hold` for diagnostics. Mark issues explicitly. Mark observed risks from close, lean, armsUp, kneeling, seated, heels, crossed, mirrorUnknown, hiddenJaw, tilt and covered. Use an empty list only after review. Supported roles are identity, headScale, build, chinGap, height, legs, shoulders, stance, torso, hips, waist, marks, leftRight, jaw, garment and style. Record narrower uses in role. The check rejects incompatible recorded roles even when someone accidentally lists them in allows.
- Historical comparisons can combine several runs. Label the stage for each input. Use an individual route plan for each actual generation. For planned changes use the existing scoped approval checks on top of this record.

## Review sheet and pixel comparison

`python tools/suite-review/review.py sheet plan.json .suite-private/review.html` creates a new offline file. Add title, mode (figure or card), status, limits and panels. Each panel has name, note and views. Each view has ref and optional title or normalized crop [left, top, width, height]. The crop is for display only. Use `cut: true` for transparent figures. Optional item lines map head, shoulders, waist, hips, chinGap, headHeight, torso or legs to [x1,y1,x2,y2] in native pixels. Use the same landmarks across views. No missing ratios are guessed. Rebuild to verify source hashes again when files change.

`node tools/suite-review/protect.cjs proof.json` compares registered lossless PNGs at the same resolution. Supply candidate with file and sha256, and a baselines array. Each baseline needs file, sha256, label and allow rectangles. Optional protect rectangles override allow. Rectangles use integer [x,y,width,height]. Compare against the original master and previous revision with the appropriate allowed differences for each. Exit status is nonzero on changes outside allowed regions or protected islands. A clean comparison cannot detect inherited faults. Inspect joins and old outlines on dark and light at both native and use size. Never expand a mask simply to pass.

## Measure and compare

- `python tools/suite-review/review.py metrics events.json` groups chronological attempts by subject, job and kind. Use a new job for a later change to approved work. Each row needs those keys, a unique attempt and result (technical, pending, approved or revise). Add checks for face, build and attachment, cause for a retry, and known integer counts for renders, fixes, escaped defects in escaped, and minutes. Unknown totals stay null. Update the pending decision in the existing attempt. Retain the source decision history.
- `python tools/suite-review/review.py cases labels.json actual.json` compares two arrays by id, kind (duplicate or set) and ordered hashes for the originals. Labels carry expected (boolean) and decision evidence. Actual rows carry build and match (boolean). Exit nonzero on an omitted case, a fingerprint change, a miss or a false positive. Keep evidence and matcher settings with each run. The command compares results, it does not run the matcher.
- `python tools/suite-review/review.py scope origin/main` reports a minimum release component set from staged, unstaged, committed and untracked paths relative to that base. Review the actual release configurations, dependencies and all unclassified paths before deciding. Use the checkout where changes are being released.
