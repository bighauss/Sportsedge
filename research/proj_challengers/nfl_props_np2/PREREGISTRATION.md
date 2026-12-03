# NP2 — NFL prop over/under distribution fitted on prop-eligible players (PRE-REGISTRATION)

Written and pushed Dec 2 2026 (CT) before any NP2 number exists. PAPER / 0u / NON_COUNTED. New files only;
`models/nfl/props_p1/` is imported read-only and not edited.

## Problem being addressed
Locked P1 audit finding A5 (slice 2): at DraftKings lines, P1 mean P(over) was 0.20 / 0.19 / 0.12 for
receiving yards / receptions / rushing yards, against actual over rates of 0.48 / 0.45 / 0.44. P1's actual/projection
ratio list is fitted on every player-game, including low-usage players with many zeros.

## Model (fixed before results)
- Mean: locked P1 projection exactly as in slice 2 (HL=8, K=1 set at runtime on the imported module; prior games only).
- Prop-eligible, decided PRE-GAME from P1's own projected usage (never from the game's realized stats):
  receiving_yards and receptions: projected targets >= 3.0; rushing_yards: projected carries >= 5.0;
  passing_yards: position QB and projected attempts >= 20.0. All need P1 n_games >= 3.
- Distribution: empirical actual/mean ratio list per stat, fitted on TRAIN seasons 2023-2024 eligible player-games only.
  P(over L) = share of ratios > L / mean (same function as NP1 `p_over`).
- Comparator: locked P1 with its slice-2 ratio list (all player-games, realized-attempts QB rule), unchanged.

## Test A — historical calibration (TEST 2025-2026 eligible player-games, no market data)
One pseudo-line per player-game: L = floor(P1 mean) + 0.5. Metrics per stat: log loss and Brier of NP2 vs P1,
mean P(over) vs realized over rate, calibration slope. Week-block bootstrap (2,000 reps, seed 20261203) of the log-loss
difference NP2 - P1.

## Test B — DraftKings closing pairs (PropLine Sep 18-29 2026, same pairing and name join as NP1 v-final)
All matched pairs (DK listing a player is itself a market eligibility signal); eligible subset reported too.
Metrics: log loss NP2 vs P1 vs DK no-vig; mean P(over) vs realized; flat 1u paper bets where model - DK >= 0.03.

## Criteria
- FIX VALIDATED (distribution) if ALL hold: Test A NP2 - P1 log-loss CI entirely < 0 for each stat; Test A
  |mean P(over) - realized| <= 0.05 for each stat; Test B pooled NP2 - P1 log-loss CI entirely < 0.
- EDGE vs DK only if Test B NP2 - DK log-loss CI entirely < 0 AND n_bets >= 100 with ROI CI lower bound > 0.
  Expected to fail (two weeks of lines); reported either way. Nulls are reported as nulls.
