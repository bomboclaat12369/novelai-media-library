# Locked character fits

A new garment or hair variation starts with the same immutable, native-size model every time. No regenerated figure can become the deliverable. The editor can supply a separate garment, hair or trim. Treat a raw redraw only as diagnostic evidence. Keep its face, skin, shadows, proportions and pose out of new inputs. Never send head or body pixels from a rejected style as a reference.

## Register once for each view

Use the actual full-figure decision. A portrait approval is insufficient. Register one private `.suite-private/art/locks/<subject>-<view>.json`, with lower-case subject and view, status (`approved` or `trial`), decision text, native width and height, and base and record objects. Each object carries project-relative file and sha256. The record must identify the same output hash. Retain decision evidence for that view. Only explicit user approval may change trial status or replace a base. Preserve the prior record. Never rewrite the registry to make a failed outfit pass.

Measure once on the original, independent of the proposed garment. Set head to [x,0,width,height] containing the whole head from crown through chin, including ears, face and jaw. Extend through all skin contours. Define contact as a tight bust-only rectangle below the head, shoeTop as the first allowed footwear row and waist as {x,top,bottom}, with x inside the isolated torso and inclusive y rows between the arms. Inspect actual masks. Only use rows where the horizontal center run is the torso, without touching arms or hair. When this is ambiguous, stop for an independent clean base or reviewed separation. Do not use overall bounding boxes. The torso checker uses the connected run at 128 or more alpha.

## Make the layers

Use the imagegen skill for new artwork. Never ask it to deliver a changed person as the final outfit. Send only the registered base as a guide to identity and scale. Mark the [route plan](GUIDE.md) purpose outfit or hairstyle, include the view, and use separate style or garment crops without competing faces. Keep raw generations and the exact source record. Cut out only the intended change. Match the garment to the base, never shrink or move the person under it. Retain original hair first. Do not restore the face by blending it back after a redraw.

Create a private plan with subject, view, baseSha256 and layers in back-to-front application order. Each layer needs file, sha256, kind, reason and regions, an array of tight native [x,y,width,height] bounds. Supply lossless 8-bit RGBA PNGs at the exact base dimensions. Outside the intended effect use zero alpha. Retain actual shape masks, not just broad rectangles. Do not copy a whole rendered body into a layer. Never use extra shadows, backgrounds or hair to fake a smaller waist.

- Fit layers come first. Use fabric for the garment only. For a continuous fitted torso set coversWaist to true and fill the original torso all the way across every guide row. Keep the arms separate. The tool clips the fabric to the original opacity and will reject inward gaps. Use contact only for a directly supported local effect such as a changed neckline or lift, contained in the registered contact box. Keep exposed skin and freckle placement untouched everywhere else.
- Drape is a separate outer overlay for material hanging beyond the original silhouette. Accessories, shoes and hair use accessory, shoes and hair respectively. Preserve the underlying body. No layer can repaint the protected head. Hair at head height can extend outside it over transparent canvas. Review an actual new cut requiring changed crown or hairline separately before using that style. A tight garment should not be classified as drape to bypass a failed fit. If a shoe cannot fit without moving the foot, hold that part.
- For hair falling behind the head, use a separate hairBehind layer after fabric and before front strands. By default only fully transparent background pixels receive it, including the empty space beside the crown and under the ears. Inspect the result for an outline on both light and dark. If a fringe is visible, use edgeBlend true on hairBehind for destination-over compositing through partially transparent outer edges only. The four-pixel radius includes diagonal neighbors of fully clear exterior canvas. Trace opacity up to 8 can connect an exterior pocket but cannot start the radius. Alpha 240 and higher stays untouched, even inside the fringe. Interior pixels may also be partially transparent, so never blend throughout the head. Verify the actual ear corners and jaw.
- Report headFringe (changed antialias pixels), emptyHeadPixelsFilled and protected headChanges separately. Compare the unstyled fit against the original verified garment. Hidden hair must restore the exact earlier pixels. Check that there is no light outline, gap or double edge. Do not claim every pixel of a styled rectangle is identical if background or antialias pixels differ.
- No registration, scale change, global retouch, cutout, alpha removal or post-processing on the finished figure. A design that requires a new pose, a different head, or reconstruction of occluded anatomy needs separate review. Keep the requested version on hold instead of guessing. Log rejected derivatives in the local holds.

## Build and verify

Run with Node and sharp from the Suite root. Substitute private file and directory names.

```text
node tools/suite-review/outfit.cjs preflight PLAN
node tools/suite-review/outfit.cjs build PLAN .suite-private/art/NEW-PROOF
node tools/suite-review/outfit.cjs check PLAN .suite-private/art/NEW-PROOF
```

The check independently replays the layers and matches both saved PNGs and the receipt. A different plan, base, registry, layer or output invalidates the proof. Use a fresh directory for each correction. The separate inspect command takes a plan and a candidate PNG for diagnosis. A zero count there cannot qualify a fit.

Inspect fit.png before looking at outfit.png. Compare skin detail, facial boundaries, waist and hip contours, posture, joins, old edges, garment volume and shading at native and display size against the master. Repeat with overlays on light and dark. Remove any layer to diagnose it. The tool enforces the fixed pixels and layer order. It cannot decide whether a patch shows fabric, a painted imitation of skin or misleading shading. Require visual review regardless of the result. Give the user only the checked outfit in Character Art and clearly name any omitted accessories. No self-approval.

## Handoff

For each approved view, retain a private decision JSON with subject, view, plan and folder paths, receipt (SHA-256 of receipt.json), sha256 (outfit.png), approved true, explicit approvalEvidence and review booleans for face, head, body, waist, contact and edges. Never assert approval without the user's decision. Run `node tools/suite-review/outfit.cjs release DECISION` and reference that decision file in the catalog view's outfitApproval before packaging. The packager rechecks each view. A private legacy.json catalogs list can preserve previously approved immutable catalog hashes only. Any changed catalog needs the new proof. No new exemptions, reuse of prior approvals on other art, private evidence or local paths in release payloads.
