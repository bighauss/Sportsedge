# DV-1: Shin vs proportional no-vig on DK two-way moneylines. Preregistration (PAPER / 0u)
Committed **before** any DV-1 result was computed. The method came from an owner-supplied source list on Dec 19 that cites `mberk/shin` (MIT). We use no package: the two-outcome Shin closed form is implemented directly.

## Hypothesis
For two-way DK moneylines, Shin's method (which moves vig toward longshots) gives better-calibrated win probabilities than the proportional method (`p_i / Σp`) that SportsEdge uses now, for example in `nv()`.

## Data
- **Source:** CFBD `/lines` (free key), provider `DraftKings`, CFB seasons 2023–2025 (regular season and postseason).
- **Include:** games with both `homeMoneyline` and `awayMoneyline` present and a final score from CFBD `/games`. Ties are excluded.
- **Caveat:** CFBD does not timestamp these quotes (they are probably closing or near-closing). This tests the *devig method*, not timing.

## Methods (fixed)
- **P:** proportional, `q_i = p_i / (p_h + p_a)`, where `p` is the implied probability.
- **S:** Shin, two outcomes. Solve for `z` in `Σ_i [sqrt(z² + 4(1−z)·p_i²/Σp) − z] / (2(1−z)) = 1` by bisection on [0, 0.5). Then `q_i = [sqrt(z² + 4(1−z)·p_i²/Σp) − z] / (2(1−z))`.

## Metric and pass rule
- **Per game:** log loss of the home-win probability, P minus S.
- **95% CI:** bootstrap with 2,000 resamples clustered by (season, week), seed 20261219.
- **Pass:** mean gain > 0 with CI lower bound > 0. Otherwise **REJECTED**, and proportional stays.
- **Secondary, reporting only:** Brier score, and calibration by favorite-price bucket.

## If it passes
Shin becomes a candidate devig for EV calculations. Any change to runner code needs its own owner go, plus a check on CBB and NFL two-way data. Frozen artifacts are untouched.
