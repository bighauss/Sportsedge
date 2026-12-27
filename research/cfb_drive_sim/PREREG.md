# Prereg: CFB drive-level Monte Carlo (cfb_drive_sim_v1) vs a points ridge. PAPER / 0u

Written before any 2025 or 2026 game was scored. Challenger only: nothing here touches the frozen model,
a card, or a price. Aggregate league rates (drive results, quarter means, overtime share) for 2016-2026
were looked at while checking the data; no 2025 or 2026 prediction was made or scored.

- **Model.** `drive_sim.simulate` with tables fitted on 2018-2024 drives, the pregame map fitted on
  2018-2024, and the six `TUNED` constants chosen on 2022-2024 walk-forward games. Ratings are refitted
  every Tuesday from finished games only. Tables and constants stay fixed for 2025 and 2026.
- **Holdout.** 2025 and 2026 regular-season games, FBS against FBS, scored once with 4,000 draws, seed
  20261226. Postseason games are reported apart and decide nothing.
- **Baselines.** (a) `screen`: ridge on points with the settings of `research/cfb_opp_adj/screen.py`,
  normal curve, SDs fitted on 2022-2024; (b) `ridge_tuned`: the same ridge with the long memory setting;
  (c) DraftKings closing lines where the source names DraftKings (2025 only; 2026 has none).
- **Metric.** Paired difference, model minus baseline, whole season-week blocks resampled 2,000 times.
- **Pass rules.**
  1. Margin MAE below `screen`, 95% interval below 0.
  2. Total MAE not worse than `screen` by 0.10 or more (upper end of the interval below 0.10).
  3. Win log loss below `screen`, interval below 0.
  4. Central 80% coverage of margin and of total between 0.77 and 0.83.
  5. Overtime rate within 1.5 percentage points of the observed rate.
  6. Alternate-line log loss (margin at centre +/- 7, 14, 21, 28 and total at centre +/- 7, 14, 21) not
     above the frozen normal curve (SD 15.5 / 15.0) put on the same centre: upper end below 0.002.
- **Reported, not a rule.** Everything against DraftKings, `ridge_tuned`, first half, second half,
  quarters, team totals. Expected before scoring: the model is worse than the DraftKings close.
- One run. A rule that fails is reported as failed; the constants are not re-tuned on the holdout.
- Tables: `cfb_drive_sim_v1_tables.pkl` sha256 fae989426529b23f8c50ad0d2f34630e91edf2401e052ca84d729e83e557fb7c (143,186 drives).
