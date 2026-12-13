# After Hours — Club, Studio & Resort

Choose two founders, grow the Club, collect cards, direct shoots and host
Resort guests. All three venues share a roster, a budget and a three-minute
night.

## Play on this Windows computer

1. Open **After Hours** in Media Suite. In the local development workspace,
   double-click **`C:\Codex\After-Hours-Codex\PLAY-AFTER-HOURS.bat`**.
2. Leave the launcher window open. The browser opens
   **http://127.0.0.1:8877/game/**, accessible only on this computer.
3. Choose your own two founders when starting a new save. Later launches load
   your existing game; verification uses separate QA saves.
4. Close the launcher with Ctrl+C when finished. Reopen it to resume.
   An unfinished night keeps its speed and running or paused state. Time spent
   with the server shut down does not advance the night.

To apply local code updates, open **Saves & new career** and click **Restart game**. It makes
a backup, restarts the local server and reconnects the page automatically.
Keep the launcher window open. If the game was already running before this
button was added, close and reopen the launcher once to enable it. The button
loads code already updated on this computer; it does not download updates.

The ignored `game/local.json` is configured for the supplied library folder
and working Python runtime on this computer. The launcher checks that
configuration, Python on PATH, then the bundled Codex runtime. Python 3.10+
is required. The game needs only the standard library; Node, npm, Pillow,
an AI model and a story file are not required to play. Pillow is used only
by optional media-verification tools/tests.

`Start-Demo.bat` uses a separate synthetic catalog with placeholder portraits.
`Start-With-Library.bat` accepts the same options as the main launcher:

- `-Library "C:\path\to\Media Library"` selects another folder or library.json.
- `-Port 8878` selects another local port if 8877 is in use.
- `-NoBrowser` leaves browser opening to you.
- `-Check` checks Python and SQLite without opening a save.
- `-Save "C:\path\new.sqlite3"` selects a separate save file.

The launcher runs the restored companion's **game-only** entry before its
normal library store or updater initializes. It reads metadata, rankings,
thumbnails and originals, and writes separate game data. The source companion
also exposes `/game/` and an Open After Hours button. The installed production
companion was not replaced or updated.

## The operating loop

A **♛ Boss client** can visit once per night. Each eligible private-room
booking has a 1% chance. The host needs 12 energy beyond the normal cost
and time for a second round before closing. The package pays an extra $80
and includes both rounds. The room tracker, Play summary and Night Reports
show the encounter. The second round runs automatically.

**Manage → Phone → Story** offers optional reading rewards. Finish the
last paragraph and mark the scene read. Scene 3 gives a Gold bookmark.
Scene 8 unlocks Patricia’s white-and-black sporty set. Scene 12 gives a
Closing bookmark and her pink floral long dress. Use a bookmark in
Collection to reopen its scene. The outfits are gameplay bonuses. They
stay available when Patricia joins later. Existing read receipts count,
and the regular wardrobe milestones still work.

Choose two founders, then select **Play tonight**. The night runs to the
next decision and continues after each choice. The morning shows your
net earnings. **Choose a pack** opens the shop. Review the cash left after
the purchase and the next night’s wages and upkeep before choosing **Open
pack**. Turn over a card and select **View photo** to see its original.

**Play** uses the current assignments. When the Club has tired staff or
more people than positions, you can preview a suggested lineup. It rests
the affected staff for one night and keeps signed work, booked coverage,
training and equipment in place. **Watch in the Club** opens the live
view. **Manage** gives access to the full venues, team, phone, expansion
and reports. Backups and the option to start over are in **Saves & new career**.

Open **Manage → Phone → Calendar** before a shift to start a seven-night engagement
with someone on your team. The quote lists the fee, assignment and any
one-night coverage. Signed Studio and Resort reservations take priority.
Your usual plan returns the next night. On the third and seventh nights,
the available dates reflect the lead’s actual work. Miss a target and a
makeup date opens. Upcoming dates can wait until you have time to play them.

**Play to next decision** runs the live venues under your current plan.
The phone can remember an order to pass private-room extras in this mode.
Other choices still stop the clock. The weekend album deal exchanges
some of the cash fee for a Standard pack voucher on completion.

**Manage → Phone → Story** opens selections from a separately configured local
export. A completed night or a pack unlocks the first selection. Reading
progress is saved per career. The game checks the source, index and
paragraphs before displaying them. On Windows the private configuration
is `%LOCALAPPDATA%\AfterHours\story-source.json` with `source`, `index`
and `index_sha256` fields. A separate installation can set
`AFTER_HOURS_STORY_CONFIG` to another configuration file. The game also
runs without a story source.

- **Prepare:** choose prices, assignments, rest/training and equipment. Save
  up to twelve named plans. Auto assign respects reservations and tired
  workers. Every employed person receives $30/night, including at rest.
- **Watch the night.** Three minutes pass at 1×. The next night opens at your
  saved speed, up to 8×. Each private room runs its own bookings with different
  durations. Select a room to see the ordered stages, the current action and
  earned photos or videos. Offers from every room still reach you.
- **Answer offers.** The number of events varies each night. Club and team
  opportunities roll independently, and each active Studio shoot and Resort
  stay brings its own decision. Private-room clients can make up to four
  additional requests across the venue. An offer pauses the clock. Choosing
  an option resumes your selected speed. Finish night uses the free defaults
  for unanswered offers.
  A client can buy an activity, a specific finish, extra time or a repeat round.
  A finish follows the last actual activity and the client’s paid permissions.
- **Group bookings.** A client can pay $95 to hire a second available worker.
  This spends 8 energy from the original worker and 10 from the partner. A
  resting worker or available lounge host can join through cleanup. Alternatively,
  another client can pay $75 to join for 10 worker energy. Each guest has a
  separate first round, wallet and paid extras. Both offers are rare. The join
  fits inside the existing booking. The timeline names the participants.
- **Collect and grow:** settle once, open earned/purchased packs, equip cards,
  use extra copies for mastery, optionally recruit and expand. A first pull
  waives that person's hiring fee; it never starts payroll automatically.
- **Studio.** Open from night 4 after 18 Club bookings for $650 plus $14 upkeep
  per position. Start with three photo briefs and two adult films. A feature
  can reserve a lead and a co-star on the same set. Each night has six steps.
  On-set choices include pickups, a higher-risk photo cover commission, Club
  publicity and a paid alternate film cut. Longer successful projects award
  Standard vouchers and sometimes an extra Studio card. Six successful shoots
  unlock a four-night high-budget photo commission. Its $350 deposit secures
  a $1,450 base fee and two vouchers on successful delivery. The client can
  offer an $80 license fee at settlement in exchange for one of those vouchers.
- **Resort.** Open after two Studio deliveries for $1,250 plus $24 upkeep per
  suite. Pick a host, package and service plan for a named guest. Matching
  service to the guest’s preferences improves satisfaction. Handle guest
  requests or offer a paid private booking during the stay. It takes the
  host away from overlapping suite service. Satisfied guests can return and
  pay a $10 nightly premium. Complete three stays with returning guests to
  unlock a three-night VIP stay for new or returning guests. It costs $240
  to reserve at a $300 base nightly rate. An optional $60 farewell reception
  earns an extra $160 at checkout if the guest reaches 90/100 satisfaction.

Both booking desks show progress and let you preview the terms before you
qualify. Completed work from earlier versions counts. The qualifying night's
report links directly to the newly available booking.

During preparation, the Club shows what you still need to open the next
department. Before you pay an opening fee or reservation deposit, you can see
what you'll have left after the next night's wages and upkeep. Each contract
quote shows when you get paid. At checkout, the morning report includes the
guest's satisfaction and the bonus paid. A Studio delivery that earns a card
lets you open it from the receipt.

**Your team** shows the actual lead, co-star or host, the reserved dates and
each worker’s usual Club assignment. Open **Staff schedule** for the next
seven nights. In **Night reports**, choose a night to see how much revenue
each venue received and what the business spent on wages, upkeep, training
and decisions. Each completed contract shows its return after the deposit
and direct guest costs, divided by the nights each person was reserved.
A three-night film with two cast members uses six staff-nights. Wages and
upkeep appear in the night totals. Older reports show the breakdown their
saved figures support.

Studio and Resort use the Club’s illustrated floor, character view and fixed
media frame. Each has its own schedule, activity history and receipts. A
decision appears across the three venues, and the night continues after a
choice. Contracts already booked in older versions keep their original terms.

One person cannot occupy two departments on the same date. Projects, stays
and club work advance together with shared money, energy and career skills.
Reservations override a retained club plan. Cancellation frees the dates;
the deposit is not refunded. Equipment is locked for each shift. Starting
strengths and training focus are configurable game rules, not personal traits
inferred from photographs.

Club expansion supports six private rooms and three lounge positions, plus
reception and recovery improvements. Studio and Resort each support six
positions. The roster has no twenty-person cap; larger teams can rotate
through work, rest and training. Keep a payroll reserve when buying capacity
or paying deposits. If the next night is unaffordable, a recovery break
restores an operating reserve and energy and moves the remaining reservation
nights two days later. Work already done keeps its original dates and
payments. You keep your collection and facilities.

## Cards and source preservation

Choose **View photo** on a revealed pack slot or in your collection to open
the original photograph inside the game. Use the arrows to browse revealed
photos in that pack or earned photos across the current album filter. Choose
**Actual size** to inspect the original pixels. **Back** or Escape returns to
the card you opened. Browsing photos preserves your equipped face.

**Favorite** marks the photograph for this career, including when it appears
on another earned card. Select **Cards with favorite photos** in Collection
to revisit it. Pack labels distinguish a newly collected card, its newly
discovered photographs, and an extra copy. The album marks discoveries from
the last completed pack.

Packs contain five cards: Standard $100, Spotlight $200, Themed $200, Premium
$400 and Collector $600. Premium guarantees an Epic/Legendary when eligible;
Collector guarantees an unowned card while one remains. Impossible guarantees
are disabled. Earned vouchers open a Standard pack without spending cash.

Each Set marked ready in Media Library adds one evolution card to packs.
New evolutions take the highest After Hours rarity among their selected Main
photos. A selection composed entirely of Set-only photos enters as Rare.
Existing career rarities stay fixed.
Choose **Saves & catalog → Refresh catalog read-only** after preparing a Set.
The first pull reveals Form 1. Three-form cards unlock at mastery 0, 2 and 5.
Four-form cards unlock at 0, 1, 3 and 5. Equipped work earns XP and spending
an extra copy of that evolution card gives 30 XP. In **Collection → View**,
select any earned form to revisit its framed photo or open the original.
The album lists the cards collected in this career. An ordinary captain
or other eligible Main photo has its own ownership and mastery.

An acquired card keeps its original form order. New careers and cards that
have yet to drop use the latest ready order. Withdrawing a Set or removing
a chosen photo from the ready selection preserves the career record and
hides the withdrawn artwork on refresh. Set-only photos stay in their Set.

A Set can hold several **Duos**, each with its own front and back. Each
photo can belong to one Duo or Trio across the Library. Refresh the catalog to add the saved pairs to
the pack pool. The original Duo keeps its ownership, mastery and selected
side. Pull a Duo from a pack to reveal its front. Choose **Flip to back**
in the pack opening or your collection to see the second photo immediately.
Flipping also chooses the side displayed in the album and while equipped.
Both sides share one card, specialty, copy count and mastery. Each new pack
copy opens front-first. The Duo inherits its highest eligible Main photo's
After Hours rarity in that career. A pair of Set-only photos enters as Common.

A **Trio** is one Three-Card Monte collectible with three photos. Refresh
the catalog after saving a Trio in the Library. A pack pull opens on A♣.
Flip through 2♥, 3♠ and back to A♣ in the reveal or your collection.
All three photos are available as soon as you pull the card. Each uses its
own saved crop. The card keeps its name, number and Battles overall on each
face, and your career remembers the face you selected.

Ordinary slots choose a character uniformly, then weight their available
rarities 55/27/12/5/1. Missing tiers are removed and weights renormalized.
Spotlight/category and guarantee pools restrict eligibility first. Gallery
size alone does not dominate character odds. Multiple image cards of one
character share that character's energy and career.

The confidence-aware library ranking snapshot sets initial ordinary-card rarity. Unplaced
cards remain Common. Existing rarity and specialty are frozen as votes or
metadata change; newly eligible cards enter after refresh/restart. Main-library
images qualify for ordinary cards. Ready evolution Sets can also use selected
Set-only stills. Both pools exclude videos, review, purgatory and removal-flagged
media. Missing sources retain ownership and progress with an unavailable-art
message. Refresh never starts payroll or resets the business.

Cards use the existing production renderer, fonts, artwork and saved Fit/Fill
positioning. Approved artwork has a **7:10 outer frame and 3:4 photo aperture**;
it is preserved rather than stretched. Card and activity photos request
originals. Backend image routes enforce game ownership. The Media Library's
independent viewing and ownership rules remain separate.

## Video rewards, wardrobe and vouchers

Owning any collectible photo in the same Set unlocks that Set’s eligible
clips for the character. Every face of an owned Duo or Trio and each earned
Evolution form qualify. Open **Collection → Earned videos** to play a clip or choose it
from **Booking media** in the room. Playback uses the same fixed portrait frame.
For clips without a collectible Set match, open **Saves & catalog → Edit video
pairings**, choose a clip and a photo of the same character, then save. Pairings
are stored beside the local career files and apply to careers using that Library.
Once earned, a clip stays with that career through a Set move or pairing
change, including after export and restore. Playback requires an eligible
local clip for the same character. A fresh career earns clips from the
current Set and pairing. On upgrade, an existing career can recover matches
from its last saved Library snapshot and the current Library. An older JSON
export contains no historical video links.

Open Patricia’s **Wardrobe** from her room or her team card. All 19 outfits
show their names and goals while locked. Guaranteed career unlocks run from
level 20 through 56, every two levels. Five outfits have earlier routes using
a matching photo and career progress. The pastel floral bikini has front,
side and back artwork. Click her illustrated model to turn through its views.
Earned outfits stay in that career and can be switched for free.

Morning results list each pack voucher and its source. Use **Open pack shop**
to redeem one for five Standard cards. The shop and Night reports both retain
voucher history for the latest 40 nights.

Under **Saves & catalog**, import solo stage labels in **Stage labels**, and
event or group-stage variations in **Event and group wording**. The separate
offline writing handoff describes both formats.

## Saves, backups and recovery

Default new saves are in **`illustrated-game\game\data`**, with distinct hashed filenames
for demo and real libraries. `AFTER_HOURS_DATA` or `-Save` can override this.
Old `%LOCALAPPDATA%\NovelAIMediaGamePrototype` saves are not opened automatically.
QA files are isolated under ignored `game/test-data`. Back up the whole
`game/data` directory periodically.

Each action uses SQLite transactions, a request ID and a revision check.
Purchases, inventory and pending reveals commit together; reloading cannot
reroll a paid pack. Settlement applies once. Conflicting windows refresh
instead of charging twice. If another tab restores a different save, reload
older tabs before using them again.

**Saves & catalog → Start new career** begins again with two founders, $600
and night 1. Confirming backs up the current career, opens a separate save and
returns to founder selection. **Restore previous career** is available on that
screen. The **Previous career** backup also stays in Saves & catalog after
beginning the new club, alongside its twelve rotating backups.

**Saves & catalog** provides JSON export/import, an explicit backup button,
the twelve latest rotating backups and read-only catalog refresh. A latest
`.sqlite3.backup` is also maintained. **Restore creates a new sibling save**
and retains the previous file. An `.active.json` pointer selects that restored
file on the next launch. Keep the pointer and database together. Larger exports
download as compressed `.json.gz` files and can be restored directly. Restore
requires the same source identity and rebinds source paths to the selected
library. Imported paths are never served directly.

Schema-1 prototype saves migrate to schema 2 without discarding cards, money,
career progress or pending reveals. Opening an old SQLite save creates a
`.before-schema-2` snapshot; use a *copy* with `-Save` when migrating an existing
campaign. Prototype JSON exports can be restored in the UI. Unsupported
future or malformed saves are rejected. Full business history is exported;
reports show the latest 40 nights. Deposits and capital purchases are recorded
separately from nightly recurring profit.

## Verification — Windows, 9 November 2026

- Latest dropdown/event update: nine focused Python checks and four browser
  control cases passed. The in-app browser held the native speed menu open
  for over 17 seconds while the server clock advanced, then selected 8×.
  Full renderer, balance and release suites were not rerun for this update.
- Previous full run: 54 game rule, persistence, companion HTTP, restart and recovery checks;
  two JavaScript background-tab regression cases; 12 existing runtime card
  checks; 13 release-pipeline checks. Pipeline tests use temporary local
  repositories only. No release was published.
- Latest controls check: three restarts through the actual demo launcher in
  the in-app browser preserved running, manually paused and event-paused
  nights at 8×. Both choices stopped at their exact scheduled times and
  continued automatically after selection through settlement. The regular
  companion launcher also passed restart/reconnect against a synthetic
  library, with unchanged source hashes. `screenshots/speed-restart-demo.jpg`
  shows the controls using demo placeholders.
- Native production renderer: 364 renders covering 13 frames, seven ranks,
  transparency and bounds; saved Fit/Fill geometry checks pass.
- Actual library: four eligible characters and 270 cards, with galleries of
  2/19/33/216 images. All originals fully decoded. Before/after hashes of both
  metadata files and all eligible originals match.
- Actual Windows `.bat` launch and browser walkthrough: founders, timed choice,
  settlement, interrupted reveal/reload, equip, optional hire, expansion,
  retained plan, Studio projects, shared Club/Studio/Resort operation, checkout,
  mid-night restart, backup restore and relaunch into the restored file.
- Real cards loaded originals; an actual saved 1.07 zoom matched its source
  framing. Desktop and 390-pixel layouts, mobile voucher reveal, missing-source
  placeholders and optional catalog arrivals were checked in the Windows
  in-app browser. Missing/addition cases used disposable fixtures.
- Approved assets/modules: 143 source-manifest entries checked. 77 match exact
  bytes; 66 text files differ only by Windows checkout newlines. No approved
  artwork or renderer source was edited.

`full-balance-report.json` records **10,884 modeled nights**: six seeds across
four/five/twelve/twenty-character policies, continued-collecting policies and
the actual eligible catalog. The two-founder opening averages $94 net
(median $116), against a $100 Standard pack. All campaigns reached Resort.
Real-catalog collecting runs reached it on days 15–23, opened about 194 packs
over 120 nights and retained $645–$1,277. Buying packs competes with expansion;
players who stop spending can accumulate substantial cash. These are explicit
automated strategies, not guaranteed payouts or human playtesting.

`performance-report.json` records Windows server timings: about 242 ms for a
pack transaction with 50,000 catalog cards. A save with 10,001 owned cards and
20,001 history events restored in about 510 ms and reloaded in 171 ms with
ownership intact. These are server measurements, not browser frame rates.
Large metadata catalogs load in full; collection pages show 24 at a time.
Other operating systems and the installed production GUI were not visually
tested in that November 9 pass. See `PROGRESS.md` for the current Windows
walkthrough and video checks. Story generation, narrative relationships
and automatic clothing detection remain deferred.

## Developer commands

Run from `project` with a working Python 3.10+ executable:

```text
python -m unittest discover -s tests -p "test_game*.py"
python -m unittest discover -s tests -p "test_runtime_card*.py"
python -m unittest discover -s tests -p "test_release_pipeline.py"
node --check game/web/app.js
node --check game/web/management-ui.js
node --check game/web/renderer.js
node tests/test_game_browser_controls.cjs
python -m game.simulate_full --seeds 6 --nights 120
python -m game.benchmark
python -m game.server --open
```

On this host, use the Python path in ignored `game/local.json`. Set TEMP/TMP
to a writable test folder. Release fixtures need byte-stable Git checkouts
(`core.autocrlf=false` scoped to that test process). Optional
`game.verify_library` requires Pillow and accepts `--library`, `--output` and
`--compare`; keep its per-file hash reports private and untracked.

Source lives on local `game-complete-local-20261120`. The handoff bundle and plan remain
intact. Narrative state has a separate versioned namespace for a future
optional interface; no writing service or story upload is part of this build.
