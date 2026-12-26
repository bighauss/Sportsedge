# NFL Statistical Validation Master Design (Slow-Track Preregistration)

- **Date:** 2026-12-23
- **Status:** PREREGISTERED DESIGN ONLY — PAPER / 0u — ZERO FAMILIES VALIDATED
- **Scope:** NFL game, first-half, alternate, correlated, and player-prop market families
- **Frozen Code Policy:** `engine/sportsedge_v5.py` and all frozen models/tests remain untouched. All challengers run as versioned experimental modules (`research/nfl_drive_sim/`, `research/nfl_usage_props/`) until independently reviewed and certified.
- **Cost & Data Policy:** $0 spend; free public point-in-time sources (`research/nfl_warehouse/`, nflverse, Open-Meteo PIT) plus owner-supplied private DraftKings rendered captures only. Never manufacture probabilities, quotes, timestamps, or EV.
- **Related Designs:**
  - `docs/research/NFL_D2_EOH_PREREG_20261221.md` (PR #816 — end-of-half clock challenger)
  - `docs/research/NFL_DRIVE_VARIANCE_CHALLENGER_DESIGN_20261223.md` (PR #830 / #338 — drive-count variance)
  - `docs/research/NFL_CFB_MARKET_BLIND_PLAYER_CHALLENGER_DESIGN_20261223.md` (PR #830 / #455 — market-blind player challenger)

---

## 1. Objective & Non-Certification Invariant

Passing software tests establishes engineering correctness and determinism, **not** statistical accuracy or betting edge. No NFL market family may move from `PAPER / 0u` to certified status until it passes every chronological out-of-sample gate below under independent review.

## 2. Point-in-Time Data & Leakage Prevention

1. **Strict Warehouse Cutoffs:** Every backtest and walk-forward evaluation MUST query `warehouse.as_of(WH, table, freeze_utc)` with microsecond-preserved observation clocks (`research/nfl_warehouse/warehouse.py`) strictly prior to kickoff (`observed_utc < freeze_utc < kickoff_utc`).
2. **Injury & Inactive Integrity:** Injury snapshots MUST record exact observation clocks and per-fixture source coverage (`research/nfl_injury_snapshot/snapshot.py`). Verified inactive players (including WR workload holds without direct quotes) MUST fail closed before pricing.
3. **Private Benchmark Quotes:** DraftKings closing/pregame rendered captures (never DK API; never synthetic quotes). Any missing benchmark or private dataset (e.g., private NFL 572-offer exports for #457) MUST be marked `BLOCKED_MISSING_PRIVATE_DATA` rather than imputed.
4. **Settlement Alignment:** Grading MUST use US Eastern card-date matching (`models/nfl/runit_grade.py`), official play-by-play settlement semantics (`research/nfl_drive_sim/settlement_pbp.py`), and push-adjusted decisive probability comparisons (`research/nfl_experimental_card/render.py`).

## 3. Chronological Walk-Forward Split Structure

- **Training / Calibration Window:** Expanding chronological window starting from 2019–2023 seasons (re-fit at most once per season boundary; zero look-ahead).
- **Development / Model Selection Split:** 2024 regular season + postseason (used for challenger tuning and ablation only; never reported as final holdout).
- **Sealed Out-of-Sample Walk-Forward Holdout:** 2025 regular season + postseason and prospective 2026 fixtures (scored strictly sequentially, week by week, with locked parameters and SHA-256 receipts before kickoff).
- **Minimum Sample Sizes per Market Family:**
  - Full-game main markets (spread, total, ML): >= 200 settled games in holdout.
  - First-half main markets (1H spread, 1H total, 1H ML): >= 150 settled games with verified 1H DK captures.
  - Alternate markets & correlated/joint outcomes: >= 250 settled fixture-lines across >= 10 distinct game weeks.
  - Player props (per stat family: passing yards, rushing yards, receiving yards, receptions, anytime TD): >= 300 settled player-fixtures with verified pregame inactive lists.

## 4. Statistical Workstreams & Challenger Hypotheses

Each workstream is evaluated independently against the frozen baseline (D2/U1) and against DraftKings closing no-vig probabilities:

| Workstream | Core Statistical Question | Primary Diagnostic Metrics | Target Modules |
|---|---|---|---|
| **4.1 Game-Script Accuracy** | Do drive-state transitions (pass/run mix, tempo, 4th-down aggression by score differential and quarter) match empirical nflverse PBP? | Score-diff x quarter state-transition KL divergence; 2H comeback & blowout tail calibration | `research/nfl_drive_sim/` |
| **4.2 Drive Efficiency & EOH** | Does D2-EOH (#816) + drive-count variance (#338) reduce bias in points-per-drive, 1H totals, and full-game total variance? | Mean & variance error of drives/game, points/drive, 1H vs 2H scoring split, PIT uniformity | `eoh_challenger.py`, `edge_audit.py` |
| **4.3 Touchdown Allocation** | Does conserved team TD allocation (`shared_td_allocation.py`) calibrate QB pass TD vs RB rush TD vs WR/TE rec TD shares without exceeding team TD draws? | Conservation error (must be 0.0), per-position Brier & log-loss, anytime-TD calibration slope | `research/nfl_usage_props/shared_td_allocation.py` |
| **4.4 Player Usage & Redistribution** | Do conserved target/carry budgets (`opportunity_pool.py`, `opportunity_roster.py`, `qb_workload_ledger.py`) improve prop sharpness and handle inactive-player holds? | Team volume conservation error (0.0), usage-share MAE, inactive-teammate hold coverage | `research/nfl_usage_props/` |
| **4.5 Weather Adjustments** | Do pregame Open-Meteo PIT wind/precip/temp features improve outdoor passing/total/kicking calibration beyond dome/outdoor indicator? | Out-of-sample delta log-loss on high-wind (>=15 mph) & precip outdoor games (informational-only until proven) | `research/nfl_weather_flag/` |
| **4.6 Alternate Markets** | Are tail probabilities (alt spreads, alt totals, alt player yardage/reception ladders) well-calibrated across extreme quantiles (p < 0.20, p > 0.80)? | Quantile pinball loss, tail ECE (deciles 1-2 and 9-10), monotonicity violations (must be 0) | `research/nfl_drive_sim/`, `shared_fixture_prices.py` |
| **4.7 Correlated Outcomes** | Does single-draw joint simulation (`shared_joint_ledger.py`) reproduce empirical game-stat and teammate-stat correlations (e.g., QB pass yds <-> WR rec yds, team margin <-> RB carries)? | Empirical vs simulated Spearman/Pearson correlation RMSE, joint-event Brier score on 2-leg & 3-leg events | `shared_joint_ledger.py`, `opportunity_trace.py` |

## 5. Calibration, Benchmark, and Multiple-Testing Gates

1. **Proper Scoring Rules (Primary):** Out-of-sample **Log-Loss** and **Brier Score** compared to:
   - (a) Frozen baseline model (must improve with block-bootstrap 95% CI excluding 0, clustered by game-week).
   - (b) DraftKings no-vig benchmark on exact matched pregame captures (paired Diebold-Mariano / week-clustered paired bootstrap).
2. **Calibration:**
   - Expected Calibration Error (ECE, 10 equal-mass bins) <= 0.025 for main markets and <= 0.035 for props/alt markets.
   - Reliability slope in [0.90, 1.10] and intercept in [-0.03, +0.03].
   - Probability Integral Transform (PIT) KS-test / histogram check for continuous/count distributions.
3. **Multiple-Testing Correction:**
   - Across all evaluated market families and challenger variants within a review cycle, apply **Benjamini-Hochberg FDR control (q <= 0.05)** for exploratory screening and **Holm-Bonferroni family-wise error control (alpha <= 0.05)** for any certification claim.
   - Every tested variant (including null and negative results) MUST be logged in the preregistration receipt so survivor bias is impossible.
4. **Disagreement & Risk Guardrails:**
   - Maintain the 12-point / 0.12 decisive-probability disagreement hold (`render.py`) during paper evaluation; track held rows separately to verify whether large model-market disagreements are model defects or genuine signal.
5. **Determinism & Auditability:**
   - Fixed seed, fixed simulation count, pinned input SHA-256 hashes, full-history git bundle verification, and independent reviewer sign-off before any merge or status change.
