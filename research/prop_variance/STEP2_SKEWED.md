# Step 2: train-only parametric skewed fits (`skewed_fit.py`)

PAPER research only, NFL only, proxy lines (not sportsbook). Stacked on PR #571.

Per forecast-size bin, fitted on 2018–2022 only: a zero-inflated gamma on Y/f for yards
(method of moments) and a negative binomial (mean c·f, dispersion r) for receptions.
Holdout 2023–2025, same proxy lines and inputs as #571 (sha256 identical to `INPUT_SHA256SUMS`).
Output: `nfl_prop_skewed_2018_2022_vs_2023_2025.json`.

| Stat | holdout players-games | ECE fixed / empirical / parametric | Log loss fixed / empirical / parametric |
|---|---|---|---|
| pass_yds (zi-gamma) | 1,619 | 0.027 / **0.006** / 0.012 | 0.621 / **0.604** / 0.604 |
| rush_yds (zi-gamma) | 3,054 | 0.057 / 0.014 / **0.009** | 0.671 / 0.657 / **0.657** |
| rec_yds (zi-gamma) | 7,285 | 0.060 / 0.013 / **0.008** | 0.679 / 0.654 / **0.654** |
| receptions (negbin) | 7,285 | 0.039 / **0.015** / 0.016 | 0.650 / **0.647** / 0.650 |

Over-bias (pred − obs P(over), pts) at line = forecast: rush 6.4 fixed → 1.7 empirical → 1.2 zi-gamma;
rec 6.3 → 1.6 → 0.9. Full per-delta bias is in the JSON (`over_bias_pts`).

Choice for pricing: **zi-gamma for rush/rec yards; empirical ratio for pass yds and receptions**.
The negbin under-predicts low receptions overs (−3.3 pts at 0.75f). It still excludes DNP
(nflverse rows exist only for players who recorded stats), so the real downside is larger.
CFB must be fitted separately on CFB player data; never transfer these parameters.

Reproduce: `python research/prop_variance/skewed_fit.py ps_*.csv.gz --out <json>`
Tests: `python -m unittest research/prop_variance/test_skewed_fit.py`
