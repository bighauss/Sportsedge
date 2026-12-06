# PREREG: NFL weather models W1 (game totals) and W2 (player-prop means)

Status: **PAPER / 0u**. Research successors. They do **not** modify the frozen v5, N2 or L1 models.
Authority: owner direction on 2026-12-06 ("Models need to use weather"), on top of the earlier go ("Everything has my go ahead"). This covers the build and the backtest spec. Adoption still requires the forward test below.

## Inputs
- **Forward:** NWS hourly forecasts from api.weather.gov (free, public), taken as the forecast hour nearest kickoff and captured **before** kickoff (`nws_snapshot.py`).
  - Raw JSON stays local. Its SHA-256 and fetch time are committed.
  - Outdoor venues only. Domes and closed roofs are recorded as INDOOR with no adjustment.
- **Historical fit:** nflverse kickoff weather (`games.csv` temp and wind; pbp `weather` text for precipitation).
  - **Leakage:** these are observations at kickoff, not earlier forecasts, so historical gains are an **upper bound**.
- **Features:** wind_x = max(mph − 10, 0); cold_x = max(40 − °F, 0); precip from the wet regex.
  - Forward precip = probability ≥ 50% **and** a wet word **and** not "chance".
  - An outdoor game with missing weather is recorded as WEATHER_MISSING, with no adjustment. Nothing is imputed.

## Frozen fits (TRAIN 2018–22)
- **W1** (`results/w1_dev_20261206_params.json`):
  - E1 total + 0.912 − 0.4651·wind_x − 0.2048·cold_x − 6.1393·precip.
- **W2** (`results/w2_dev_20261206.json`): multiplier m = 1 + b_wind·wind_x + b_cold·cold_x + b_precip·precip, applied to each prop family's mean. Its precip coefficients are:

  | Family | b_precip |
  |---|---|
  | passing yards | −0.088 |
  | receiving yards | −0.103 |
  | receptions | −0.082 |
  | completions | −0.066 |
  | passing TDs | −0.203 |
  | rushing yards | +0.073 |

## DEV 2023–25 (descriptive; no DK prices)
- **W1 totals RMSE:** E1W 13.339, E1 13.431, closing line 13.013.
  - Weather explains a little of the closing line's total error out of sample (R² +0.0088). That is not tested for significance and is likely inflated by leakage: kickoff rain is observed, not forecast.
- **W2:** every passing and receiving family improves out of sample in bad-weather games. Passing yards RMSE goes from 88.08 to 86.73. Rushing yards is flat.

## Forward test (the only route to adoption)
- **W1:** spread is not used. Total and team-total rows come from pre-kickoff DK game-line captures.
  - Brier(E1W) vs Brier(DK no-vig, power) and vs Brier(E1), on identical rows.
  - Probabilities: P(over) = Φ((t − line)/13.812) for totals. Team totals take t/2 ± E1 margin/2 with SD 9.619 (the L1 team SD).
- **W2:** for every N2-enrolled prop and every L1 prop in an **outdoor** game, the forward mean is the frozen N2/L1 mean × m.
  - Probability is recomputed with that family's own frozen distribution.
  - Compared by Brier with the unadjusted model and with DK no-vig, on identical rows.
  - Indoor rows are reported but excluded from the test, since m = 1 there.
- **Inference:** game-clustered bootstrap, 2,000 reps, seed 20261206.
  - k = 2 families (W1, W2), so α = 0.05/2. Adoption needs a win over **both** the model without weather and DK.
- **Stopping rule:** 150 outdoor rows per family, or after week 18 of the 2026 season. Weather samples are small: a family below 150 is reported as UNDERPOWERED and not extended.
- Every forecast must be fetched before kickoff. A game without one is NO_FORECAST, and nothing is backfilled.
- If a family fails, it stays retired.

## Week 13
- `forward/e1w_2026_wk13_predictions.json` and `forward/w2_2026_wk13_multipliers.json` come from the 15:00Z NWS snapshot. Both are committed before the 18:00Z first kickoff.
