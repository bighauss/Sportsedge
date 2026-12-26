# NFL / CBB / CFB completion matrix (2026-12-26, main 465dfa80, PAPER / 0u)

**Rule:** a cell is **GREEN only with independently reviewable evidence** that the stage works on real data, cited below. Passing unit tests make a cell at most YELLOW. Missing data stays **RED / BLOCKED** and says why. A failed challenger stays research-only. Nothing in this table changes a promotion gate (RISK_POLICY.md, Issue #10).

Legend: **G** = evidence on real data · **Y** = built and tested on synthetic or partial data, real evidence missing or thin · **R** = absent, failed or blocked.

| Stage | NFL | CBB | CFB |
|---|---|---|---|
| 1. Feature ingestion → model wiring | **Y**: R2 frozen runner `models/nfl/runit_nfl.py`, weather used vs collected; PBP features V1/V2 built but **FAILED** the 2026 holdout (`research/nfl_pbp_features/DIAGNOSIS.md`); V3 CPOE/4th-down prereg drafted | **Y**: frozen `models/cbb/sportsedge_cbb_model.py` (ratings 50% + four-factor 50%, hand-set, never ablated); PIT Torvik via `cbb_ratings_snapshots.py` | **Y**: `models/cfb/cfb_run_it.py`, CFBD saved-data replay only (no calls until 2027-01-01); opt-out/QB injury intake |
| 2. Authorized market pricing | **Y**: spread/total/ML/TT/alt from R2; props from DK via Endzone (`tools/private_api/endzone_dk_rows.py`) | **Y**: FG + 1H (`research/cbb_first_half/cbb_1h.py`); blend 0.25 | **Y**: FG + 1H; card 0.30 model; ML band −179..+199 |
| 3. Grading / settlement | **Y**: weekly prop grading; game grading via the runner | **Y**: `cbb_grade_request.py`, `cbbd_grade_evidence.py`; second-source mapping still pending (ChatGPT V4) | **Y**: `cfb_run_it_grade.py` (retryable half-score settlement) |
| 4. Chronological replay | **Y**: walk-forward / replay tooling hardened (#862, synthetic) | **Y**: `point_in_time_score_walkforward.py`; replay receipt clocks (candidate, not merged) | **Y**: bowl replay with pinned CFBD bytes + hash |
| 5. Calibration | **Y**: C1 market-relative challenger (frozen, forward); `research/audit/chronological_calibration.py` cohort-safe (#862) | **Y**: same tooling; no real-data cohort run posted | **Y**: same tooling; no real-data cohort run posted |
| 6. Paired DK benchmark | **Y**: graded DK pool exists outside the repo (owner's private record); no public reviewable paired run | **Y**: dashboard CLV/calibration (Dec); thin | **R**: OA-1 forward bowls frozen (`FROZEN_oa1_forward_bowls_20261226.json`), **n < 15 settled**; nothing to score yet |
| 7. Statistical validation (Holm, OOS, vs DK close) | **R**: zero families validated; V2 failed; R2 frozen through Week 18 | **R**: zero families validated (`docs/research/CBB_FINISH_PLAN_AND_VALIDATION_MASTER_20261224.md`) | **R**: zero families validated |

**Summary:** no cell is GREEN. Stages 1–5 are YELLOW, built and tested. Stage 7 is RED for every sport. No family has passed an out-of-sample, multiplicity-corrected test against DK, and that is the honest state.

## What would turn a cell green (next actions, owner-free unless noted)
1. **CFB stage 6:** score OA-1 once n ≥ 15 bowls settle. No new data needed; time-bound (mid-January).
2. **NFL stage 6:** a public, reviewable paired benchmark needs graded DK rows that can be published without exposing private odds. Use `paired_forecast_benchmark.py` on a hashed export; publish only metrics. **Needs an owner decision** on what may be public.
3. **CBB stage 1:** four-factor leg ablation (prereg draft, research only) on permitted PIT snapshots. Its power depends on snapshot coverage.
4. **NFL stage 1:** V3 CPOE/4th-down after #687 review of the prereg. Expected to fail at this power.
5. **CBB stage 3:** land the second-source grading identity (ChatGPT V4, `b5adee97…`) after independent review. Its bytes are not yet posted.
6. **All stage 5:** run cohort-safe calibration on real graded pools (local, private inputs; metrics only on #687).

## Genuine blockers
- **CFBD/CBBD:** zero calls until 2027-01-01, by owner rule. CFB/CBB features are limited to saved replays.
- **DK price history:** owner/Muse captures, plus the EndzoneAPI/OddsPapi gap fill. There is no automated DK capture, by rule, so historical DK depth is what was captured.
- **Validation needs sample.** Most families need many more prospectively captured, graded games than exist. This cannot be shortened without breaking the rules.
