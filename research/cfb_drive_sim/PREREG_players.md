# Prereg: CFB player workloads inside cfb_drive_sim_v1. PAPER / 0u

Written before any 2025 or 2026 player projection was made or scored.

- **Model.** `players.py`: team splits and league rates fitted on 2021-2024 box scores, constants in
  `players.TUNED` chosen on a 450-game sample of 2023-2024, shares from the same team's earlier games.
  Simulated games come from the frozen `cfb_drive_sim_v1` tables; 1,000 draws a game.
- **Holdout.** 2025 and 2026 regular season, FBS against FBS, scored once.
- **Baseline.** The player's own trailing mean for that team this season (last season before his first game).
  Touchdowns: a Poisson chance from that mean, held between 0.02 and 0.95.
- **Rows.** Volume and yards: listed players with a box row and a trailing mean of at least 3 carries, 20
  rushing yards, 1.5 catches or 20 receiving yards; quarterback stats for the team's leading passer (both
  sides are told who that was, as a named-starter input would). Touchdowns: everyone listed.
- **Pass rules** (week-block bootstrap, 95%): (1) MAE below the trailing mean, interval below 0, for passing
  attempts, passing yards, rushing yards, receptions and receiving yards; (2) 80% coverage of those five
  between 0.75 and 0.85; (3) anytime-touchdown log loss below the baseline, interval below 0; (4) players
  plus OTHER plus D/ST equal the team in every draw (tested in code).
- **Reported only.** Completions, passing TDs, interceptions, carries, quarterback rushing, 2+ and first
  touchdown, and the few captured DraftKings player prices of December 2026 (six games: far too few to judge).
