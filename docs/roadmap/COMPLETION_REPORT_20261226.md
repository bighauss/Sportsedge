# Completion report, 2026-12-26 (integration lane; PAPER / 0u, local only)

- **Branch:** `local/integration-final-20261226`. It is built on `local/integ-all-20261226` (`c2330eee`), which is main `4145643c` plus #834, #835, #836, #831, #832, #833, #837 and #838, WL1, and the five-sport inventory.
- **Nothing was pushed.** No PR or issue was opened, merged, closed or commented on, and no workflow was triggered.
- **No spending, billing, plan, spending-limit or repository-settings change** was made by this lane. GitHub was only read, through REST `gh api` and `git fetch`.
- **Frozen v5 is unchanged:** `research/r5/nfl/sportsedge_v5.py` and `engine/sportsedge_v5.py` both have sha256 `72ccaad75b066315f31137f40556321b7057a28119760a6a0b1c2e28da78e02f`, checked after every suite run.
- **No model weight change.** The NFL card weight is still 0 and the experimental weight 0.25, unchanged through Week 18. CBB and CFB card weights are still 0. No historical bets, boards, predictions, grades or results were edited.
- **Data calls:** none to CFBD or CBBD and no paid call. The pinned research data was already on disk.

This report states verdicts only from result files in the tree. Engineering tests passing is **not** validation.

## 0. Independent build to reconcile
A separate non-repo agent built a local tree with head `cba6dfc` on main `4145643`. It contains #834, #835, #836, #831, #838, #824, #837, #826, #832, #833 and the half-bounds/QB-share repair, and it ran only the suites it touched (179/56/75 tests).
- It is not on this machine; its bundle is on the owner's private Drive and was not fetched.
- This branch should be a superset of it: the same PRs, plus tonight's local branches, plus the further mergeable PRs below, with **full** suites.
- Reconcile by diffing the two trees before any push.

## 1. PR and branch dispositions
### Merged into this branch, one at a time (merge commit → source head)
| Source | Head | Merge commit | Narrow tests at merge |
|---|---|---|---|
| local/repair-half-qb-verify-20261226 | 8f725695 | fc7e277b | 331 passed for the six branches together |
| local/nfl-props-wl2-20261226 | 03bf35bd | ae6cedd6 | ″ |
| local/nfl-pbp-features-20261226 | 7c849466 | f328e727 | ″ |
| local/cbb-e1-drift-20261226 | d77b463f | fc01e85a | ″ |
| local/cfb-bowl-forward-20261226 | 19b6685d | 633c2c8d | ″ |
| local/college-recal-20261226 | 3f00a9bf | 3244ad83 | ″ |
| #824 CFB strict week/injury guards | 16fcdf49 | e2bb026b | 740 passed for #824, #826 and #822 together (models/cfb, the MLB guard, sportsedge/odds) |
| #826 MLB odds-guard wrapper (not wired into the frozen model) | 1a05b375 | 5c579113 | ″ |
| #822 Gate A post-start publication | 998e6990 | f124d0be | ″ |
| #830 slow-track prereg designs (docs) | 8e9327ac | c2761655 | docs |
| #789 shared resource inventory (docs) | 4691d21d | 1448df3a | docs |
| #669 CBB TT Over forward prereg (docs) | df99c20d | f91d70f0 | docs |
| #735 PGA ID map (offline, over captured rows; no ESPN pull) | c8848a04 | 3e7f9e3d | 9 passed |
| #787 CBB private-capture season parse | e57bcee8 | b1efe2a3 | 12 passed |
| #785 governance sentinel (tool only; no workflow) | fc8c503b | 76381dff | 40 passed |
| #783 Control Center command catalog | 91f2ef86 | 671b5e4e | 4 passed |
| #782 read-only console status page | 86abed04 | 1b1a05fc | 3 passed (Python; Node checks not run) |
| #781 #773 synthetic U1-TD parity evidence | a3b54e53 | 1918ab7d | 5 passed |
| #768 CBB CP1 private sidecar | 54f53277 | f27e930c | 1 passed |
| #765 CBB Torvik/Hasla peer card | 6cf8fc65 | 770e0f6d | 6 passed |
| origin/claude/gracious-dirac-5rd52u (57 commits) | 7e449a2f | 39602747 | models nfl/cbb/common/cfb: 1290 passed after commit |

**gracious-dirac conflicts, resolved minimally:**
- `models/cbb/cbb_run_it.py`: kept main's `capture_chunked`, which main had already merged for the same CBBD 3000-row-cap defect. The branch's parallel `capture_windowed` was not adopted, so its test, `models/cbb/test_cbb_windowed_capture.py`, was dropped.
- `models/nfl/test_runit_ledger.py`: both sides kept.

**gracious-dirac changes to the official NFL runner:** it adds team totals and alt lines through `extra_markets.py`, two-sided no-vig prop probability (D6), re-dedupe after holds (D15), and a market-scaled prop label. The code cites "owner go Dec 19". No weight constants changed. Reviewers should confirm the owner go before pushing.

### Not merged
| PR | Head | Class | Reason |
|---|---|---|---|
| #818 | b4db986d | UNSAFE (workflow) | Changes 6 `.github/workflows/*` files only (adds `contents: read`). Workflow changes are not merged here; noted for the owner. |
| #792 | 54c86d64 | UNSAFE (workflow) | Edits `.github/workflows/cbb-run-it.yml` alongside its tool. |
| #788 | 4b791116 | UNSAFE (workflow + credentialed calls) | Adds `.github/workflows/college-data-health.yml` and a CBBD/CFBD credential health probe. That conflicts with zero CFBD/CBBD calls. |
| #640 | b99e2397 | UNSAFE (workflow) + STALE | Edits `settlement-core.yml` and is 546 commits behind main. It also adds `--prediction-log` to the official CBB runner. |
| #617 | 9ab64cae | STALE | 587 commits behind main. Changes the official CBB pricer and card render (adds a market-blind diagnostic). Needs a rebase and owner review; not a weight change. |
| #786 | 6a350d4f | STALE | Its own test pins the hash of `models/nfl/runit_ledger.py`, and that pin **already fails on main `4145643c`** (1 failed / 8 passed). |
| #779 | 2c966d88 | CONFLICTS (semantic) | Passes on main (4 passed) but fails in this tree (3 failed). Bisected: the pinned CBB receipt/card hash is invalidated by #831 (`15a2e946`). Re-baselining the pin would rewrite the PR's evidence, so it was not done. |
| #780 | 6808e389 | CONFLICTS | 79 commits and 7.5k lines (new `sportsedge/runit` dispatcher). Text conflicts in `models/cbb/cbb_run_it.py` and `models/cfb/cfb_run_it_grade.py`; 136 commits behind main. It also changes shared settlement (tie finals). |
| #784 | 715203ac | CONFLICTS + duplicate | A divergent sibling of #780: the same `sportsedge/runit/dispatch.py` lineage plus a replay test. Conflicts in `cfb_run_it_grade.py`. Only one of #780 or #784 can land. |
| #831–#838 | — | already in base | Merged in `local/integ-all-20261226` (see `FIVE_SPORT_INVENTORY_20261226.md`). |

**Workflow changes already in the base:** the only workflow diff against origin/main is `.github/workflows/agent-high-risk-governance.yml`, from #833 (`28edb900`, `39a93124`). It adds no `schedule` or `cron`, and the `runs-on` lines are unchanged.

## 2. Defects found and fixed in the hostile pass
Each defect was reproduced by a failing test first, then repaired.

| Commit | Runner | Defect | Fix |
|---|---|---|---|
| 7fdb162f | CBB `models/cbb/cbb_run_it.py::capture_chunked` | (a) A differing repeat of the same `(gameId\|id, teamId)` across windows kept the first copy silently. (b) Rows without `gameId`/`id` collapsed onto key `(None, None)`, dropping all but the first. (c) A non-object row crashed with `AttributeError`. (d) `start >= end` crashed with `IndexError`. | Named Holds: `_CONFLICTING_DUPLICATE`, `_ROW_WITHOUT_IDENTITY`, `_ROW_NOT_AN_OBJECT`, `_EMPTY_OR_REVERSED_RANGE`. Identical window-edge repeats are still kept once. 4 new tests. |
| aecc9b91 | NFL `models/nfl/runit_ledger.py` (official `runit_nfl.py`) | When a board had the same AWAY@HOME twice with different lines (stale and fresh), the **first** copy was priced and the second dropped as `duplicate_offer`. | Every copy of a conflicting duplicate is now `rejected_input / conflicting_duplicate_offer`, with 12 offer rows per original kept in the denominator. Exact duplicates behave as before. 3 new tests (exact duplicate, conflicting duplicate, malformed prices: string, NaN, inf, bool, \|odds\|<100, None). |

Hostile coverage that already existed and passed:
- `tools/run_it_bridge.py`: future capture, stale capture, row captured after start, duplicate rows.
- CFB runner: audit, parity, evidence and p0 tests, plus #837 weather/settlement hostile tests and #824 week/injury tests.
- Shared settlement: adversarial and consolidation tests.

## 3. Test runs (Python 3.13, per directory, `--continue-on-collection-errors`)
| Suite | Base `c2330eee` | After PR merges `770e0f6d` | **Final head (see §9)** |
|---|---|---|---|
| models | 1643 passed, 1 skipped | 1653 passed, 1 skipped | **1702 passed, 1 skipped**, 618 subtests |
| sportsedge | 1330 passed, 2 skipped | 1338 passed, 2 skipped | **1338 passed, 2 skipped**, 382 subtests |
| research | 1441 passed, 12 skipped | 1544 passed, 12 skipped | **1569 passed, 12 skipped**, 172 subtests |
| tools | 322 passed | 365 passed | **365 passed**, 125 subtests |
| tests | 54 passed | 62 passed | **62 passed**, 8 subtests |
| ledger | 120 passed, 1 error | 120 passed, 1 error | **120 passed, 1 error** |
| integrations | — | — | **74 passed**, 23 subtests |

- The `ledger` error is `ledger/nfl/integration/test_cross_pr_acceptance.py` (`No module named 'run_nfl'`). It is **pre-existing**: main `4145643c` alone gives the same 120 passed / 1 error.
- **Not run:** the Node.js console checks (#782's JS contract); GitHub Actions CI on any head.

## 4. Pipeline status by sport
Labels: **CV** = COMPLETE — VERIFIED; **IAV** = IMPLEMENTED — AWAITING VALIDATION; **BMD** = BLOCKED — MISSING DATA; **FRR** = FAILED — REQUIRES REPAIR; **HNA** = HOLD — NOT APPROVED.

No stage is CV. No head has run CI, and no gate A–E has authentic, independently reviewable evidence (RISK_POLICY / #10).

| Stage | NFL | CBB | CFB | MLB | PGA |
|---|---|---|---|---|---|
| SOURCE | IAV: nflverse schedules/pbp; owner DK screenshots | IAV: CBBD ratings/games (no calls tonight); DK screenshots | IAV: CFBD; Open-Meteo weather; DK screenshots | IAV: Retrosheet, Chadwick, Savant samples | BMD: no permitted free strokes-gained history (Data Golf is paid) |
| WAREHOUSE | IAV: `research/nfl_warehouse` (#836) | IAV: private capture store and replay (#831) | IAV: `cfb_capture_store` | IAV: sample builder | BMD |
| FEATURES | IAV: see §5 | IAV | IAV | IAV | BMD |
| RATINGS | IAV: R2 weighted-ridge offense/defense | FRR: model error exceeds DK's (college recal) | FRR: model error exceeds DK's (C431-A) | IAV | BMD |
| PROJECTIONS | Game: IAV (CAL-1 49.1% ATS / 48.4% O/U vs close; one private slate only). Props: FRR (WL1 FAIL) | FRR: LIN FAIL; MKT PASS is repair only (≈ DK, no edge) | BMD: CFB recal hold-out NO_DATA | HNA: K1 not adopted; offseason | BMD |
| MONTE CARLO | IAV: #835 unified sim plus Dec 25 repairs; research only, not wired to the card | IAV: `cbb_shared_possessions.py` (research) | IAV: assembler only (thin) | IAV: shared inning sim | HNA: `tournament_sim` with dead-heat logic |
| PRICING | HNA: card weight 0 | HNA: weight 0 | HNA: weight 0 | HNA | HNA |
| CARD | HNA: PAPER/0u | HNA: PAPER/0u | HNA: PAPER/0u | HNA: maintenance only | HNA: HOLD |
| SETTLEMENT | IAV: `sportsedge/grading/settlement.py`, `runit_grade.py`, `grade_runit.py` | IAV: ESPN CBB box plus CBBD two-source | IAV: `cfb_run_it_grade.py`, bowl settlement matrix | HNA: shared settlement has no MLB periods | HNA: no settlement path |
| GRADING | IAV: `runit_prop_grade.py` (two-source agreement) | IAV: `cbbd_paper_ledger` | BMD: bowl forward logger is NOT READY for 2026-27 (READINESS_20261226.md) | HNA | HNA |

**Validation verdicts, from result files only:**
| Test | Verdict | Source |
|---|---|---|
| WL1 props | FAIL | `research/nfl_props_wl1/RESULT.md` |
| WL2 props | Forward test pending, frozen at `a94e01d0` | `research/nfl_props_wl2/PREREG_WL2.md`, `FREEZE_WL2.md`; `DIAGNOSTIC.md` covers burned rows and is not evidence |
| PBP v1 | Not adopted | `research/nfl_pbp_features/RESULT.md` |
| PBP v2 | FAIL, not adopted | `research/nfl_pbp_features/RESULT_V2.md` |
| College recal, LIN | FAIL | `research/college_recal/RESULTS.md` |
| College recal, MKT | PASS, repair only, does not beat DK | `research/college_recal/RESULTS.md` |
| CFB recal | NO_DATA | `research/college_recal/RESULTS.md` |
| CBB E1 | NO_DATA | `research/cbb_e1_drift/GAPS_AND_STATUS_20261226.md` |
| Recency-2 | FAIL as reported by the coordinator | **No result file for it was found in this tree**, so it is not independently confirmed here |

## 5. Advanced features: collected vs consumed by the official model
"Consumed" means the feature is read in the official runner's code path:
- NFL: `models/nfl/runit_nfl.py` → `game_model_r2/nfl_game_model.py`, `runit_ledger.py`, `extra_markets.py`
- CBB: `models/cbb/cbb_run_it.py` → `cbbd_paper_card.py`, `cbbd_native_score_model.py`, `cbb_pricing.py`, `cbb_c1h_shadow.py`
- CFB: `models/cfb/cfb_run_it.py` → `sportsedge_cfb_model.py`, `cfb_injury_intake.py`, `cfb_alt_lines.py`
- MLB: `models/mlb/sportsedge_mlb_model.py`
- PGA: `models/pga/tournament_sim.py`

The evidence is a grep of those files.

| Sport | CONSUMED by the official path | COLLECTED or research only (not consumed) |
|---|---|---|
| NFL | Team score ridge (half-life 120 d, ridge 8); `use_rest` (home_rest, away_rest); `use_weather` (roof, temp, wind); `use_qb` (`qb_change_flags`); neutral site; optional `--adjustments` (QB/injury feed output, validated, ±21 cap). Props: DK-implied mean × game-total ratio (MARKET_SCALED). | EPA (`epa_ridge_pit.py`, `epa_shadow.py`); PBP success rate, explosives, red zone, PROE-style (`research/nfl_pbp_features`, not adopted); usage/workload (WL1 FAIL, WL2 pending); injury snapshot (capture only); drive sim D2/EOH; CPOE and air yards (source data only). |
| CBB | CBBD adjusted ORtg/DRtg; pace (possessions from prior games); HCA as the empirical residual of prior non-neutral finals; neutral flag; C1H first-half model. | Torvik/Hasla peer card (#765); E1 drift (NO_DATA); four factors (thin); player minutes/CP1 sidecar (#768); travel, blowout, HCA-J research. |
| CFB | PPA, havoc, explosiveness, success rate, talent, returning production, weather (wind, temp), injuries (intake file), altitude, travel/timezone penalty, rest, HFA, neutral site. | QB news, opponent adjustment and bias research; bowl opt-outs through the logger only. |
| MLB | Park factors (`parks.csv`: pf_runs by hand, pf_hr), roof, wind, temperature, altitude, bullpen fatigue/xFIP, rest/travel, lineups by slot. *(Correction to the inventory §3, which listed park factors as absent; that was a keyword miss.)* | Statcast beyond samples. |
| PGA | sg_ott, sg_app, sg_arg, sg_putt, behind the Data Golf receipt gate. | — (no permitted data) |

## 6. Duplicate code paths (documented only, nothing deleted)
| Sport | Official per repo docs | Duplicates and challengers |
|---|---|---|
| NFL game | `models/nfl/runit_nfl.py` + `game_model_r2/nfl_game_model.py` (docs/RUN_IT_AGENT.md §2) | `bridge_engine.py`, `discrete_score_pit.py`, `epa_ridge_pit.py`, `epa_shadow.py`, `key_number_margin.py`, `neutral_venue_challenger.py`, `score_walkforward_pit.py`, `research/nfl_drive_sim` (D2/EOH), #835 unified sim, frozen `engine/sportsedge_v5.py` = `research/r5/nfl/sportsedge_v5.py` (identical sha), `engine/sportsedge_v2.py`. Not merged: the `sportsedge/runit/dispatch.py` dispatcher, which exists twice, in #780 and #784. |
| NFL props | `runit_ledger.py` v3 market-scaled rows on the card | `props_p1/props_model.py`, `research/nfl_usage_props` (U1), `research/nfl_props_wl1`, `research/nfl_props_wl2`, `engine/sportsedge_props_v0_2.py` |
| CBB pricing | `cbb_run_it.py` → `cbbd_paper_card.py` / `cbbd_native_score_model.py` / `cbb_pricing.py` (docs/RUN_IT_AGENT.md §1, "card of record") | Frozen `sportsedge_cbb_model.py`; `sportsedge_cbb_quote_challenger.py`; `cbb_r1_challenger.py`; `torvik_point_in_time_baseline.py`; `point_in_time_score_walkforward.py`; five one-off pricers under `research/cbb_lane_engine/runit_cbb_20261212*`; `research/college_recal/cbb_recal.py` |
| CBB capture | `capture_chunked` (main) | `capture_windowed` (gracious-dirac; not adopted, see §1) |
| CFB | `models/cfb/cfb_run_it.py` + `sportsedge_cfb_model.py` (docs/RUN_IT_BRIDGE.md) | `cfb_neutral_strict.py` (strict wrapper), `cfb_paper_card.py`, `cfb_push_challenger.py`; `cfb_grading.py` and `cfb_run_it_grade.py` are two grading paths |
| MLB | `sportsedge_mlb_model.py` | `shared_inning_sim.py` / `shared_inning_run.py`; `mlb_odds_guard.py` (#826 wrapper) |
| PGA | `tournament_sim.py` + `tournament_sim_wrapper.py` + `snapshot_gate.py` | `forward_eval.py` |
| Bridge | `tools/run_it_bridge.py` | `tools/cbb_private_source_run.py` (private CBB source path) |

## 7. Market coverage
From `sportsedge/registry/market_registry.csv`: 425 families (NFL 118, MLB 92, CBB 76, CFB 71, PGA 68).

| Status | Families |
|---|---|
| NO_MODEL | 228 |
| RESEARCH_ONLY | 86 |
| NOT_CAPTURED | 66 |
| PARLAY_ONLY | 22 |
| SUPPORTED | 15 |
| OWNER_EXCLUDED | 7 |
| NOT_OFFERED | 1 |

- **Validated families: 0.**
- New on the NFL runner (gracious-dirac): Team Total, 1H Team Total, Alt Spread, 1H Alt Spread, Alt Total and 1H Alt Total. All are EXPERIMENTAL. The FG team total failed the TT-K test; the 1H team total passed narrowly (`research/nfl_team_totals/RESULT_ttk.md`).
- Owner exclusion change from gracious-dirac: Tennessee was removed from the do-not-price list (code cites the Dec 19 owner ruling). Illinois teams remain excluded.

## 8. External data dependencies
| Source | Sports | Notes |
|---|---|---|
| nflverse | NFL | Schedules, pbp, weekly stats. Public. |
| ESPN | NFL, CBB, CFB, PGA | Grading, depth-chart QB check, PGA scoreboard. No automated ESPN pulls by agents (owner ruling). |
| CBBD / CFBD | CBB / CFB | Keyed API. Zero calls tonight. |
| Open-Meteo | CFB, NFL weather | Shared egress quota exhausted 2026-12-12. |
| Retrosheet / Chadwick / Savant | MLB | |
| Data Golf | PGA | Paid. Blocked. |
| DraftKings | All | Prices come only from owner-captured screenshots and renders. No automated capture. |

## 9. Merge eligibility and push readiness
- **Head SHA:** the final commit, which is the one adding this file; see `git log -1`. The code under test is `aecc9b91`, and the suites in §3 ran on it.
- **Status:** eligible pending CI on the exact head. No CI has run on this head. The main session has lifted the hold and will push; this lane did not.

**Secret and private-data scan** of `git diff origin/main..HEAD` (318 files):
- No `LOCAL_*` file, `.csv`, `.xlsx`, `.env` or credential file is committed.
- No match for the personal wager sheet id.
- No match for API-key or token patterns (AKIA, ghp_, github_pat_, sk-, AIza, xox*, or key/token/secret/password assignments).
- The only price-looking rows outside test fixtures are four illustrative `extra` board-schema lines in `models/nfl/RUNIT_LEDGER_README.md` (SEA@PHI, from gracious-dirac `9b4b96f7`). **Confirm they are not a real capture before pushing.**
- WL1 and WL2 private per-row outputs are referenced by hash only.

**Governance gate** (`tools/agent_change_governance.py::is_protected`): 52 of the changed paths are protected and require `docs/governance/changes/pr-N.json` with an exact `protected_paths` census. The list is in the lane log `protected_paths.txt`. The groups are:
- `.github/workflows/agent-high-risk-governance.yml`
- `models/cbb/*` (13 files)
- `models/cfb/*` (10)
- `models/common/owner_price_scope.py` and its test
- `models/mlb/mlb_odds_guard.py` and its test
- `models/nfl/*` (17, including `runit_nfl.py`, `runit_ledger.py`, `extra_markets.py`, `team_totals/ttk_1h_weights.json`)
- `models/pga/*` (4)
- `sportsedge/odds/completeness_gate.py` and its test
- `tools/agent_change_governance.py` and its test
