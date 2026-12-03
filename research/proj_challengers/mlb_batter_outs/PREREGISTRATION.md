# PRE-REGISTRATION — MLB batter hits / total bases (HB1) and pitcher outs (O1)

Committed and pushed BEFORE any result was computed (Dec 3, 2026 CT). PAPER / 0u / NON_COUNTED.
Frozen `models/mlb/sportsedge_mlb_model.py` untouched. Same data/pipeline as K1 (sportsdataverse-data `mlb_statcast`,
regular season, PA-ending events, `truncated_pa` excluded; no raw data committed). Walk-forward by date: each day
is projected from strictly earlier dates only. 2023 warm-up, 2024 reported (no tuning), TEST = 2025 and 2026.

## HB1 — batter hits and total bases (batters in the starting lineup)
Lineup slot = order of a team's first 9 distinct batters in the game (the confirmed lineup is public pregame).
- PA distribution per slot: empirical distribution of PA for that slot from all prior dates (league-wide).
- Per-PA outcome rates for the batter over {1B, 2B, 3B, HR, other}: season-to-date counts shrunk to a prior with
  M = 200 PA, prior = previous-season batter rates shrunk to league with 300 PA (league from prior dates).
- Opposing starting pitcher: hits-per-BF allowed, season to date shrunk with 300 BF to league; all four hit-type
  rates scaled by the log5 odds-ratio factor of (batter hit rate, pitcher hit-allowed rate, league hit rate),
  keeping the batter's hit-type mix. (Pregame you know the probable starter; we use the actual starter.)
- Hits | PA ~ Binomial; TB | PA = sum of PA i.i.d. multinomial outcomes (exact convolution).
- Lines: hits > 0.5, > 1.5; TB > 0.5, > 1.5, > 2.5.
- Baseline B0: batter's season-to-date mean per game started (fallback previous season, then league slot mean), Poisson.
- Ablation B1: HB1 without the pitcher adjustment.

## O1 — starting pitcher outs recorded
Outs per PA event: field_out/force_out/fielders_choice_out/sac_fly/sac_bunt/strikeout = 1; grounded_into_double_play/
double_play/strikeout_double_play/sac_fly_double_play = 2; triple_play = 3; others 0. (Approximation: excludes
caught stealing / pickoffs; model and grading use the SAME definition, so it is a projection test, not an official stat.)
- Out rate per BF: pitcher season-to-date outs/BF shrunk with 150 BF to the previous-season rate (itself shrunk to
  league with 200 BF).
- BF: identical to K1 (last 10 starts + 3 league-mean pseudo-starts; discretized Normal sd 4.5, [3, 40]).
- Outs | BF ~ Binomial(BF, out rate), capped at 27.
- Lines: outs > 14.5, 15.5, 16.5, 17.5, 18.5.
- Baseline B0: season-to-date mean outs per start (fallback previous season, then league), Normal sd 3.5 discretized.

## Pass criteria (per target: hits, TB, outs; all required)
1. In BOTH test seasons MAE(model) < MAE(B0) with day-block bootstrap 95% CI (2,000 reps, seed 20261203) below 0.
2. Pooled test log loss of the model < B0 at every ladder line.
3. Pooled calibration slope within [0.9, 1.1].
Otherwise REJECT. Pitcher term (HB1) kept only if HB1 beats B1 on pooled MAE with CI below 0.

## What this cannot show
No free, licensed, timestamped history of hits / TB / outs prop lines exists, so a pass is a better projection than
naive baselines only, NOT an edge vs DraftKings.
