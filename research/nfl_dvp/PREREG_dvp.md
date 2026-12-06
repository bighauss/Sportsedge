# PREREG: DVP-R1 opponent-adjusted defense-vs-position challenger

Status: **PAPER / 0u**. Research challenger on branch `perplexity/nfl-dvp-*`. Does not modify frozen v5, N2, L1, E1 or W1/W2. No CLV. Muse/ChatGPT/owner own price captures; this file claims no prices exist.

## Hypothesis
H1: multiplying a player's own prior-only baseline by a shrunk, opponent-adjusted (defense x position) multiplier lowers out-of-sample error and Brier score vs the unadjusted baseline on identical rows.
H2: separating usage (targets/carries/attempts) from efficiency (yards per opportunity) is not worse than a single-stat multiplier.
H3 (price test, only when authentic DraftKings both-sided prop prices exist): DVP-R1 probabilities beat DK no-vig probabilities on Brier on identical rows.

## Method (frozen before any real-data run)
- Baseline: recency-weighted mean of the player's earlier games, half-life 4 games, min 3 games.
- Defense signal: residual ratio (actual - baseline)/baseline, aggregated by (defteam, pos) from games strictly before the target (season, week); shrinkage k=60 pseudo-games; strength lam=0.5; multiplier clipped to [0.75, 1.25].
- Opponent strength is partly absorbed by the baseline (player's own prior opponents). Pace is neutralized by using ratios. Weather multipliers (W2) are NOT combined here.
- Usage/efficiency split: pred = usage baseline x usage DVP x (yards/opportunity baseline x efficiency DVP).

## Data and splits (chronological)
- Tune k, lam, half-life on TRAIN 2018-2022 only (needs 2018-2022 player stats; BLOCKED until supplied).
- DEV 2023-2024: descriptive; any further tuning must be listed here as an amendment before 2025.
- HOLDOUT 2025: untouched. Evaluated once, after parameters and this file are frozen by commit SHA.
- FORWARD 2026: weekly, with frozen predictions committed before kickoff.
- Source: nflverse weekly player stats (free, public). Nothing downloaded after the fact may be presented as a pre-game capture.

## Primary families and inference
- Primary (Holm-corrected, family-wise alpha 0.05): passing yards, receiving yards, receptions. Exploratory: rushing yards, completions, passing TDs, anytime TD.
- Accuracy metrics (no prices): RMSE, MAE, bias on identical rows vs unadjusted baseline. Probability metrics need a line: Brier, log loss, calibration by decile, using the observed line only when an authentic quote exists.
- Price metrics (only with authentic both-sided DK quotes): actual-price ROI, win rate, Brier, log loss, sample size. Unit of resampling: game-week clusters, 2,000 bootstrap reps, seed 20261206. Report 95% CIs.
- Minimum sample for any adoption claim: 40 weather-independent game-weeks with DK quotes and >=300 settled rows per family; otherwise report UNDERPOWERED.

## Rejection rules
- A family is rejected if the HOLDOUT 2025 RMSE or Brier is not better than the unadjusted baseline, or if the CI of the paired difference includes zero for primary families after Holm.
- A family that passes accuracy but fails the price test (H3) stays research-only.
- No post-hoc threshold, subgroup or window changes; amendments need a dated entry and a fresh holdout.

## Synthetic evidence only
unit tests use simulated data to prove mechanics (no future leakage, multiplier bounds, null costs little). They do not show any NFL signal.
