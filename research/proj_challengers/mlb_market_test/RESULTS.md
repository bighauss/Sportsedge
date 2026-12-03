# MK1 — K1 / HB1 vs DraftKings props, Sep 15-27 2026 (PAPER / 0u / NON_COUNTED)

Pre-registered in dd6f828. Data: PropLine 14-day graded props (CC BY 4.0; raw data not committed), DraftKings rows only.
Closing pair = last over and under quotes, same line, close_trust verified_pregame_timestamp. Name join via the
Chadwick register (ODC-By). Aggregates: `mk1_results_v1.json` (reported) and `mk1_results_v0.json` (first run).

## Verdict: REJECT. DraftKings beats both models. No edge.
| market (close) | n | log loss model | log loss DK no-vig | diff (95% CI) | calib slope (model) | flat bets at edge >= 3pp: n, ROI (95% CI) |
|---|---|---|---|---|---|---|
| pitcher strikeouts (K1) | 307 | 0.7403 | 0.6860 | +0.054 [+0.032, +0.079] | -0.09 | 230, -9.1% [-20.0%, +1.0%] |
| batter hits (HB1) | 2,996 | 0.6706 | 0.6677 | +0.003 [-0.001, +0.007] | 0.82 | 1,821, -5.2% [-8.6%, -1.8%] |
| batter total bases (HB1) | 704 | 0.6798 | 0.6749 | +0.005 [-0.000, +0.010] | 0.33 | 351, -4.1% [-14.6%, +5.2%] |
| ALL | 4,007 | 0.6775 | 0.6704 | +0.007 [+0.004, +0.011] | 0.74 | 2,402, -5.4% [-8.7%, -1.8%] |

Opening quotes tell the same story (ALL: +0.006 [+0.003, +0.009]; ROI -3.9% [-7.4%, +0.2%]).
Census (close): matched 4,007, unmatched/void 722, ambiguous 98.

Reading: K1 beats its baselines against actual results (slope 0.97), but the K1 mean only tracks the DK line
(correlation 0.83). Where the two disagree, DK is right: the model's extra spread is noise (slope -0.09 vs outcomes in
this window). September openers, bullpen games and innings limits are known to DK and not to a BF model. No MLB prop
model may be used for anything beyond paper until it beats DK no-vig out of sample.

## Post-result join fix (disclosed)
v0 (first run) matched a quote to a model record on the UTC commence date OR the day before. Everyday batters
play on both days, so 2,649 pairs were "ambiguous" and only 1,858 matched (mostly pitchers plus batters with an off
day). v1 joins on the single US/Eastern date of commence, which equals MLB's local game_date for every park. The
pitcher-K join is identical in v0 and v1 (307 rows, checked row by row). The verdict is REJECT in both: v0 ALL log-loss
diff +0.013 [+0.008, +0.020]. The pre-registered rule (exact normalized name, 0 or >1 candidates = unmatched or
ambiguous) is unchanged.
