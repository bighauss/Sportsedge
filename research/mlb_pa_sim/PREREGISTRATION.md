# MLB plate-appearance simulator: pre-registration (written before any 2025 or 2026 score was computed)

PAPER / 0u, NON_COUNTED. A challenger only; the native model is not edited. Not an edge claim.

**What.** `mlb_pa_sim_v1`: every regular-season game simulated 2,000 times from batter x pitcher outcome
probabilities (trailing results + trailing Statcast features), empirical runner moves, starter and bullpen usage.

**Split.** Prior sizes and fade times (`rates_config.json`) were tuned on 2022-2023 plate appearances. Which
families to keep, the ridge (1,000) and the 2,000 draws were chosen on 2022-2024. Move tables, hazards and reliever
choice for season Y are fitted on seasons Y-2 and Y-1 (2022 onward); Statcast coefficients on 2022 .. Y-1. Inside a
season the rates and features use earlier days only. Holdout 2025, then 2026, each scored once with
`run.py --holdout` (it refuses a second run). No change of code, constants or draws between or after them.

**Amendment, before any holdout score.** The 2023 development run showed draws a little too narrow (80% strikeout interval
held 84%, its own probability 87%) and earned runs too high. Two fitted parts were added, both estimated on seasons
2022 .. Y-1 only: day-to-day spread of a starter, a bullpen and the whole game (`fit.day_spread`), and the unearned share the
error rule misses (`fit.unearned_share`). They were compared on 2023 and 2024 only.

**Assumption.** The actual starting nine, catcher, starter and plate umpire are used. That is a CONFIRMED lineup, known one to
four hours before play. A morning forecast would be worse.

**Baselines on the same games.** `native`: the native model's negative-binomial method on point-in-time team, lineup, starter
and bullpen means (its own hand-exported inputs have no history). `league`: trailing home/away run averages through
the same negative binomial. `k1`: the repo's registered strikeout projection. `freq`: the player's own trailing share
of games over the line, shrunk to his order slot.

**Tests.** Difference in mean log loss, model minus baseline, 95% whole-day bootstrap (2,000 resamples).
A market PASSES when the interval is below 0 in **both** 2025 and 2026.
- Game: ML_HOME, RL_HOME-1.5, TOTAL_8.5, TT_4.5, F5_TOTAL_4.5, F5_ML_HOME, NRFI against `native`.
- Pitcher: PITCHER_K_5.5 against `k1`; PITCHER_OUTS_17.5, PITCHER_HITS_4.5, PITCHER_ER_2.5, PITCHER_BB_1.5 against `freq`.
- Batter: HITS_0.5, HITS_1.5, TOTAL_BASES_1.5, HOME_RUNS_0.5, RBI_0.5, RUNS_0.5, WALKS_0.5 against `freq`.
- Same-game pairs (home win + over 8.5, starter K over 5.5 + win, starter outs over 17.5 + win, hit + run, run + win,
  bases over 1.5 + team over 4.5): simulated joint probability against the product of the same run's two marginals.
All other lines, MAE, bias and 80% interval coverage are reported, not tested.

**Statcast ablation.** Plate-appearance log loss with and without the kept families in 2025 and 2026, and the cost of
dropping each. A family that costs nothing to drop in both years is reported as not earning its place.

**DraftKings.** The only free quotes are three prop markets (hits, total bases, strikeouts; two-sided, Sep 15-27 2026).
Model minus no-vig log loss with a whole-game bootstrap. Expected result: DraftKings is better (every earlier MLB
model here lost). Passing needs the interval below 0; with 13 days a pass would still not be validation.
Game lines, F5, NRFI, outs, hits allowed, earned runs, walks, runs and RBI: NO_DATA against DraftKings.
