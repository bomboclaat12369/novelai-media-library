# Character fitting and presentation review

Preserve the person's face, face shape and overall build. A good fit must also match the requested design. If preserving pixels produces an unnatural look, locate the conflicting constraint and fix its scope. Treat a technical pass and a visual comparison as independent requirements.

## Source and geometry

Use the actual full-figure decision. A portrait approval is insufficient. Register one private `.suite-private/art/locks/<subject>-<view>.json`, with lower-case subject and view, status (`approved` or `trial`), decision text, native width and height, and base and record objects. Each object carries project-relative file and sha256. The record must identify the same output hash. Retain decision evidence for that view. Only explicit user approval may change trial status or replace a base. Preserve the prior record. Never rewrite the registry to make a failed outfit pass.

Use the original, not the proposed garment, for measurements. The head rectangle is the **search area** for hair and facial identity. It is not a hairstyle template. Include the crown, ears and chin. Define contact as a bust-only rectangle, shoeTop as the first footwear row and waist as {x,top,bottom}. Check each center-connected torso span at alpha 128 separately from nearby arms or hanging hair. Exclude unreliable measurements. Use the selected view's own geometry, including its distinctive proportions.

## Changing clothes on a fixed view

Use this route when expression, pose and hairstyle stay the same. Use a confirmed standing master or an explicitly named provisional trial. Inspect the original eyes, skin and attachment first. Hold if the baseline itself has a defect. Do not substitute a portrait for the standing view. Review the portrait separately at comparable scale.

1. Route the registered view as the only identity source. For an authorized render use the imagegen skill to edit the clothing in context, using garment references that exclude competing faces. Ask for the original canvas, head, proportions, stance and lighting. Keep the untouched returned file and input evidence. Never use a previous outfit as the next identity input.
2. Check the whole drawing and visible anatomy before measuring. Inspect at native size. Check shoulders, waist, hips, leg length, hands, trim, skin contact and shadows. Clothing can change the visible outline. Stop on drift. Even a convincing edit can alter the eyes and introduce patches of color. Treat the generated head as unused.
3. On the two unscaled images, identify a continuous strip of exposed neck below the chin and its shadow, above straps, trim, necklaces or a collar. Look at both edges. A minimum of six rows is needed including the two endpoints. Do not guess coordinates from another view. If clothing touches the jaw, hair crosses the strip, the neck is displaced, or light changes abruptly, stop. Plan a separate contact or hairstyle study. Never cut around the face or paint over a bad join.
4. With authorization to assemble locally, create a private plan containing subject, view, baseSha256 and an integrated object. The object contains purpose "clothing", file and sha256 of the intact edit, band [firstRow,lastRow] using native inclusive rows, clearNeck true after inspection, and waist "fitted" or "covered". Use covered only for a genuinely obscured waist and document the occlusion. No extra layers. Run preflight, build and check below. Read the result again from disk.
5. The base remains exact through firstRow. The area starting at lastRow comes entirely from the clothing edit. Only the intervening neck rows transition. The tool bounds edge displacement, silhouette breaks and local skin differences. For visible fitted waists it compares median width and center over isolated spans. These are conservative checks for obvious changes. They cannot prove correct anatomy, color or identity. Check for a ledge, two shadows, a strap remnant or an abrupt color change at native size, enlarged and at normal display size against both backgrounds.
6. Compare the finished eyes, brows, lashes, iris details, cheek and forehead shading, freckles and mouth with the original in the same framing. Feature coordinates alone can miss a visibly different person. Reject blotchy or uneven color. Require exact preservation above the transition for this method, and inspect the entire lower silhouette separately. Add eyes, skinTone, neckTransition and bodyOutline observations to the presentation review. For covered waists add occlusion. Record what remains uncertain. A trial still needs the user's decision.

## When hair or facial contact changes

Review the hairstyle at head-and-shoulder detail before combining with clothing. Let strands overlap the skin and cast shadows naturally. Compare the visible features with the clean master. Do not invent evidence under occlusion. If the hair overlaps a collar or crosses the neck transition, the clothing-only method is inapplicable. Hold for a specific contact plan. Never reuse an altered face as a hair guide.

## Historical layer proofs

The following layer and contour options exist to reproduce and diagnose earlier studies and verify existing decisions. Do not use contour clipping for new hairstyles or stretch a separate garment onto a character. An old technical pass does not validate the appearance.

### Earlier styling and clothing

Use the imagegen skill for new art. Use the actual garment or hairstyle references for design and the selected person's base for structure. Supply crops without competing faces. See [reference routing](GUIDE.md). Compare the strongest earlier styling even if its anatomy was rejected, but do not transfer that anatomy. Document any deliberate adaptation. Inspect fit, color and scale on the person early. A swatch alone rarely conveys the cut or the way light falls across the garment.

Create a private plan with subject, view, baseSha256 and an ordered layers array. Each layer supplies file, sha256, kind, reason and tight regions in native [x,y,width,height] coordinates. Use registered 8-bit sRGB RGBA PNGs at the base size. Keep untouched areas transparent and preserve the masks. Do not bake in another person, alter the base to match a garment or use the previous outfit as the next master.

- Use surface with effect exposure, fit, support or shadow to reconstruct newly visible skin, remove old garments or fit the neckline, folds, skin contact and light. Mask only the affected regions. Preserve unrelated markings. Use contact for a tightly bounded bust change. Do not force broad straps or lower hems just to hide the old clothes.
- Fabric is for material following the existing form. Set coversWaist true on a continuous fitted waist and check its visible edges separately from the arms. Keep the original waist under loose clothing. Garment fit layers retain the underlying coverage. Add drape above them where real fabric hangs beyond the outline. Accessories and shoes have their own accessory and shoes layers. Do not shorten the legs to fit heels. Check at normal display scale for stretched motifs, flat shading and disconnected seams. Compare print size, contrast, strap width, neckline, leg openings, trim and each requested accessory against the target, not just the previous revision.
- For high soles, set shoeExtension to the extra number of rows needed below the master, up to 15% of its height. Only the shoes layer uses the taller canvas. Keep the original top left origin and foot positions. Use transparent padding elsewhere. The fit stays native size and the styled proof includes the extension. Check downstream framing before use. Never crop shoes or shrink the person to satisfy a fixed canvas.
- Physical changes caused by the outfit are appropriate. Whole-body regeneration, shifted posture and an unrelated change of build are not. When a design needs a different pose, framing or new evidence, separate that decision from accepting a weaker fit.

### Earlier hair layers

Use a separate private `.suite-private/art/locks/<subject>-<view>-hair.json` tied to the exact subject, view and baseSha256. Draw protectedRows on the unstyled master, from the actual upper boundary of the visible forehead through the chin. Supply [y,left,right] at contour changes, with inclusive coordinates and the last row at the bottom of the head rectangle minus one. Interpolation rounds outward. Inspect the contour over the base before use. It must protect facial features and the cheek and jaw lines, without locking tied-back roots, ears or background into the next hairstyle. Never move the facial outline to accommodate a failed draft.

For loose or replaced hair set hairIntent to loose or restyle. Fit one continuous front layer of kind hairStyle spanning the part, crown, temples, sides and lengths. The tool protects the facial contour automatically. Check the texture at the boundary and make the hairline transition natural. Place rootZones on existing hair, on both sides of the part and at both temples. Each is a small rectangle on the old hair to verify coverage by the new style. At least 70% of each anchor needs alpha 128 or higher. This test catches skipped roots. It cannot judge direction or quality. Check for a second crown, seams over the ears, a pulled-back style underneath loose hair, mismatched color, exaggerated volume, parallel curtains or ends without natural taper. Reject a disconnected hairstyle even when every pixel test passes.

Use hairIntent retainRoots only when the actual hairstyle keeps the roots, for example a change at the end of a tied ponytail. Use hair for outer strands that stay outside the original head. Do not relabel loose hair as retained roots. Only a deliberate front overlay may cover ears. Capture the face under the hair separately and verify removal restores the fit.

- For hair falling behind the head, use a separate hairBehind layer after fabric and before front strands. By default only fully transparent background pixels receive it, including the empty space beside the crown and under the ears. Inspect the result for an outline on both light and dark. If a fringe is visible, use edgeBlend true on hairBehind for destination-over compositing through partially transparent outer edges only. The four-pixel radius includes diagonal neighbors of fully clear exterior canvas. Trace opacity up to 8 can connect an exterior pocket but cannot start the radius. Alpha 240 and higher stays untouched, even inside the fringe. Interior pixels may also be partially transparent, so never blend throughout the head. Verify the actual ear corners and jaw. With a face guide, edgeBlend also allows background hair to show through the exterior-connected clear margin and its antialiased edge. The check compares the exact composite there. Foreground hair remains clipped to the outside of the face.

## Build, check and present

Run from the Suite root with Node and sharp, using fresh private output directories.

```text
node tools/suite-review/outfit.cjs preflight PLAN
node tools/suite-review/outfit.cjs build PLAN .suite-private/art/NEW-PROOF
node tools/suite-review/outfit.cjs check PLAN .suite-private/art/NEW-PROOF
node tools/suite-review/outfit.cjs present ASSESSMENT
```

Review fit.png, outfit.png and the references side by side on light and dark backgrounds at full and intended size. Replay from the original source to check the saved file. A styled head can differ where there is hair. Report protected face changes separately. Compare the visible body shape and interactions between clothing, shadows and hair. A close-up alone can miss an obvious problem in the complete figure.

Prepare a private assessment with plan and folder paths, fit and outfit hashes from receipt.json, an array of references with file, sha256 and purpose, an unresolved list and observations. For each observation record pass and a specific note from actual inspection. Required keys are identity, proportions, lightAndDark, displaySize and requestedDetails. For hair add partToEnds, templesAndEars and toneAndVolume. For garments add cutAndFit, colorAndPrint and materialAndShadows. Record missing requested items or failed comparisons as unresolved. Fix them before presenting. A separated test must identify its agreed scope. The present command rechecks the assets and review evidence. It cannot judge taste or approve artwork. Show only the reviewed draft in Character Art. Historical proofs do not constitute visual approval.

## Handoff

For each approved view, retain a private decision JSON with subject, view, plan and folder paths, receipt (SHA-256 of receipt.json), sha256 (outfit.png), approved true, explicit approvalEvidence, a presentation reference containing the assessment file and sha256, and review booleans for face, head, body, waist, contact and edges. Never assert approval without the user's decision. Run `node tools/suite-review/outfit.cjs release DECISION` and reference that decision file in the catalog view's outfitApproval before packaging. The packager rechecks each view. A private legacy.json catalogs list can preserve previously approved immutable catalog hashes only. Any changed catalog needs the new proof. No new exemptions, reuse of prior approvals on other art, private evidence or local paths in release payloads.
