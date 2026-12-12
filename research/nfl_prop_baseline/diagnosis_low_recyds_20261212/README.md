# N2 low-line receiving-yards defect: diagnosis (PAPER / 0u, DIAGNOSIS ONLY)

Frozen N2 / P1R-B and the empirical-ratio pricer are **not changed**. This folder holds diagnosis only.

## Defect
For receiving yards, the empirical-ratio pricer uses one bin for forecasts in [0, 10).

The TRAIN rows (2018–22) in that bin are 34,345 player-games. About 30,900 of them have forecasts below 5 (near-zero roles), and those dominate the ratio distribution.

So a player forecast at 5–10 yards is priced from a ratio distribution built mostly from players who rarely see a target.

## Evidence (in-sample, TRAIN 2018–22, `train_calibration.json`)
| forecast | line | empirical P(over) | model P(over) |
|---|---|---|---|
| [5,10) | 6.5 | 0.347 | 0.048 |
| [5,10) | 9.5 | 0.280 | 0.040 |
| [10,15) | 9.5 | 0.413 | 0.439 |

Receptions (separate bins) are calibrated: P(>1.5) is 0.215 empirical vs 0.214 model. That explains the internal inconsistency seen on the Dec 6 card:
- Hampton: P(>=2 rec) 46% but P(>9.5 yds) 4.4%.
- Croskey-Merritt: 24% vs 4.7%.

## Forward exposure
In the Dec 6 forward windows, 141 receiving-yards rows were priced. 43 had a line below 15. In 13 of those, N2 was more than 25 points below the DK no-vig price.

These enrolled rows stay as recorded; they are not re-priced or removed.

## Out-of-sample check (`holdout_2023_24.json`, exploratory)
- Table fit on 2018–22, scored on 2023–24 player-games with forecasts in [2.5, 15).
- Challenger bin edges were fixed before scoring: 0, 2.5, 5, 7.5, 10, 15, 25, 50, 100, 200, inf.
- The challenger has lower Brier and log loss at every line tested (4.5–14.5). At 9.5: log loss 0.585 vs 0.739.

This is model vs model only, not vs DK. No adoption claim: a challenger would still need a preregistered forward test that beats both frozen N2 and the DK no-vig price (alpha = 0.05/k).
