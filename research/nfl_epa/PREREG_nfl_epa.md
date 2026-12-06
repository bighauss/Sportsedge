# PREREG: E1, an opponent-adjusted EPA team rating (a free stand-in for DVOA)

Status: **PAPER / 0u**. Research only. E1 is a successor candidate for the L1 GAME family. It does not replace the frozen `sportsedge_v5.py`, and it does not replace L1.
Authority: owner go on 2026-12-06 ("Everything has my go ahead"), after a proposal for a free DVOA stand-in. That go covers the build and the backtest spec only. **Adoption** still requires the out-of-sample test below.

## Data (free; no login)
- nflverse play-by-play `play_by_play_{2017..2026}.parquet`, from the GitHub release `nflverse-data/pbp`. SHA-256 values are recorded in `results/inputs_sha256.txt`.
- nflverse `games.csv`, used for the schedule, results, and closing lines in DEV only. Those lines are **NFLVERSE_NOT_DRAFTKINGS**.
- FTN charting through nflverse was confirmed downloadable, but **E1 does not use it**. Its license terms are UNCONFIRMED here and must be checked before any use.

## Model (frozen before DEV was run)
- Plays: pass and run plays with non-missing EPA. Each team-game is reduced to its mean EPA/play, weighted by its play count.
- Ratings: `off_epa = mu + O_t + D_o`, fitted by weighted ridge (λ·60 plays of shrinkage).
  - Current-season games get weight 1. Prior-season games get weight `w_prev`.
  - **Point in time:** only games dated strictly before the predicted game's date are used.
- Margin: `HFA·1[not neutral] + b·(net_home − net_away)`, where `net = O − D`.
- Total: `a + c·(O_h + D_a + O_a + D_h)`.
- TRAIN covers 2018–2022, weeks 3 and later, walk-forward. The grid is λ ∈ {5, 10, 20, 40} and w_prev ∈ {0, .25, .5}, chosen by margin MSE. The selected values were λ = 10 and w_prev = 0.25, both interior to the grid.
- Fitted parameters are in `results/params_e1_20261206.json`. They must not be refitted or edited.

## DEV (2023–2025; descriptive, run after this file and the params were committed)
- Reported: E1 RMSE for margin and total, against the nflverse closing line and against the frozen L1 GAME ridge on the same games.
- Also reported: lean-side ATS and O/U hit rates. These are descriptive only.
- **A DEV result cannot adopt E1.**

## Forward test (the only route to adoption)
- **Rows:** DK game lines (spread, total, moneyline) taken from pre-kickoff rendered-page captures that have receipts.
  - The prediction file must be committed before kickoff. Its commit time is the gate.
- **Probability:** `p = Φ((m + home_line)/sd_margin)` for the spread and `Φ((t − line)/sd_total)` for the total. Moneyline is `Φ(m/sd_margin)`.
- **Statistic:** Brier(E1) − Brier(DK no-vig, power de-vig), and separately Brier(E1) − Brier(L1 GAME), on identical rows.
  - Inference uses a game-clustered bootstrap: 2,000 reps, seed 20261206.
- **k = 3 families** (spread, total, ML), so α = 0.05/3 per family.
  - Adoption needs E1 to beat **both** the DK no-vig price and L1 GAME on the same family.
- **Stopping rule:** 300 rows per family, or after week 18 of the 2026 season, whichever comes first.
  - With so few weeks left, the 2026 sample will likely be **underpowered**. Report that honestly rather than extending the test.
- Never backfill: a game without a pre-kickoff capture is NO_CAPTURE.
- If E1 fails, it stays retired.
