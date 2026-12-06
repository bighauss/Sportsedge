# PREREG: DVP-R1 opponent-adjusted defense-vs-position challenger

Status: **PAPER / 0u**. Research challenger on branch `perplexity/nfl-dvp-*`. Does not modify frozen v5, N2, L1, E1 or W1/W2. No CLV. ChatGPT/Muse/owner own price captures; this file claims no prices exist.

## Hypothesis
H1: multiplying a player's own prior-only baseline by a shrunk, opponent-adjusted (defense x position) multiplier lowers out-of-sample error vs the unadjusted baseline on identical rows.
H2: separating usage (targets/attempts) from efficiency (output per opportunity) is not worse than a single-stat multiplier, and beats a usage x efficiency baseline without DVP.
H3 (price test, only with authentic both-sided DraftKings prop prices): DVP-R1 probabilities beat DK no-vig probabilities on Brier/log loss on identical rows, then actual-price ROI.

## Method (frozen before any real-data run; see A1 below)
- Baseline: recency-weighted mean of the player's earlier valid games, half-life 4 games, min 3 valid prior games.
- Defense signal: residual ratio (actual - baseline)/baseline (baseline >= 0.5), aggregated by (defteam, pos) from games strictly before the target (season, week); shrinkage k=60 pseudo-games; strength lam=0.5; clip [0.75, 1.25].
- Caveat (ChatGPT): player residuals are only partly opponent-adjusted by prior baselines. A schedule-adjusted joint fit (player + defense effects) is a separate, later challenger.
- Usage/efficiency split: pred = usage baseline x usage DVP x (output per opportunity baseline x efficiency DVP).
- Weather multipliers (W2) are NOT combined here.

## Compared predictors on identical rows (common support)
1. plain recency baseline; 2. usage-only (usage baseline x efficiency baseline, no DVP); 3. single-stat DVP; 4. split DVP.

## Data and splits (chronological)
- TRAIN 2018-2022: BLOCKED (not supplied). Without it no parameter is tuned; k, lam, half-life stay at the defaults above and nothing is claimed as tuned.
- DEV 2023-2024 from `nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv` (blob f8a324455b49827a3471b0aace7fb24c66a7c38d), accuracy only.
- HOLDOUT 2025: unopened by this challenger. `run_dev.py` refuses 2025+ without a freeze SHA. If it is ever inspected before freeze it is reclassified as DEV and only forward 2026 counts.
- FORWARD 2026: weekly, frozen predictions committed before kickoff.

## Primary families and inference
- Primary (Holm, family-wise alpha 0.05): passing yards, receiving yards, receptions. Exploratory: rushing yards, completions, passing TDs, anytime TD.
- No-line scoring: RMSE, MAE, bias; paired squared-error difference with game-week-cluster bootstrap (2,000 reps, seed 20261206), reporting distinct cluster counts.
- Price metrics (authentic both-sided DK quotes only): Brier, log loss, calibration, actual-price ROI, win rate, sample size, CIs. Minimum for an adoption claim: 40 game-weeks and >=300 settled rows per family, otherwise UNDERPOWERED.

## Rejection rules
- A family is rejected if the 2025 holdout is not better than the plain baseline or the paired CI includes zero after Holm.
- A family that passes accuracy but fails the price test stays research-only. Zero/negative results are retained.
- No post-hoc thresholds, subgroups or windows; amendments need a dated entry and a fresh holdout.

## Amendment A1 (2026-12-06, before any real outcome was viewed)
Defects reproduced by ChatGPT on a20768a5 and fixed: (1) zero-opportunity rows made efficiency NaN and NaN history propagated through baselines -> baselines now average only prior finite observations; usage uses active games (zeros allowed), efficiency only positive-opportunity games; (2) duplicate player-season-week keys leaked same-week results -> duplicates raise ValueError in code, `run_dev.py` drops all rows of a duplicated key and reports the count, and baselines use strictly earlier (season, week) regardless of sort. Added tests for each case (9 synthetic tests). Inactive/missing-stat players: `snap_present` == 0 rows are dropped from evaluation, not scored as zeros.

## Synthetic evidence only
Unit tests use simulated data to prove mechanics. They do not show any NFL signal.
