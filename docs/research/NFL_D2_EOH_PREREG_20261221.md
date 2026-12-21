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

## Forward test
- **Games:** every 2026 REG Week 16-18 game and every 2027 REG Week 1-8 game. `eoh_challenger.py` forecasts
  all of a week's unplayed games from the schedule, with or without a DraftKings line. A game with no forecast
  before kickoff is listed as missed, with the reason. One run covers both engines from the same board, warehouse capture,
  freeze, sims and seed. If a game has several runs, the first counts. No forecast is made after kickoff.
- **Order rule:** forecasts are frozen before results; the output file is never overwritten. The file's
  sha256 is published before kickoff. Boards and prices stay private.
- **Decision point:** once, after the last game above. Fewer than 100 graded games = no decision.
- **Primary metric:** absolute error of the projected total against the final total, challenger minus frozen,
  paired by game, with a 95% CI clustered by week.
- **Secondary:** mean signed total error; margin absolute error; Brier of P(over) and P(home cover) at the
  captured DraftKings line, pushes excluded, with the DK no-vig price on the same rows.

## Pass and fail
- **Pass:** the primary difference is 0 or lower, its CI upper bound is below +0.25 points, and neither Brier
  score is worse than frozen D2 by more than 0.002.
- **Fail:** anything else. The candidate is retired as registered.
- A pass repairs the simulator. It is **not** an edge claim. Promotion also needs the owner's sign-off, and
  the spread/total scaling test (`NFL_D2_SPREAD_SCALING_PREREG_20261213.md`) must be finished or restarted,
  because it compares against frozen D2.
