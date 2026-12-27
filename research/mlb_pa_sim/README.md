# MLB plate-appearance simulator (challenger)

PAPER / 0u, NON_COUNTED. Research board runner only: nothing here reaches an official card or changes the native model. Statcast and Stats API data are for
personal, non-commercial use (see SOURCES.md).

| file | job |
|---|---|
| `etl.py` | season files -> one row per plate appearance, runner moves, runs charged to pitchers |
| `pitches.py` | pitch-level Statcast sums per player and day; own pitch-quality score (trees fitted on the season before) |
| `frame.py`, `rates.py` | point-in-time outcome rates: batter, pitcher, platoon, park, umpire, catcher, defence, home, times through |
| `quality.py` | trailing Statcast features added on top of the rates by a ridge multinomial |
| `usage.py`, `fit.py` | starter pitch counts, reliever pool and rest; move tables, removal hazards, day-to-day spread |
| `sim.py` | vectorised game simulation -> `JointDraws` (`joint_draws`), players reconcile to team runs and hits in every draw |
| `forecast.py` | walks the calendar and builds one input per game; `posted=` takes lineups of a game not yet played |
| `baselines.py`, `score.py`, `run.py`, `ablate.py`, `dk_check.py` | evaluation |

| `state.py` | one saved state per day (55 s to build), valid for games on the next day only |
| `adapter.py` | `ENGINE` for `tools/run_sim_board.py`; refuses missing, stale or future-dated inputs by name |
| `day_files.py` | results file for `forecast_grade.py` (one origin, so rows stay HELD until a second agrees); replay inputs |

Columns: HOME / AWAY `POINTS` for FG, REG, F5, 1IN; `HITS TOTAL_BASES HOME_RUNS RBI RUNS WALKS` per starting batter;
`PITCHER_K PITCHER_OUTS PITCHER_HITS PITCHER_ER PITCHER_BB` per starter. `AWAY_SUBS` / `HOME_SUBS` hold everyone who came off the bench.
Not simulated, so `NO_MODEL`: stolen bases per player, singles / doubles / triples as their own market, reliever lines, first-pitch
or first-scorer markets, weather and roof effects.

Rebuild: `etl.py`, then `pitches.py`, then `run.py --season Y` (2022 or later). Numbers: RESULTS.md. Rules: PREREGISTRATION.md.
