# NFL prospective validation protocol (frozen 2026-11-29, before Week 13)

Status: all NFL markets PAPER / 0u / NON_COUNTED. DraftKings is the primary benchmark.

## Models
- BASELINE (incumbent): R2 game model (models/nfl/game_model_r2, hl 120d, ridge 8) + P1 props (models/nfl/props_p1).
- CHALLENGER C1-recv: receiving yards = snap% x 60 x targets/snap x yards/target (models/nfl/r3/recv_decomp.py, params fixed as committed).
- Further challengers (QB-adjusted team strength, rush/pass/receptions decompositions) must be committed with fixed params BEFORE the first week they are scored. Each starts its own cohort.

## Weekly procedure
1. Before first kickoff: run baseline + every challenger; write projections, probabilities and DK prices to an immutable pregame record (create-only). Hash it and post hash on #57.
2. Capture DK closing prices (both sides) at kickoff.
3. After games: grade with models/nfl/ops/clv_grade.py. No edits to locked rows.

## Metrics (challenger vs baseline, same rows)
- Games: margin and total MAE/RMSE.
- Players: MAE by market and position.
- Probabilities: Brier, log loss, calibration by decile, quantile coverage (10/50/90).
- Market: CLV vs verified DK close (no-vig).
- Integrity: point-in-time inputs only; any leak voids the cohort.

## Promotion
- Minimum 4 scored weeks AND minimum sample (>=400 player-market rows or >=40 games for game markets).
- Must improve aggregate MAE and Brier with a bootstrap 90% CI that excludes zero, and not degrade calibration.
- Positive CLV is supporting evidence, not proof of profit.
- Any material change to a challenger during Wks 13-18 starts a new cohort; no retroactive tuning of locked forecasts.
- ChatGPT audits formulas, data integrity and results before any promotion.

## Dev data note
2023-2025 and 2026 Wks 1-12 are development data (2025 has been used repeatedly). Only Wks 13-18 2026 count as holdout.
