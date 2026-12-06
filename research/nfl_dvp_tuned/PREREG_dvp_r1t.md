# PREREG DVP-R1T: TRAIN-tuned version of Perplexity's DVP-R1 (owner: "You make the call and do", 2026-12-06)

Status: **PAPER / 0u**. Accuracy research only: no prices, no ROI, no CLV.
- Model code: Perplexity's `dvp_r1.py`, imported **unmodified** from `perplexity/nfl-dvp-20261206` @ `f5b1a9628aaaa7c1367314abaf2e6fcd9e438c65`. The runner checks that this exact commit is checked out.
- Perplexity's branch is not edited. This is a successor run on Claude's branch.
- The untuned DEV result on #57 (7460275137) has **already been seen**: DVP was worse than or tied with plain. That is disclosed here. This tuning is a fresh attempt with rules fixed before any tuned DEV number exists.

## Fixes vs the hand-off runner
- **Regular season only.** Filter on `game_type == "REG"` for the 2023–26 CSV and `season_type == "REG"` for the 2018–22 nflverse files. This fixes the no-op filter that let playoff weeks into DEV.
- Same families (receiving yards, receptions, passing yards), positions, usage columns, duplicate-key drop, and `snap_present` drop where that column exists.

## Tuning (TRAIN 2018–2022 only; nflverse `stats_player_week_<season>.csv`; hashes recorded)
- Grid: k ∈ {30, 60, 120, 240, 480} × lam ∈ {0.25, 0.5, 1.0}. These are `split_predict`'s only exposed DVP parameters; half-life stays 4.
- Per family, pick the (k, lam) with the lowest TRAIN MSE of `pred_dvp_single` (the primary DVP predictor) on common support. Ties go to larger k, then smaller lam.
- If the pick sits at the grid edge that is closest to "no adjustment" (k = 480 or lam = 0.25), record DVP_SIGNAL_AT_SHRINK_EDGE. The data are pushing DVP toward doing nothing.

## DEV (2023–2024, REG, from the committed CSV), run once with the tuned settings
- Report all four predictors and the paired MSE differences vs plain, with 95% game-week-cluster CIs. This is `evaluate()`, unchanged.
- **Holm across the 3 primary families** for single-stat DVP vs plain, using the bootstrap CI test at the matching level. With 3 families, the per-family levels are 0.05/3, 0.05/2 and 0.05 in order.
- **Pass** requires single-stat DVP to beat plain, with the CI entirely below 0 at the Holm level.
- A family that fails is **retired** for this construction. 2025 stays unopened unless a family passes. If one does, the next step is a holdout freeze and forward 2026, not adoption.
