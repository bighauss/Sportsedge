# Result: cfb_drive_sim_v1 on the 2025-2026 holdout. PAPER / 0u, not validated, no edge claimed

FBS against FBS, regular season, 1,537 games, 4,000 draws, one run under `PREREG.md`
(numbers: `holdout_report.json`). Differences are model minus baseline, 95% week-block interval.

| Rule | Model | Baseline | Difference | Verdict |
|---|---|---|---|---|
| 1 margin MAE vs screen ridge | 12.44 | 13.68 | -1.24 [-1.64, -0.84] | pass |
| 2 total MAE vs screen ridge | 12.56 | 12.67 | -0.11 [-0.22, 0.00] | pass |
| 3 win log loss vs screen ridge | 0.539 | 0.591 | -0.052 [-0.068, -0.036] | pass |
| 4 central 80% coverage | margin 0.801, total 0.788 | 0.77 to 0.83 | | pass |
| 5 overtime rate | 4.2% | 5.0% seen | -0.8 points | pass |
| 6 alternate-line log loss vs frozen curve | margin 0.3972, total 0.4750 | 0.3973, 0.4765 | -0.0001 [-0.0008, 0.0006]; -0.0015 [-0.0026, -0.0004] | pass |

What the passes do not say:
- **DraftKings' close is better.** 2025: margin MAE 12.32 against 11.87, +0.46 [0.22, 0.75], n=715; total
  12.41 against 12.30, +0.10 [-0.14, 0.31], n=713; win log loss 0.544 against 0.536, +0.008 [-0.010, 0.026],
  n=693. Against the spread the model's side was right 50.2% of 703 games, on totals 50.8% of 713. 2026
  regular-season lines carry no book name, so there is no 2026 DraftKings comparison.
- **Most of the margin gain is the ratings, not the simulation.** Against the same points ridge with a
  tuned memory, margin is level (-0.03 [-0.16, 0.12]); totals are better (-0.29 [-0.46, -0.11]).
- The simulation's own contribution is the shape: periods, ties, overtime and total tails from one set of draws.
  First-half margin beats screen by 0.52 [0.33, 0.71]; quarter totals are level with a fixed share.
- Small leftovers: second-quarter points 0.6 high, fourth-quarter points 0.45 low, first-half margin a little wide.

An earlier start of the holdout command ended in a time limit and a second one stopped on an empty 2026
DraftKings table; neither printed or saved a score, and no constant was changed between them and this run.

# Result: player workloads (`PREREG_players.md`), same 2025-2026 games

One run, 1,000 draws a game (`player_holdout_report.json`). MAE against the player's own trailing mean:

| Stat | n | Model | Trailing mean | Difference | 80% coverage |
|---|---|---|---|---|---|
| Passing attempts | 2,956 | 6.61 | 8.67 | [-2.26, -1.85] | 0.834 |
| Passing yards | 2,956 | 62.8 | 74.0 | [-13.0, -9.4] | 0.825 |
| Rushing yards, non-QB | 6,844 | 27.0 | 30.9 | [-4.8, -3.2] | 0.806 |
| Receptions | 14,525 | 1.43 | 1.49 | [-0.08, -0.04] | 0.843 |
| Receiving yards | 11,606 | 24.2 | 26.5 | [-2.8, -1.8] | 0.802 |
| Anytime TD log loss, everyone listed | 46,924 | 0.360 | 0.460 | [-0.12, -0.08] | |

All four rules pass. Anytime, 2+ and first-touchdown odds sit close to what happened in every bucket when
everyone listed is counted (for example 34.3% said, 33.7% seen, n=3,486). Quarterback rushing yards and
interceptions do not clearly beat the trailing mean.

Limits:
- **Players who did play are projected low**: about 9 rushing or receiving yards and half a catch. The model
  has no inactive list, so it spreads work over everyone recently used; a player with no box row is not scored.
- The trailing mean is a weak rival. The only DraftKings player prices on disk are one-sided and cover five
  scored games of December 2026: anytime TD log loss 0.673 model, 0.625 price (n=83); yardage and volume
  milestones 0.665 and 0.669 (n=187). Prices include the margin. That is too little to judge either way.
- The starter's identity is given to both sides. Without a named starter the last game's leading passer is used.
- Not modelled, so the board says NO_MODEL: longest reception/rush/completion, kicker by name, tackles, sacks.

# Bowls (small sample, `bowl_report.json`)

2021-2025, FBS against FBS, 214 games; tables refitted on the seasons before each year, but the constants
were chosen on 2022-2024, bowls included. Margin MAE 12.95 against 12.93 for the screen ridge
([-0.58, 0.64]): **no gain in bowls**. Total 14.33 against 14.25; average total 54.0 against 53.6 seen. 80%
coverage 0.80 margin, 0.75 total (a little narrow). DraftKings' close: margin 11.26 against the model's
11.84 (n=115), total 13.37 against 13.71 (n=101). No opt-out or transfer-portal input exists here.

# Combinations on the shared draws (`joint_report.json`, reported only)

2025-2026 regular season, log loss of the joint chance against multiplying the two single chances:

| Pair | n | Seen | Joint draws | Multiplied | Log-loss difference |
|---|---|---|---|---|---|
| 1H over + game over | 1,537 | 34.3% | 36.0% | 23.1% | [-0.045, -0.019] |
| Home leads at half + wins | 1,537 | 45.7% | 46.8% | 36.7% | [-0.036, -0.007] |
| QB pass yards over + top receiver over | 3,060 | 37.6% | 31.6% | 24.5% | [-0.039, -0.026] |
| Lead back over + team wins | 3,060 | 33.6% | 26.5% | 24.5% | [-0.011, -0.008] |
| QB pass yards over + game over | 3,060 | 29.8% | 30.0% | 24.2% | [-0.015, -0.001] |
| Favourite covers + over | 1,537 | 24.8% | 24.8% | 23.5% | [-0.006, -0.001] |
| QB over + team wins; home over + away over; home wins + over | | | | | no difference |

The receiver and back pairs are still low, partly because those players are scored only when they played.
Board check: 1,926 captured DraftKings rows of FBS games priced through `price_board`; 90 had no model for
the player and 191 had no usable price.

# Input ablations and v2 (`ablation_report.json`, `holdout_report_v2.json`)

- Line and sacks: margin MAE +0.004 [-0.006, 0.013] on 2021-2024. No help, dropped.
- Signed talent (last four recruiting classes): -0.26 [-0.48, -0.10] on 2021-2024 (n=3,136) and -0.21
  [-0.41, -0.04] on 2025-2026 (n=1,603, all games). Kept. An extra check that was not in the prereg used only
  classes at least one or two years old and gave the same size.
- v2 (v1 plus that input) on the 1,537 holdout games: margin MAE 12.26 against v1's 12.44, -0.18 [-0.36, -0.02];
  total level, -0.01 [-0.05, 0.02]. **DraftKings' close is still better**: +0.34 [0.15, 0.53] on margin (n=715).
  This was a third look at those games. v2 stands or falls on the 2027 forward test in `PREREG_v2.md`.

Data caution: the play-by-play EPA column comes from cfbfastR's own model, whose training seasons are not
stated here, so that one input may carry a trace of later seasons. Points and drive results do not.

## Board runner (Dec 26 2026)
`adapter.py` lets `tools/run_sim_board.py` run this simulator on upcoming games, research lane only, weight 0 in any official
number. `inputs.py` cuts the downloaded files to a date and refuses missing, changed, stale or later-dated ones by name;
`results.py` writes the results file `forecast_grade.py` reads (origin ESPN, one source, so rows stay HELD until a second origin
agrees). v1 is `cfb_drive_sim`; v2 is `cfb_drive_sim_v2` and never stands in for v1 or the other way round. Players need a
`lineups.json` that names the starting quarterback. Replays of Dec 5 and Dec 15 2026 with inputs cut to that morning gave the same
pregame ratings as the holdout run (largest difference 4e-15). They check the plumbing; they are not a new score.
