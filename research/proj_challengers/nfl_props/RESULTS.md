# NP1 — NFL player-prop projection challenger vs locked P1 and vs DraftKings (PAPER / 0u / NON_COUNTED)

Pre-registered in c332f75. New files only; `models/nfl/props_p1/` is imported read-only and never edited (the
documented tuned HL=8, K=1 are set at runtime on the imported module). Data: nflverse weekly stats 2023-2026 (repo
CSV), PropLine DK NFL props Sep 18-29 2026 (CC BY 4.0, raw not committed), nflverse players.csv for full names
(CC BY 4.0, local only). Aggregates: `np1_results.json`.

## Verdict: REJECT on all 4 stats. Locked P1 is the better projector. Both lose badly to DK as probability models.
| stat | pooled test n | MAE NP1 | MAE P1 | NP1 - P1 (95% CI) |
|---|---|---|---|---|
| receiving yards | 29,060 | 4.902 | 4.814 | +0.088 [+0.061, +0.116] |
| receptions | 29,060 | 0.374 | 0.367 | +0.007 [+0.005, +0.009] |
| rushing yards | 29,060 | 2.378 | 2.323 | +0.054 [+0.034, +0.076] |
| passing yards (QB >= 15 att) | 865 | 60.21 | 60.44 | -0.23 [-1.12, +0.68] (not significant) |

DK sanity test (894 matched closing pairs; 69 unmatched/void, 75 no projection):
| | log loss | Brier | log loss minus DK (95% CI) | flat bets at edge >= 3pp |
|---|---|---|---|---|
| NP1 | 0.923 | 0.329 | +0.230 [+0.174, +0.284] | 872 bets, ROI +1.4% [-5.1%, +7.8%] |
| locked P1 | 0.913 | 0.326 | +0.219 [+0.165, +0.271] | 881 bets, ROI +1.2% [-4.8%, +7.5%] |
| DK no-vig | 0.694 | 0.250 | - | - |

Why (descriptive, not a criterion): mean P(over) given by the models vs the actual over rate at DK lines:
receiving yards 0.19 (NP1) / 0.20 (P1) vs 0.48 actual (DK 0.50); receptions 0.18 / 0.19 vs 0.45; rushing yards 0.12 /
0.12 vs 0.44; passing yards 0.52 / 0.52 vs 0.54. The empirical actual/projection ratio distribution is fitted on every
player-game, including low-usage players with many zeros, so for prop-listed starters it puts far too little mass above
the line. Both models' distribution layers are unusable for prop pricing as built. The ROI CIs cross 0 and,
with model P(over) far below DK, the bets are mostly unders: this is not evidence of edge.

## Pre-result implementation fixes (disclosed; made before any market metric was seen)
1. `opp_factor` floor at 5% of league (negative yards allowed produced complex numbers).
2. Over/under pairing: `source_event_id` is `event:outcome`; v0 grouped on the full id so nothing paired (n=0).
3. Name join: nflverse weekly rows carry abbreviated names ("J.Hurts"), so every DK name was unmatched (n=0). Full
   names come from nflverse players.csv by gsis id; the join is still exact normalized name + game date.

## Population caveat
Our population (every player-game with >= 3 prior games, from the repo's nflverse weekly CSV) is about 29k
player-games per stat. The locked backtest JSON reports n=7,925 (receiving) on `player_compact`. That population can't
be rebuilt from repo code, so P1's published MAE (17.2 receiving yards) isn't comparable to these numbers.
See `NFL_LOCKED_P1_AUDIT.md`.

## Update (slice 3)
The DK-test CIs above were recomputed with pair-level blocks. The slice-2 numbers used 2 NFL-week blocks, which gives a
degenerate CI (defect D9, fixed on #654). Point estimates and verdicts are unchanged. The distribution problem
(P1-A5) is fixed by NP2 (`../nfl_props_np2/RESULTS.md`).
