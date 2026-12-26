# RESULT CAL-1 (as preregistered in `PREREG_cal1.md`, commit a863a4d0): **FAIL on both**. Not adopted. PAPER / 0u

Numbers: `RESULT_cal1.json` (made by `cal1_test.py`). Dev 2016–2021 (1,622 games), test 2022 through 2026 week 15 (1,348 games).

| | Dev fit (slope) | MAE baseline | MAE CAL-1 | Gain | 95% CI | Verdict |
|---|---|---|---|---|---|---|
| Margin | 1.150 | 9.991 | 10.017 | −0.026 | [−0.067, +0.015] | FAIL |
| Total | 0.802 | 10.580 | 10.608 | −0.028 | [−0.078, +0.017] | FAIL |

The dev-fitted slopes (stretch margins, shrink totals) did not reduce absolute error on test. No variants were tried.

## Secondary: R2 against the nflverse consensus closing line (descriptive)
This is the line from nflverse schedules: not DK, not timestamped. Pushes are excluded.

| | Games where \|R2 − close\| ≥ 2 | R2 side hit rate | Log loss of P(cover/over close), all games |
|---|---|---|---|
| Spread, baseline | 713 | 0.491 | 0.718 |
| Spread, CAL-1 | 711 | 0.489 | 0.721 |
| Total, baseline | 611 | 0.484 | 0.715 |
| Total, CAL-1 | 632 | 0.483 | 0.715 |

When the game model disagrees with the closing number by 2+ points, its side wins about 48–49%. Its probabilities against the close score worse than a coin flip (log loss above ln 2 = 0.693). In 2022–2026 the R2 game-line model shows **no edge over the closing market** on spreads or totals. This agrees with the D2 review (`research/nfl_drive_sim/REVIEW_offline_bundle_20261220.md`) and is why the runner's validated card is market-first (card weight 0).
