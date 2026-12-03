# T3 first-half variance calibration: results. **Verdict: REJECT**
Pre-registration committed first (`b5bc84a`); module and test committed before results were seen. Output: `results/t3_h1_variance_dev.json`.
Dev only. No holdout. PAPER / 0u / NON_COUNTED. DK 1H lines are the last pre-commence JDSB123 snapshot. That file has no licence, so it is used locally and not redistributed.

## P1 (primary): 2024-25 DK 1H, Dec 15+
| market | n (pushes excl.) | DK LL | SQRT LL | CAL LL | CAL−SQRT LL CI | mean sd SQRT / CAL | ±1sd coverage SQRT / CAL | TCE SQRT / CAL | |p−p_DK| SQRT / CAL |
|---|---|---|---|---|---|---|---|---|---|
| 1H total | 1,582 (27) | **0.69304** | 0.70271 | 0.70553 | [+0.00193, +0.00369] **worse** | 11.83 / 10.25 | 0.748 / 0.676 | 0.021 / 0.003 | 0.050 / 0.058 |
| 1H spread | 1,514 (40) | **0.69353** | 0.70004 | 0.69886 | [−0.00183, −0.00046] better | 8.83 / 9.69 | 0.664 / 0.718 | 0.010 / 0.006 | 0.052 / 0.048 |

* **1H total:** √0.5 × FG sd is too wide, with 74.8% inside ±1 sd against a nominal 68.3%. The calibrated sd fixes coverage and tail calibration, but log loss gets significantly worse: narrower distributions sharpen probabilities around a mean that is itself off.
* **1H spread:** √0.5 is too narrow, and CAL is significantly better on log loss and Brier. CAL − DK is still [−0.0008, +0.0115], so it does not beat DK.
* The pre-registered rule needs CAL to win on both markets in P1. It fails on 1H total, so the verdict is **REJECT**.
* DK beats both arms on both markets.

## P2 (2025-26, through 2026-01-06): NOT EVALUABLE
The JDSB123 file has DK 1H lines for 2025-26 but **no prices** (price_american is NaN for every 2025-26 h1 row). The pre-registered DK no-vig comparison cannot be computed, so n = 0. I did not assume −110, because that was not pre-registered.
