# NFL D2-EOH: end the half on an end-of-half drive (preregistered, PAPER / 0u)

Registered 2026-12-21, before any forward result. Status: **experimental, not promoted.** The owner approved
it on 2026-12-21 as a separate version. Frozen D2 (`drive_sim.py`, `params.json`) stays unchanged through Week 18.

## Defect
An `EOH` drive means the half ended. Frozen D2 subtracts that drive's sampled time and keeps playing if any
clock is left, so a simulated half can hold extra possessions (found in PR #774).

## Candidate (one, fixed now)
`research/nfl_drive_sim/eoh_challenger.py`: an `EOH` drive uses all the time left, in regulation and overtime.
Nothing else changes. `params.json` was fitted with the defect in place and is **not** refitted, so the
candidate may score too few points. A refit would be a new candidate with its own plan.

## Second candidate, D2-EOH-CLOCK (added 2026-12-21, before any forward game)
After the plan above was committed, both engines were run on 495 finished 2025-26 games (600 sims). This is
descriptive and is not part of the test:

| | Mean signed total error | Total absolute error | Margin absolute error |
|---|---|---|---|
| Frozen D2 | -1.59 | 10.81 | 10.14 |
| D2-EOH | -2.42 | 10.90 | 10.20 |

D2-EOH was worse on totals by 0.088 points (95% CI 0.004 to 0.172), as the stale-fit warning above expected.
Its rules are **not** changed. D2-EOH-CLOCK is the same fix with `clock_scale` refitted by the original
method: zero mean total bias on 2021-2024 games only (1,087 games, 300 sims).

| clock_scale | 1.065 | 1.045 | 1.025 |
|---|---|---|---|
| Training total bias | -0.919 | -0.129 | +0.696 |

Interpolated to zero: **1.042**, fixed. No 2025-26 game and no betting line was used to choose it. It runs on the same
games and inputs, with the same pass rule, except its primary CI is 97.5% because it is a second try. If both
pass, only D2-EOH-CLOCK goes forward. Both results are reported either way.

Checked once, after 1.042 was fixed, on the same 495 finished games: signed total error -1.49, total absolute
error 10.84, margin 10.14. The difference from frozen D2 is +0.028 (95% CI -0.017 to 0.078): no better, no worse.

## Forward test
- **Games:** every 2026 REG Week 16-18 game and every 2027 REG Week 1-8 game. `eoh_challenger.py` forecasts
  all of a week's unplayed games from the schedule, with or without a DraftKings line. A game with no forecast
  before kickoff is listed as missed, with the reason. One run covers both engines from the same board, warehouse capture,
  freeze, sims and seed. If a game has several runs, the first counts. No forecast is made after kickoff.
- **Order rule:** forecasts are frozen before results; the output file is never overwritten. The file's
  sha256 is published before kickoff. Boards and prices stay private.
- **Fixed run settings:** seed 20261213 and 20,000 simulations, not options. The output records its creation time and the
  hash of every warehouse file used. Only games that kick off after the real clock are forecast, so a run cannot be
  backdated. It counts only if its sha256 was posted on #687 before the kickoff.
- **Comparator:** frozen D2 as it is today, for the whole test, even if production D2 changes later: `drive_sim.py`
  sha256 `8056a6e27362d6099b4c3246f29ba2f1fa9849089b10e0eb1114e6004cfd46e4`, `params.json` sha256
  `ef69f5cb4b19b11db56a59cfe71853d0be928a442af7921e0b458e9b39de51e9`.
- **Coverage:** the denominator is every scheduled game that was played. If fewer than 90% have a counted forecast,
  the result is a **fail**, not "no decision".
- **Decision point:** once, after the last game above.
- **Primary metric:** absolute error of the projected total against the final total, challenger minus frozen,
  paired by game, with a 95% CI clustered by week:
  percentile bootstrap, whole weeks drawn with replacement, 10,000 draws, `random.Random(20261221)`. There are only
  about 11 weeks, so this CI is approximate and may be too narrow.
- **Secondary:** mean signed total error; margin absolute error; Brier of P(over) and P(home cover) at the
  captured DraftKings line, pushes excluded, with the DK no-vig price on the same rows.

## Pass and fail
- **Pass:** the primary difference is 0 or lower, its CI upper bound is below +0.25 points, and neither Brier
  score is worse than frozen D2 by more than 0.002.
- **Fail:** anything else. The candidate is retired as registered.
- A pass repairs the simulator. It is **not** an edge claim. Promotion also needs the owner's sign-off, and
  the spread/total scaling test (`NFL_D2_SPREAD_SCALING_PREREG_20261213.md`) must be finished or restarted,
  because it compares against frozen D2.
