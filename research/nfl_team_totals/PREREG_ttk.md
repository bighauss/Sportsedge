# PREREG TT-K: key-weighted team-score distribution for NFL team totals (FG and 1H)

Written and committed **before** the TT-K test is computed. PAPER / 0u. Owner go for NFL team totals and alts (earlier ruling: "Go ahead with NFL team totals and alts"); a go authorizes build plus backtest, not adoption.

## Baseline (no fitted parameters)
Team score ~ Normal(mu, sd), discretized on integers k ≥ 0 (k = 0 takes all mass below 0.5).
- FG: mu = R2 walk-forward team projection; sd = sqrt((sd_margin² + sd_total²)/4) from `models/nfl/game_model_r2/dist.json` = **9.49**. This is the team SD implied by the margin and total SDs the runner already prices with (implied home/away correlation ≈ −0.05).
- 1H: mu = 0.5 × FG team projection (the runner's existing 1H share); sd = SD_1H / √2 = 9.5 / √2 = **6.72**.

## Challenger TT-K
The baseline PMF times a per-score weight w_k, renormalized per team-game.
- w_k = (dev count of team score k) / (sum over dev team-games of baseline P(k)), only where the dev count is ≥ 20; otherwise w_k = 1.
- Fit once on dev, then frozen. No other variants.

## Data and split
- Projections: R2 refit strictly before each week's first gameday (`runit_nfl.R2_CFG`, 4-season window), nflverse `games.csv` sha256 `072852b88a7dde0a99aa190dfef411c4c7aea6ab1e26b17719085442684957a6`.
- 1H scores: ESPN public scoreboard linescores (Q1 + Q2), `espn_halves.json` sha256 `80c40af8325e79389c90009e82060887ef05e8ef9adb2e0f823ae5702e19ae34`, joined on season, teams and final score.
- **Dev:** FG 2016–2021; 1H 2018–2021. **Test:** FG and 1H 2022 through 2026 week 15.

## Primary metric (each of FG and 1H separately)
Mean Brier of P(score > L) over half-point lines L with |L − mu| ≤ 4 (FG) or ≤ 3 (1H), baseline minus TT-K, paired by game. Game-clustered bootstrap, 2,000 reps, seed 20261220. **PASS** if the 95% CI lower bound > 0. Secondary (descriptive): exact-score log loss.

## Disclosure
Before writing this, I saw the baseline's calibration by line value on 2016–2021 and 2022–2026 (FG) and on 2024–2026 (1H). The 17.5 line was 3–4 pp overstated in both FG periods. The TT-K weights use dev only.

## What a PASS allows
TT-K may price team totals as a labelled experimental option. Adoption on any card is the owner's decision. Nothing is a validated play.
