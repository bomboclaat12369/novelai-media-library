# Choosing photo references

Run this review whenever a character receives new photos or needs new likeness evidence. Keep one versioned, private inventory per person. This is a visual decision by the operator. The local checker verifies records, input roles and selections. It cannot see pose or judge resemblance.

## Grade independently

1. Check the latest decisions, exclusions and holds. Account for the whole available pool including recent uploads. Group identical frames, crops, mirrors and re-encodings under one original. Keep aliases, hashes, file locations, exclusions and missing sources. Use a shared family for adjacent shots. Do not count a burst as independent support.
2. Inspect eligible images together, then examine shortlisted originals at useful detail. Determine actual angle at the head, chest and pelvis separately. Look for lens distortion, mirror reversal, tilt, expression, light, occlusion, posture and garment support. Record specific observations and limits.
3. Grade each distinct photo separately for the **target** feature and angle. Do not average scores. An A for a side study may show a useful detail from a different angle. It cannot establish the whole side. Keep grades for other roles unchanged when adding a new decision.

| Grade | Meaning | Action |
|---|---|---|
| S | Primary | Direct, clear evidence of the requested feature at the intended angle, with little distortion. Can anchor this decision. |
| A | Supplementary | Resolves a named visible detail alongside an S. Specify a narrow role and crop out misleading features where practical. |
| B | Verification only | Useful to challenge a result despite a material limitation. Never send for this decision. |
| C | Excluded | Misleading, unavailable for that decision or barred. Omit from selection and comparisons for that role. |

For a face anchor look for a clear eye line, jaw, mouth and hairline at a compatible distance. For a side face check the actual profile. For a build anchor look for a relaxed upright figure with visible proportions and a clear silhouette. A rearward twist, lifted knee, raised arms, heels or a basket can compromise different measurements. Never substitute front width for depth. Keep face, body and marks separate. Grade additional styling evidence for its actual use. An original photo, an approved drawing and a rejected render have different scopes.

## Before generation

- For new defaults, photo-based rebuilds and new model angles, require an S photo for each decision being established. Several A photos cannot fill a missing S. Pause the affected view, explain the gap and ask for the specific missing pose. Do not lower the threshold to fill a quota. Continue independent work.
- Select only complementary, verified inputs. Keep independent evidence from another family for review where available. Show the user the actual ordered images or crops with IDs, grades, intended roles, risks and held-out checks. Wait for the user's shortlist decision before rendering. Reconfirm material changes. Approval of sources never approves an output.
- For ordinary outfits, use the approved base and existing styling checks. Grade any new clothing, hair or makeup evidence for that decision only. No repeated default review. Exclude rejected faces even from body inputs by using measurements or independently inspected head-free evidence when allowed. Follow the stricter of the grade and existing restrictions.
- Compare the saved output at native and display sizes with independent evidence. Record planned versus sent references, disagreement, feedback and remaining gaps. Regrade affected roles when new evidence arrives. Keep prior decisions and reasons.

## Local checks

Run from the project root. Use private project-relative paths and actual SHA-256 values. This example shows the fields for one photo. Include all eligible rows and keep exclusion and duplicate records alongside them.

```json
{"version":1,"subject":"example","axes":["face.front","body.front"],
 "rows":[{"id":"p1","sha256":"<original sha256>","family":"session-1",
          "grades":{"face.front":"S","body.front":"C"},"why":"Clear level portrait. Torso cropped."}]}
```

Run `python tools/suite-review/review.py grades BOOK.json` to find missing primaries. Use a separate [route plan](GUIDE.md#sources) for each angle. Set purpose to `default`, `portrait` for photo-based portrait work, or `turnaround`. Set `view` to the requested angle. Add these fields to the plan and its ordered send entries.

```json
{"grading":{"file":".suite-private/example/grades.json","targets":["face.front"]},
 "send":[{"ref":"p1","for":["identity"],"axes":{"identity":"face.front"}}]}
```

Map identity and jaw to face, physical proportions and pose to body, marks to marks, garment to garment and style to style. Use the original ID and hash even with a crop. An authorized artwork item must declare `kind` as `artwork` and retain its existing approval checks. It cannot count as a primary photo. Only target decisions that require fresh evidence. Record approved carryovers separately.

Run `python tools/suite-review/review.py shortlist PLAN.json`. Review the proposed sources with the user. After agreement put the returned `shortlist` digest and the user's actual `decision` in `grading.review`. Run `route` before generation and again with the sent hashes. Use `history` for older records. The digest binds the ordered inputs and their roles. Only the user can authorize a shortlist.
