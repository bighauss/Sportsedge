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

Counts: 6 new defects (3 fixed in 2 draft PRs, 3 report-only), 1 duplicate already covered by #633.
