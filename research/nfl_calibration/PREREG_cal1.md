# PREREG CAL-1: linear recalibration of R2 margin and total projections (NFL)

Written and committed **before** CAL-1 is scored. PAPER / 0u. Covered by the owner's Dec 20 "finish and knock out NFL model" request: build plus backtest only, not adoption.

## Challenger
For margin M and total T separately: x' = mean_dev(x) + b × (x − mean_dev(x)) + (mean_dev(y) − mean_dev(x)), with b the OLS slope of actual on projection. Fitted once on the dev walk-forward, then frozen. Team projections for pricing are rebuilt as home = (T' + M') / 2 and away = (T' − M') / 2. No other variants.

## Data
R2 walk-forward exactly as in `research/nfl_team_totals/ttk_test.py::walk_forward`: refit strictly before each week's first gameday, nflverse `games.csv` sha256 `072852b88a7dde0a99aa190dfef411c4c7aea6ab1e26b17719085442684957a6`. Closing lines: the same file's `spread_line` / `total_line`, used **only as evaluation targets, never as inputs**. **Dev:** 2016–2021. **Test:** 2022 through 2026 week 15.

## Primary (margin and total, each separately)
Paired absolute-error gain on test, MAE(baseline) − MAE(CAL-1), game bootstrap, 2,000 reps, seed 20261220. **PASS** if the 95% CI lower bound > 0.

## Secondary (descriptive, no pass/fail)
Against the closing line, on test games where |projection − close| ≥ 2 (pushes excluded): ATS and over/under hit rate, baseline vs CAL-1, with n. Log loss of P(cover close) and P(over close) under the runner's SDs (`dist.json`).

## Disclosure
Before writing this, I saw both periods' slopes: margin 1.150 (dev) / 1.087 (test); total 0.802 / 0.782; team 1.011 / 0.980. The parameters still come from dev only.

## What a PASS allows
A labelled experimental pricing option. Adoption, and any change to the frozen R2 config or card, is the owner's decision.
