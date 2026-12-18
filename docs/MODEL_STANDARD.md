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

## Common architecture completion matrix (owner directive 2026-12-17: "One ecosystem. Five engines. One standard.")

Shared components are built once and reused; only providers, features, distributions, sims, market definitions and settlement rules differ by sport. Status words: **built** (code + tests at the path), **partial** (exists, gaps named), **missing** (required, not found in the repo). "Verified" means a test in the full suite covers it on PR #780's head. Market-level coverage for each sport lives in `sportsedge/registry/market_registry.csv` (every family has a status; nothing disappears).

| shared component | path | NFL | CBB | CFB | MLB | PGA | gap |
|---|---|---|---|---|---|---|---|
| Canonical execution service (one `dispatch`, one receipt chain, audit anchor) | `sportsedge/runit/dispatch.py` | built | built | built | built | built | merge pending (#780) |
| One canonical engine per sport, no silent fallback | `CANONICAL_ENGINE` in `dispatch.py` | built | built | built | built | built | NFL bridge engine swap needs owner promotion |
| Screenshot intake (sha check, private store, hold until transcribed) | `_store_screenshot` in `dispatch.py` | built | built | built | built | built | transcription itself is per-sport |
| Board canonicalization (same lines give the same board sha) | `models/cbb/board_convert_cbb.py` via `inputs.board_lane` | missing | built | missing | missing | n/a | reuse for NFL/CFB once their board formats are pinned |
| Agent authentication and per-agent audit | `AUDIT_AGENTS`, `audit_registry` in `dispatch.py` | built | built | built | built | built | |
| Owner price scope (ML band, exclusions, max price) | `models/common/owner_price_scope.py` | built (experimental card) | built | partial | missing | n/a | MLB card rules before spring |
| Model/market registry | `sportsedge/registry/` | built | built | built | built | built | statuses dated Dec 13; refresh per release |
| Two-source grading guard | `models/common/second_source.py`, `sportsedge/runit/grade.py` | built | built | built | missing | n/a | MLB second source before spring |
| Settlement (win/loss/push, periods, player stats) | `sportsedge/grading/settlement.py` | built | built | built | partial | missing | PGA placement settlement |
| Alternate-line pricing (win/loss/push, monotonic, main-line consistency) | CFB draft PR (owner-approved Dec 17) | planned reuse | ladder in `cbb_pricing.py`; move to shared module | in progress | where applicable | n/a | one shared module, not per-sport copies |
| Challenger framework (prereg, design screen, forward window) | `models/common/research_guardrails.py`, `research/` | built | built | built | missing | missing | |
| Sentinel (live gate monitor) | not found | missing | missing | missing | missing | missing | required, not verified |
| Dashboard | `web/console/` (console only) | partial | partial | partial | partial | partial | no per-sport completion view |
| Independent audit replay (identical inputs give identical card across agents) | receipt `request_key` + `audit_registry` | partial | partial | partial | partial | partial | needs a two-agent replay test on pinned inputs |

## CBB implementation matrix (2026-12-17, PR #780 head)

| contract item | CBB status | evidence |
|---|---|---|
| Data provenance | built: converter v2.1.1 writes lane sha, board sha and a `.log.json`; a v2.1 board without its status column fails closed | `models/cbb/test_board_convert_cbb.py`, `test_cbb_converter_status.py` |
| Projections | built: CBBD season-adjusted off/def + pace (no shrinkage) | `cbbd_native_score_model.py`; shrinkage CBB-S1 is a draft prereg in #687, not committed |
| Full-game spread/total/ML pricing | built, PAPER | `cbb_run_it.py`; Dec 17 trace: 108/108 rows dispositioned |
| Team totals | built via ladder; edges inflated by mean-vs-line gaps | CAL-R1 and R1A stay challengers |
| 1H markets | shadow only (`cbb_c1h_shadow.py`); 1H team totals `NO_MODEL` | |
| Calibration challengers | CAL-R1 (K=0.5), R1A (SD 0.60) | `research/cbb_calibration/PREREG_CBB_CALIBRATION_REPAIR.md` |
| Owner rules | ML band -179..+199, Illinois exclusion, max +250, in code | `apply_owner_price_scope` |
| Grading/settlement | built, two sources (CBBD + ESPN) | `sportsedge/runit/test_grade_cbb.py`, `sportsedge/grading/` |
| Screenshot intake to card | holds until transcribed; canonical lane path built | `test_dispatch_cbb_board_lane.py` |
| Two-transcription agreement before pricing | built, opt-in (`inputs.board_lane_check`); mismatch holds `CBB_TRANSCRIPTIONS_DISAGREE` | `test_dispatch_cbb_board_lane.py` |
| Market coverage | 10 SUPPORTED, 18 RESEARCH_ONLY, 32 NO_MODEL, 10 NOT_CAPTURED, 6 PARLAY_ONLY | `market_registry.csv` |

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
