# SportsEdge model standard: NFL, CFB, CBB, MLB, PGA (owner's word, 2026-12-12). PAPER / 0u

The owner set the CBB process of 2026-12-12 as the standard for every sport. A sport meets it only when each item below is **in code or on file** and verified, not asserted.

## The standard
1. **Frozen card of record.** Picks come only from the frozen model and its frozen pricing config. Frozen files (`research/freezes/`) are never edited.
2. **Lines verified before they price.**
   - DK **main** lines are confirmed on each game's own event page; alternate rows are never read as mains.
   - Both sides are posted, the price is valid, and the no-vig sum is sane (quote sanity).
   - Each read is saved with its time and sha256.
   - The owner's DK screenshots are the standard for clearing a card. A play whose game has started comes off.
3. **Owner card rules in code, never applied by hand:** ML band/cap, team exclusions, alternate-line policy, lane caps (max 3 per game, one per cluster), blowout rule, and bias labels.
4. **Every change is a challenger:**
   1. a written test plan first;
   2. a **design screen on a full past season**, point-in-time, with fit/hold-out split and held-out error vs the frozen baseline;
   3. only survivors get a forward window;
   4. then a fixed window with preset reads vs frozen and vs DK no-vig, and harm stops;
   5. verdict: VALIDATED and promoted only with the owner's word, or KILLED and recorded.
   - Separate windows give separate verdicts; nothing is combined before each component has its own.
5. **Two independent sources for every grade.** A final is graded only when a second, independent source confirms it. Disagreements are held with a named reason. Failing closed means an outage halts grading; it never grades on one source.
6. **Evidence:** original bytes with a sha256 receipt. Anything carrying DK prices stays private or encrypted; public outputs show counts only.
7. **Same picks from every agent:** committed code at a named commit, run on hashed input files. Withheld games, with their reasons, are part of the card.
8. **Tests first; the full suite runs in CI** (`.github/workflows/full-suite.yml`).
9. **Forward-only signals are captured from day one** (e.g. DK splits), because uncaptured days can never be recovered.
10. **Every market family ends with a verdict or a visible `NO_DATA` / `NO_PRICE` / `NO_MODEL`.** Nothing disappears silently.

## Where each sport stands (checked against the repo, 2026-12-12)

| item | CBB | CFB | NFL | MLB | PGA |
|---|---|---|---|---|---|
| 1 frozen card | yes | yes (`sportsedge_cfb_model.py`) | yes (v5 + r5 lane) | frozen model; off-season | `tournament_sim.py` frozen; **NO_DATA** (DataGolf is paid) |
| 2 quote sanity | yes | yes (#692) | pair checks (#692) | not built | n/a |
| 2 event-page verification | manual rule (Dec 12) | manual rule | manual rule | n/a | n/a |
| 3 card rules in code | yes | yes | r5 guard | not built | n/a |
| 4 design-screened challengers | R1a, CAL-R1 live; travel/scheme killed | #431 prereg | N2-NGS, Exp1 workload, Lane A frozen in `research/nfl_challengers/` (#692); P2S-1 two-sided prop anchor: test plan only (`research/nfl_props_two_sided/TEST_PLAN.md`), prop grader `NO_GRADER`; N3 and D1 code **not found anywhere**; workload validation uses closing spread (not point-in-time clean) | none | none |
| 5 two-source grading | **yes** (CBBD + ESPN, #692) | **yes** (CFBD + ESPN, #692; bowls now gradeable) | **yes** (ESPN + nflverse `games.csv`, #692; the CLI exits 2 without nflverse) | not built | n/a |
| 9 splits capture | yes (on main merge) | yes | yes | add in season | n/a |

## Rulings (2026-12-12, by the agent the owner delegated decisions to)
- **CBB card of record from 2026-12-13: the repo engine** (`models/cbb/cbb_run_it.py`, CBBD ratings). The workspace Torvik lane engine (HCA 2.0819) is a **logged challenger only**, committed frozen in `research/cbb_lane_engine/` (10 files byte-for-byte; 27 DK-priced files, including the final card-of-record reprice code, pinned by hash only and kept in the private bundle). Its scripts do not run from the checkout (workspace paths, private inputs), so its outputs are frozen by hash, not re-verified by a re-run. It never makes a card pick. PR-CAL-1 continues on the lane stream.
- **NFL experimental card (owner: "CBB is the standard", 2026-12-12):** `runit_nfl.py` now also writes `experimental_card.json`, labelled `EXPERIMENTAL_CBB_PARITY_UNVALIDATED`. It uses the CBB blend weight 0.25 (itself EXPERIMENTAL in `cbb_pricing.py`), the shared owner price scope (`models/common/owner_price_scope.py`) and the CBB lane caps (3 per game, one per side cluster). The validated card stays at weight 0.0, the choice PR #601 made on the 2021–25 holdout, where the R2 model did not beat the closing line. Every experimental play is graded forward; it is promoted only by a standard item 4 verdict.
- **NFL props:** two-sided no-vig anchor goes to a forward measurement window (P2S-1), frozen runner unchanged.
- CBB team totals: full-game `TT_HOME`/`TT_AWAY` rows are priced by the runner's ladder path when the board file carries them with verified over/under order, DK event ID and tip time; 1H team totals have no pricing path (`NO_MODEL`).

## Order of work
1. ~~CFB two-source grading~~ done (#692), along with the bowl season-type fix.
2. ~~NFL two-source grading (ESPN + nflverse)~~ done (#692). Checked on MIN at NE, Dec 10 (ESPN 401873109): both show 10–9.
3. ~~Bring the NFL workspace challengers into the repo, frozen~~ done (#692) from Rocky's bundle; N3/D1 code still missing; cross-check pullers in `research/crosscheck/` (Hasla H1 start condition met).
4. MLB quote sanity, card rules and grading before spring.
5. PGA stays `NO_DATA` until a free strokes-gained source exists.
