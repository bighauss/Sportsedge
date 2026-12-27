# CBB possession simulator (challenger). PAPER / 0u, unvalidated

A possession-by-possession Monte Carlo of men's college basketball games with player lines tied to the team
in every draw. It is wired to the research board runner only (below), never to the card or an official runner,
and changes no frozen file. Rules: `PREREG.md`.
Results: `RESULTS.md`. Data: `SOURCES.md`.

| File | What it does |
|---|---|
| `extract.py` | play-by-play to possessions and chances (shots by type, turnovers, rebounds, fouls, bonus state, clock) |
| `ratings.py` | point-in-time opponent-adjusted ridge, one per rate, with last season as the prior |
| `build.py` | season files to games, pregame rates and player rows (about 2 to 10 minutes) |
| `fit_constants.py` | league constants and time x margin tables from play-by-play |
| `sim.py` | the vectorised simulator |
| `matchup.py` | ratings to simulator inputs; draws to `sportsedge.sim.JointDraws` |
| `calibrate.py` | scoring anchor and game-level variance, fitted on 2022-2025; writes `params.json` |
| `players.py`, `run_players.py` | minutes, usage and joint box lines; fit (`players_params.json`) and score |
| `evaluate_game.py`, `score.py` | holdout read against the plain ratings baseline and DraftKings |
| `ablate_game.py` | four factors, shot location, fouls and rest |
| `dk.py`, `board.py` | private DraftKings rows joined to games, priced through `price_board`, and same-game joints |
| `adapter.py`, `cbb_refresh.py` | upcoming games for `tools/run_sim_board.py`; the daily input directory it reads |
| `cbb_results.py`, `cbb_replay.py` | scores and boxes to a results file for `forecast_grade.py`; one past date end to end |

```
python build.py --data DIR
python calibrate.py --data DIR --out params.json
python run_players.py fit --data DIR --params params.json --out players_params.json --sample 250
python evaluate_game.py --data DIR --params params.json --seasons 2026 --draws 1000 --out holdout_2026.json
python run_players.py score --data DIR --params params.json --players players_params.json --seasons 2026 --draws 500 --out players_2026.json
python ablate_game.py --data DIR --params params.json --seasons 2026 --out ablation_2026.json
python dk.py HARVEST.jsonl.gz DIR
python board.py --data DIR --params params.json --players players_params.json --dk DIR/dk_rows_PRIVATE.parquet --rows PRIVATE.parquet --out board_2027.json
```

## A daily board (research lane)
`adapter.py` needs its line in `sportsedge/sim/engines.py`: `"cbb_possession": "research.cbb_possession_sim.adapter:ENGINE",`
```
python cbb_refresh.py --raw DIR --out INPUTS --season 2027
OPENBLAS_NUM_THREADS=1 python ../../tools/run_sim_board.py --sport CBB --engine cbb_possession --inputs INPUTS --board board.csv --book DraftKings --log PRIVATE/log.sqlite3 --out PRIVATE/run
python cbb_results.py --raw DIR --log PRIVATE/log.sqlite3 --out PRIVATE/results_espn.json --season 2027 --captured-utc WHEN_DIR_WAS_DOWNLOADED
```
On a busy machine the ratings take minutes instead of 7 seconds without `OPENBLAS_NUM_THREADS=1`.
Download the season's four files again first (`SOURCES.md`); nothing here downloads. The adapter refuses results that
stop before the last finished day. `INPUTS/active.csv` may say who is IN or OUT. A game not yet in the schedule file
is refused unless the caller states `neutral`. Only players in their team's latest box score are simulated.
The results are one origin (ESPN), so rows stay HELD until a second origin agrees.

## What a draw contains
- Possessions with clock use that depends on time, margin and whether the other team just scored; turnovers;
  rim, other two and three attempts; and-ones; offensive rebounds; the one-and-one from the 7th team foul of a
  half and two shots from the 10th (overtime carries on the count); late deliberate fouls; as many overtimes as needed.
- Game-level variance: shared pace, shared shooting, the edge over the rating (larger early in the season and in
  mismatches), shared whistle, and a lean back toward the expected margin.
- `POINTS` for FG, REG, 1H and 2H. 2H includes overtime, as DraftKings settles it.
- Player `POINTS`, `REBOUNDS`, `ASSISTS`, `3PM`. Players plus `OTHER_HOME` / `OTHER_AWAY` equal the team's points in every draw.

## Not modelled
Injuries and lineup news (a caller can pass who is active), steals, blocks, player turnovers, first-half player
lines, first basket. No market line or price is an input.
