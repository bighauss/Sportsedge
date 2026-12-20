# Review: "SportsEdge-NFL-Offline" bundle (Dec 20 2026). PAPER / 0u

Bundle sha256 `ba63b506a406dcde53642658cedc63b83b8c68e0893805cb4e4b2ebe62df7635` (29 files; kept in the owner's private store, not committed). Built from main `2b11b1d1` plus parts of draft PRs 780, 794, 797, 798 and 801.

## Reproduced
- `verify.py`: 124 tests ran, 122 passed, 2 skipped (they need a local pbp file). Matches the bundle's claim.
- `nfl_offline.py --demo` fingerprint `4ff93a6d…6e630d` matches the bundle's README. The demo uses synthetic data only.
- Safety:
  - No credentials or price data are included.
  - The only network call is `research/nfl_warehouse/warehouse.py`, unchanged from main and not reached by the launcher (the launcher installs an audit hook that refuses sockets).
  - `dispatch.py` runs local `git rev-parse` only. Nothing pushes.

## What it changes
- **New:** a bridge (`models/nfl/bridge_engine.py`, `sportsedge/runit/dispatch.py`) that prices DK game lines with the D2 drive simulator (25,000 sims per game) and props with U1. Both models are already on main. `drive_sim.py`, `params.json`, `usage_props.py` and `warehouse.py` are byte-identical to main.
- **Settlement fixes** (`sportsedge/grading/settlement.py`, +38 lines):
  - Anytime/2+/3+ TD now counts fumble-recovery and defensive TDs. A 2+/3+ grade that depends on double-counting one fumble-return TD is UNGRADED.
  - A tied full-game CBB/CFB final is UNGRADED as a data error.
  - Adds stat maps for completions, INTs, pass+rush yards, rush TDs and rec TDs.
  - The real 2026 nflverse `stats_player_week` file has every column these need (`fumble_recovery_tds`, `def_tds`, `passing_interceptions`).

## Model evidence (the bundle adds none; numbers below are from main and this branch)
| 2025–26 REG holdout | D2 (recalibrated Dec 13, 464 games) | R2, the runner's current engine (470 games, walk-forward) |
|---|---|---|
| Home-win log loss | 0.6452 | **0.6351** |
| Margin MAE | 10.19 | **10.05** |
| ATS vs nflverse closing spread (Brier; coin flip 0.2500) | 0.2644 (pre-recal edge audit, 300 sims) | 0.2636 |

- Neither engine beats the closing spread.
- In D2's own edge audit, rows with model-vs-close "edge" above 15% covered 43% (n = 63), and its 0.7–0.8 bucket won 23% (n = 22).
- More simulations reduce Monte Carlo noise only; they do not fix calibration.

## Verdict
- Do not switch the NFL game-line engine to the D2 bridge: on these numbers it is not better than R2.
- The settlement fixes are worth landing, through their source draft PR rather than by copying the bundle (CLAUDE.md §3/§7).
- The bundle's own open items still stand: real-data validation, the Q4/OT settlement rule, and dispatcher migration.
