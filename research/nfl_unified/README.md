# U2: one unified NFL game draw. PAPER / 0u, research challenger, not wired in

`game.Week(data, date, season).simulate(game, n, seed)` returns a `sportsedge.sim.JointDraws` in which every column
comes from the same simulated game: team points (FG, REG, 1H, 2H with overtime, 1Q-4Q without), quarterback, rushing,
receiving, touchdown (any, first, last, team first, by half), longest play, kicking, sacks, tackles + assists and
interceptions. Named players plus `HOME_OTHER` / `HOME_QB2` / `HOME_DEF_OTHER` equal the team in every draw
(`game.reconcile`). `PLAYED` = 0 marks a draw in which a player sits out, which the board pricer voids.

How it works: `engine.py` replays whole past drives that began with a similar clock and score; `anchor.py` sets the
mean points from the frozen R2 projection; `volume.py` tilts drives toward each team's and starter's pass/run mix,
efficiency and pace without moving touchdown, field goal and punt shares; `players.py` and `defense.py` hand out the
simulated snaps. The designated starter owns the whole quarterback pool until a drawn exit.

    python research/nfl_unified/build_cache.py --data NFLVERSE_DIR --out CACHE
    python -m research.nfl_unified.run_eval --data NFLVERSE_DIR --cache CACHE --first 2025 --last 2026 --sims 4000 --tag _hold --out ROWS
    python -m research.nfl_unified.score_holdout ...      # holdout_report.json
    python -m research.nfl_unified.score_dk ...           # private DraftKings rows, never committed
    python -m research.nfl_unified.build_context ... ; python -m research.nfl_unified.ablate_inputs ... ; ablate_defense ...

## Result (PREREG.md, scored once: 2025 plus 2026 Weeks 1-16; 497 games, two of the 499 had no play-by-play yet)
- Player markets against the naive baseline: 22 of 26 pass. Fail: passing TDs, interceptions thrown, field goals made,
  defensive interceptions.
- Overtime 7.0% simulated, 5.8% real. Quarter shares .198/.304/.209/.282 against .196/.302/.210/.285.
- Margin CRPS 7.22 against 7.82 for the pooled distribution; total 7.71 against 7.92. Second-half margin and total,
  1Q, 3Q margin and 4Q do not clear it.
- **Worse than the consensus line**: margin error 10.13 against 9.54, total 10.88 against 10.38 (consensus, not DraftKings).
  The margin stretch fitted on 2019-2024 (1.195) did not carry over: raw R2 had 10.04.
- **DraftKings, 2026 Weeks 12-16: no market passes.** Full-game player over/unders, n 1,971 in 46 games: log loss
  +0.024 [+0.006, +0.044] worse. Anytime TD n 295: +0.012 [-0.006, +0.029]. Main game lines n 167: +0.089 [+0.039, +0.143] worse.
- Same-game pairs: 5 of 12 pass both tests. The draw understates how strongly quarterback yards go with his team's
  points (.28 against .42) and with the other quarterback's yards (.04 against .15).
- Inputs: team tendencies earn their place (removing them costs .023 log loss on pass attempts, .038 on rush attempts).
  CPOE, team pressure rates, fourth-down and tempo rates add nothing in either period (0 of 28 tests survive) and are
  out. Snap-weighted pressure rate does help split a team's sacks among its defenders (loss per sack 2.560 to 2.495).

## Limits
- The starter comes from the schedule file, which for past games is the man who started: mild hindsight. The R2 anchor
  uses the same field for its quarterback-change term, as R2's own backtest does.
- No weather for the game being projected. Rosters are the week's file, without game-day inactives.
- Tackles follow nflverse's revised scoring, which can differ from the official box score by one.
- Sacks are stored as `HALF_SACKS`; price them with `pricing.board`. Quarter lines (0.25, 0.75) price and settle as
  plain lines that cannot push.
- Not modelled: solo tackles, 1H receptions and attempts for defenders and kickers, tackles for loss, exact drive props.

## On the board runner (research lane only)
`adapter.py` exposes ENGINE for `tools/run_sim_board.py`. Nothing here downloads; regular-season weeks only.
1. Refresh the nflverse files and run `build_cache.py`, then `build_inputs.py` for the week. It cuts out every later
   game, result and price. Write `slate.json` (starting quarterbacks, who is out) or use `--slate-from-schedule`.
2. `python tools/run_sim_board.py --sport NFL --engine nfl_unified --inputs DIR --board ... --props ... --starts ...`
3. After the games, `build_results.py` writes the NFLVERSE results file for `forecast_grade.py`. It is one origin, so
   rows stay HELD until a second origin agrees. First-half player props have no settlement rule and stay HELD.

A man the board spells two ways gets two ids: his rows price and grade the same, but the log counts them as two players.
