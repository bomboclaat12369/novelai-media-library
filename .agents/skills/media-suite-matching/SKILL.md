---
name: media-suite-matching
description: Evaluate changes to Media Suite visual duplicate detection and Set matching against labeled cases, misses, lookalikes and prior results. Use when investigating false positives or omitted candidates.
---

# Match evaluation

Identify the two original media IDs, fingerprints, post membership and status before diagnosing a visual miss. A retained file can appear under multiple posts. Check actual eligibility, current paths, quarantine, replacements, exclusions, pending imports, review history and caches. Trace inclusion, candidate retrieval, scoring, cutoffs and display separately. Record the first divergence.

Preserve the reported pair and a realistic opposite case in a local private fixture with user decisions and provenance. Distinguish exact bytes, same photo with a crop or overlay, different poses from one shoot, and unrelated outfits. A near-duplicate label and same-Set label are independent. For Set matching include same outfit in a different setting and similar backgrounds with different clothing. Keep uncertain pairs outside pass/fail counts.

Run the actual changed matcher on the same frozen inputs and settings. Capture the raw score, rank, build, threshold, active filters and the boolean outcome at the relevant review boundary. Keep retrieval misses separate from demotion. For top-k questions use the same k on both builds. Compare both outputs against the same labels with [the cases command](../../../tools/suite-review/GUIDE.md). Review newly introduced errors before changing global thresholds. Split examples by post or shoot when tuning and evaluating. Keep tests read-only on originals. Never let a regression run move files or imply approval of a duplicate.
