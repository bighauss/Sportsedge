# PRE-REGISTRATION — NP1: NFL player-prop projection challenger (new files only) + locked P1 audit

Committed and pushed BEFORE any result was computed (Dec 3, 2026 CT). PAPER / 0u / NON_COUNTED.
The locked `models/nfl/props_p1/props_model.py` is NOT edited; it is imported read-only as the comparator.

## Data
`nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv` (nflverse, CC-BY 4.0, already in repo). Regular and
post season player-weeks with any of receptions/carries/attempts recorded. Walk-forward by (season, week): week w is
projected only from weeks strictly before w.

## NP1 model (constants fixed a priori)
Targets: receiving_yards, receptions, rushing_yards, passing_yards.
- Opportunity (targets / carries / attempts): EWMA over the player's last 16 games, half-life 4 games, shrunk to the
  position mean with 2 pseudo-games.
- Efficiency (yards per target, receptions per target, yards per carry, yards per attempt): player's cumulative prior
  ratio shrunk to the position's league ratio with pseudo-opportunities 40 targets / 60 carries / 150 attempts.
- Opponent factor: opponent's prior-games yards (or receptions) allowed per game to that position, current+previous
  season, shrunk to league with 6 games, divided by league; applied with exponent 0.5.
- Mean = opportunity x efficiency x opponent factor.
- Distribution for line probabilities: empirical ratio actual/mean per stat, fitted ONLY on 2023-2024 NP1 projections.

## Comparators
- L-P1: the locked P1 model as documented (HL=8, K=1, per its docstring "tuned on 2024"), with the same empirical
  ratio distribution method fitted on 2023-2024 L-P1 projections.
- Evaluation population (both): player-games with >= 3 prior games (QBs: >= 15 attempts in the game for passing_yards),
  exactly as in `props_p1/backtest_2025_2026.json`.

## Projection test (TEST = 2025 and 2026 seasons)
MAE per stat; day-block = week-block bootstrap (2,000 reps, seed 20261203) of MAE(NP1) - MAE(L-P1).
PASS per stat if the CI is entirely below 0 in the pooled test AND point estimate < 0 in both seasons.

## Market sanity test (DraftKings closes, Sep 18-29 2026)
PropLine 14-day props (CC BY 4.0; raw data not committed). DK rows only, close pair (over+under, same line, quote
timestamp < commence). Markets: player_reception_yds, player_receptions, player_rush_yds, player_pass_yds.
Player join: exact normalized name + team appearing in that week's nflverse rows; else UNMATCHED. Player with no row
that week -> VOID. Metrics: log loss NP1 vs L-P1 vs DK no-vig; flat 1u bets where model - DK >= 0.03.
PASS only if NP1 log loss < DK no-vig with bootstrap CI below 0 AND n_bets >= 100 with ROI CI lower bound > 0.
Expected to be underpowered (about two weeks); reported either way.
