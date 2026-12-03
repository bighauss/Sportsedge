# Break-and-fix defect register (Grok projections lane), Dec 3 2026 CT

PAPER / 0u / NON_COUNTED. Probed on origin/main 145a0487. Every fixed defect has a failing-first regression test.
Not duplicated: #645/#648 price/duplicate-slot fixes, #649, SGE-1's loose-digit sites
(cbbd_paper_card.py:331, cbbd_paper_ledger.py:275, event_discovery.py:123).

| ID | Severity | Where | Repro | Status |
|---|---|---|---|---|
| GROK-PROJ-D1 | low (test harness) | models/cbb/test_cbb.py:8 | `pytest models/cbb` -> collection error `TypeError: NoneType takes no arguments` (socket.socket=None at import breaks ssl) | FIXED draft #650 (ef206a6 + manifest 7eacd47); test `models/cbb/test_cbb_import_side_effects.py` 3 fail->pass; folder 387 pass |
| GROK-PROJ-D2 | medium | ledger/prediction_log.py novig_two_way/_profit | `novig_two_way(0,-110)` -> -0.0; `(50,-110)` -> 0.56; `(True,-110)` -> 0.654; NaN passes; `'+-150'` accepted | FIXED draft #651 (46c7161); `ledger/test_prediction_log.py` |
| GROK-PROJ-D3 | medium (timezone / leakage) | ledger/prediction_log.py audit() | pregame filter compared ISO strings: start `2026-12-02T22:00:00-06:00` drops a pregame row; ts `...04:00:00+00:00` vs start `...04:00:00Z` counted pregame ('+' < 'Z') | FIXED draft #651; same test file (6 of 7 failed before) |
| GROK-PROJ-D4 | medium, REPORT ONLY (frozen code) | models/cfb/sportsedge_cfb_model.py dec/novig, models/mlb/sportsedge_mlb_model.py american_to_decimal/no_vig, models/cbb/sportsedge_cbb_model.py novig | `dec(0)` ZeroDivisionError; `dec(50)`=1.5, `dec(-50)`=3.0, `dec(True)`=1.01, NaN/inf pass through; `no_vig(0,0)` ZeroDivisionError | NOT PATCHED: code-pinned in research/freezes. Callers must validate prices before these functions (cfb_paper_card/cbbd_native_score_model already do). Needs owner decision for a versioned transition |
| GROK-PROJ-D5 | medium, REPORT ONLY (NFL audit) | ledger/prop_boxscore_regrade.py settle_value/grade | stat cell `"nan"` parses to NaN and grades **LOSS** (`settle_value(nan,'over',10)` -> 'LOSS'); NaN line also -> LOSS; `None` raises TypeError not RegradeError | NOT PATCHED (NFL props, audit-only). Suggested fix: refuse non-finite value/line as `RegradeError('NON_FINITE')` and grade UNGRADED |
| GROK-PROJ-D6 | low, REPORT ONLY | models/cfb/cfb_run_it_grade.py:22 `dec` | `dec(0)` ZeroDivisionError, `dec(True)`=1.01, `dec('nan')`=nan in paper-units | NOT PATCHED to avoid colliding with open #633 (same file); suggest folding a strict price check into #633 |
| (dup) | medium | models/cfb/cfb_run_it_grade.py ML | unmatched ML pick name graded as the away side | already fixed in open #633 (`PICK_TEAM_UNMATCHED`) -> not counted |

Counts (slice 1): 6 new defects (3 fixed in 2 draft PRs, 3 report-only), 1 duplicate already covered by #633.

## Slice 2 (Dec 2 2026 CT)
| ID | Severity | Where | Repro | Status |
|---|---|---|---|---|
| GROK-PROJ-D7 | high (data labelling) | research/odds_sources/adapters/propline_props.py (PR #647 branch) | sport label came from the first file read, so every MLB row in `mlb_graded_props_14d_part*.csv` was labelled `NFL` (277,680 rows in the normalized parquet) | FIXED on #647 (2f7476c): sport taken from each file's basename; `test_propline_sport_label.py` 2 fail -> pass. Normalized parquets built before 2f7476c must be rebuilt; slice-2 runners filter on `source_file`, so results here are unaffected |
| GROK-PROJ-D8 | medium (timezone / leakage) | same adapter, pregame check | pregame decided by comparing ISO strings (`+00:00` vs `Z`, microseconds) | FIXED on #647 (2f7476c): `_before()` compares parsed aware datetimes; 21 adapter tests pass |
| P1-A1..A5 | REPORT ONLY (locked NFL model) | models/nfl/props_p1/props_model.py | untuned module defaults; QB min_pct not applied; backtest population not reproducible; "no prop lines" note stale; distribution layer miscalibrated at DK lines (mean P(over) 0.12-0.20 vs 0.44-0.48 actual) | see research/proj_challengers/nfl_props/NFL_LOCKED_P1_AUDIT.md |
| D4/D5/D6 follow-up | - | - | re-checked Dec 2: D4 still frozen-pinned; D5 is NFL (report-only by owner); D6 file still under open #633 | unchanged, report-only |

Checked, no defect: CBB `cbbd_paper_ledger.grade_market` moneyline treats a tied final as "away", but ties are refused
upstream by `_parse_final` (`FULL_GAME_FINAL_TIE_OR_NON_FINAL`). CFB `cfb_grading.grade` refuses non-int/negative
scores, swapped team ids, finals captured before kickoff, and conflicting regrades.

Own-code bugs found and fixed inside slice-2 runners (not repo defects; disclosed in each RESULTS.md): NP1 opp-factor
floor, over/under pairing on `event:outcome` ids (NP1 and MK1), NP1 abbreviated-name join, MK1 date join (post-result,
both versions reported).

## Slice 3 (Dec 3 2026 CT)
| ID | Severity | Where | Repro | Status |
|---|---|---|---|---|
| GROK-PROJ-D9 | medium (statistics) | research/proj_challengers/common/evalkit.py `day_block_bootstrap` | 2 blocks (the 2 NFL weeks in the PropLine window) give a degenerate CI: NP1 - DK came out [+0.217, +0.242]; pair-level gives [+0.174, +0.284] | FIXED draft #654 (05b53dd test, 2a214bb fix): refuses < 5 blocks; NP1/NP2 runners fall back to labelled pair-level blocks |
| GROK-PROJ-D10 | low | evalkit `profit` | `profit(None,-110)` / `'VOID'` / `'w'` -> 0.0 (silent push) | FIXED draft #654: only W/L/P accepted |
| GROK-PROJ-D11 | medium (timezone / leakage) | research/odds_sources/adapters/theoddsgap_sample.py | pregame by ISO string compare: snapshot 0.5 s after commence marked `snapshot_pre_commence` | FIXED draft #655 (bf9201b test, 7381155 fix) |
| GROK-PROJ-D12 | high (spent-holdout leak) | odds_sources adapters espn_core, theoddsgap, propline, oddsapiio, sbr_beckettrj | `game_date` = UTC date; espn_core holdout exclusion uses it, so Dec 1 evening CBB games pass. On disk: `espn_core_odds_cbb.parquet` holds 47 events / 540 rows dated 2026-12-01 ET | FIXED draft #655 (`_base.et_date`). Parquets NOT rebuilt (rebuild after #647 lands); until then filter on the ET date |
| GROK-PROJ-D13 | low, REPORT ONLY | proj_challengers runners (run_tt1, run_xb1) | `guard_spent` is fed UTC dates (`commence[:10]`), the same class as D12 | No exposure: their data ends Jan 2026. Feed ET dates before any 2026-27 CBB data is used |

D4/D5/D6 re-checked: unchanged, report-only (D4 frozen-pinned; D5 NFL report-only; D6 still under open #633).

## Slice 4 (2026-12-03)
- **D14**: Risk Lock's `pull_request.paths` left out the frozen model files, so #630 changed the frozen CBB model without the pin check running on its PR. Failing test `1f04789`, fix `4d600e4`, draft **#659** (with an owner proposal for the freeze identity itself).
- **D15**: CBB v2.2 `prospective.grade()` looked up finals on the UTC date, but ESPN boards are keyed by Eastern date. Confirmed live: the Dec 2 capture graded 0 of 1. Failing test `92e2d79`, fix `6156f6d`, draft **#660**, stacked on #644. This is the same root cause as the grok-cbb lane's D17, which is already fixed in v2.3.
- **Rebuild audit** (#655 branch, `f656afc`): before the D7/D8/D11/D12 fixes, the normalized files had 277,680 mislabelled PropLine rows, 540 ESPN CBB rows (47 events) inside the spent holdout by ET date, and game_date ≠ ET date on 89,544 (PropLine), 179,172 (theoddsgap), 64,158 (oddsapiio), 3,976 (beckettrj) and 77,082 (ESPN CBB) rows. All are 0 after the rebuild. See `research/odds_sources/REBUILD_20261203.md`.
