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

## Amendment WA1 (2026-12-06, ~15:40Z; before any week-13 game has started or been scored)
This amendment answers the independent Perplexity audit on #57 (7459938169) and the owner's request for a reproducibility bundle (7459984328).
- **Reproducibility bundle.** `repro/w1_per_game_train_dev.csv` holds every TRAIN and DEV game: ids, venue, roof, weather status and features, actual total, nflverse closing total (**NFLVERSE_NOT_DRAFTKINGS**), E1, intercept-only and E1W.
  - `repro/w1_ablation_dev.json` holds paired squared-error differences with game-clustered and venue-clustered bootstrap CIs. It is made by `w1_bundle.py`.
  - All of this is public nflverse-derived data, with no DK prices. Input hashes are in `../nfl_epa/results/inputs_sha256.txt`.
- **Ablation result (DEV, n = 720).**
  - The intercept-only comparator, fitted on TRAIN, adds **0.0**: E1's own OLS intercept already absorbs the mean. So the intercept is **not** where E1W's gain comes from.
  - E1W's gain over E1 is **not statistically clear**. The mean paired squared-error difference is −2.45; the 95% CI is [−6.58, +1.72] game-clustered and [−6.92, +1.82] venue-clustered.
  - In bad-weather games only (177 games, 21 venues, **32 precipitation games**): −12.2, venue-clustered CI [−26.8, +3.1]. Not clear either.
  - E1W is worse than the nflverse close: +8.60, game-clustered CI [+0.33, +16.97].
- **Stopping rule (replaces "150 outdoor rows").** Each family runs to **20 distinct weather games** (games with any non-zero weather feature, i.e. m ≠ 1), or to week 18 if that comes first.
  - Only rows with m ≠ 1 are tested. Indoor and dry rows are reported separately and descriptively.
  - The game is the inference unit.
- **Multiplicity.** W2's seven prop families (passing yards, completions, attempts, passing TDs, receiving yards, receptions, rushing yards) are each tested at α = 0.05/(1 + 7) = 0.00625, with W1 as the eighth test. Holm step-down is applied across the 8.
- **Forecast horizon.** The 15:00Z snapshot stays frozen and is reported.
  - For games kicking off at 21:05Z or later, the windows take a **second NWS snapshot** at or before 3 h before kickoff and produce `*_snap2` W1/W2 files, committed before kickoff.
  - The **latest pre-kickoff snapshot is primary**. That rule is fixed here, before any result is known.
- **Known limits, recorded and not changed for week 13** (changing them now would be post-hoc for this week):
  - Forecast vs observed: TRAIN uses observed kickoff weather, so the coefficients are likely too strong for forecast inputs (errors-in-variables). The fix is a retrain on archived forecasts (Perplexity's Open-Meteo plan). That is a new model with its own prereg, not an edit to W1/W2.
  - The DEN snow flag: the frozen "chance" exclusion gives MIA@DEN precip = 0. The third-party snow reports and the Circa total are unverified and are not DK.
  - Retractable roofs (ATL, ARI) are treated as INDOOR, because roof status is set only about 90 minutes before kickoff.
  - Venue identification: only 32 DEV precipitation games, so the precip coefficients are weakly identified.
- **WA1 clarification (15:39Z, before any snap2 exists).** "Second snapshot" means one fetched **within the 3 hours before kickoff, and before kickoff**. Snapshot files and their W1/W2 outputs are committed before the game's kickoff. If a game has no qualifying snap2, the 15:00Z snapshot is used.

## WG1 guards (2026-12-06T16:07Z; before any week-13 kickoff or result; no coefficient, mapping or threshold change)
- Found by adversarial testing: the forward scripts did not enforce "every forecast must be fetched before kickoff"; a wind text with no number (e.g. "Calm"), a missing temperature, or a rejected W2 row crashed the run; and W1 matched snapshots on home team only.
- `wxguard.py` now enforces it. Each case is recorded as a status and never imputed:
  - a forecast fetched at or after kickoff (or with no fetch time) → FORECAST_NOT_PRE_KICKOFF, no prediction;
  - a snapshot away team different from the E1 game's → SNAPSHOT_GAME_MISMATCH, no prediction;
  - unparseable wind or temperature → WEATHER_MISSING (adjustment 0, as the prereg already specifies).
- The 15:00Z W1/W2 forward files are reproduced **byte-for-byte** by the guarded scripts (test `test_committed_wk13_outputs_reproduce_exactly`). 14 tests in `test_wx_forward.py`.
