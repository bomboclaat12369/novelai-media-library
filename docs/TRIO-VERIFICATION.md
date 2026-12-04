# Shared Trio verification

Media Library and Battles 2.9.49, companion 2.7.94 (also bundled with Workbench 2.0.99), and After Hours 1.8.0 were tested with the same saved Trio on December 4, 2026. The fixture is **Evening Deal**, card **TR-017**. Read the Set's `after_hours_trios` object from `C:/Codex/Media-Suite/.release-output/trio-shared-fixture/library.json`. Copy the whole fixture directory before running a game or a mutable check against it.

| Face | Original media ID in the shared fixture | X | Y | Zoom |
| --- | --- | ---: | ---: | ---: |
| A♣ | 6efb4ebbe5db4f91b659323e8a9d5ec2 | 0.20 | 0.70 | 1.40 |
| 2♥ | 8bf5abcec93f46df9506e38f169320b4 | 0.65 | 0.35 | 1.15 |
| 3♠ | 1a10eb51aa2143ea92697c51cd86dbae | 0.80 | 0.40 | 1.80 |

The Set ID is `5ad77c04f895458fa1f0c0c14dd81cfe`. The saved Trio key is `a315a315a315a315a315a315a315a315`. Only the second photo is in Main. Crops are keyed by original media ID and travel with the photo when reordered. Coordinates describe the fraction of excess rendered width or height cropped from the left or top after scaling to cover the 840 × 1120 photo window and applying zoom.

## Leaderboard number correction

Library and Battles 2.9.51 derive the on-card number from the current image-board
position, using the same display rule as Duo. The historical fixture above retains
its original manual value. The browser checks insert a legacy value of 123 into a
temporary copy, exercise numberless creation, compare all three faces with MMR
shown and check the number after a recorded change in position. Set editor
previews and unplayed competitors have no displayed number. Hiding matchup
ratings also hides the number. The Set title and character name are independent
of the position. After Hours 1.8.0 used the earlier saved format.

## Repeat the checks

Build the standalone with the pinned project dependencies. The browser checks use Playwright and Edge. Each command below copies the fixture to temporary storage before exercising it.

```powershell
python tools/build-standalone.py
python tests/trio_editor_fixture.py C:/Codex/Media-Suite/.release-output/trio-shared-fixture
python tests/trio_editor_fixture.py C:/Codex/Media-Suite/.release-output/trio-shared-fixture --battles
```

On a different machine, `python tests/trio_shared_fixture.py PATH` creates an equivalent fixture in an empty folder with newly assigned media IDs. Pass that folder to both checks.

- Library checks the three engraved faces and wraparound, changes the order and one crop, saves, reopens, removes, and creates another Trio through the Set editor.
- Battles compares every face in matchup, fullscreen, and leaderboard with the saved photo, crop, name, number and shared overall. Flipping keeps the matchup and vote count intact.
- After Hours checked the same card in pack reveal and album. A 1.7.1 test career retained its flipped Duo and earned Evolution forms during upgrade.
