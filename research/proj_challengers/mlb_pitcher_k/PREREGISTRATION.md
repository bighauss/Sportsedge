# PRE-REGISTRATION — MLB starting-pitcher strikeouts projection (challenger K1)

Committed BEFORE any result was computed (Dec 3, 2026, ~00:05 CT). PAPER / 0u / NON_COUNTED.
The frozen `models/mlb/sportsedge_mlb_model.py` is not touched; this is a separate module.

## Model K1 (all constants fixed a priori, nothing fitted on the test seasons)
For each start, using ONLY pitches from games on earlier dates (strict date < game date):
- Pitcher K% = (K_season + M_p * prior) / (BF_season + M_p), M_p = 150 BF; prior = previous-season K% shrunk to the
  league rate with 200 BF of league weight (league rate from all prior-date plate appearances).
- Opponent K% (team batting, season to date, shrunk with 300 PA to league) combined with pitcher K% by log5 against
  the league rate.
- Expected batters faced = (sum of BF over the pitcher's last 10 starts + 3 * league starter mean BF) / (n + 3).
- Distribution: BF ~ discretized Normal(expected BF, sd 4.5) truncated to [3, 40]; K | BF ~ Binomial(BF, K%).

## Baselines
- B0: pitcher's mean K per start this season to date (fallback previous season, then league starter mean), Poisson.
- B1: K1 without the opponent adjustment (isolates the opponent term).

## Evaluation
- Data: sportsdataverse-data `mlb_statcast` releases (repo MIT; Baseball Savant / MLBAM upstream), downloaded to
  the box only; NO raw data committed. Starter = first pitcher used by a team in a game; regular season only.
- 2023 = warm-up prior only. 2024 = reported (no tuning). TEST = 2025 and 2026 seasons.
- Metrics: MAE and RMSE of mean K; Brier and log loss of P(K > L) for ladder L in {3.5, 4.5, 5.5, 6.5, 7.5};
  calibration (10 bins, slope/intercept); day-block bootstrap (2,000 reps, seed 20261203) of MAE(K1) - MAE(B0).

## Pass criteria (all required)
1. In BOTH test seasons, MAE(K1) < MAE(B0) with the bootstrap 95% CI of the difference entirely below 0.
2. Pooled test log loss of K1 < B0 at every ladder line.
3. Calibration slope within [0.9, 1.1] pooled.
Otherwise REJECT. Opponent term kept only if K1 beats B1 on pooled test MAE with CI below 0.

## What this CANNOT show
No free, licensed, timestamped history of DraftKings (or any book's) strikeout prop lines exists in the source
registry, so a pass shows only a better projection than naive baselines. It is NOT evidence of an edge versus
the market. Market comparison requires a forward capture routine (listed in the results file).
