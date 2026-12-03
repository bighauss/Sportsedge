# T4 ML extreme-edge suppression / shrink rule R: results. **Safety rule PASSES all 3 pre-registered criteria (research only, not a profitability claim)**
Pre-registration was committed first (`b5bc84a`); the module and tests were committed before the results were seen. Output: `results/t4_ml_suppression_dev.json`.
Dev only. No holdout. Frozen v2.2 ML probability. PAPER / 0u / NON_COUNTED. No production change.
The candidate set is every side the raw model would play (raw EV > 0 at the closing price). The recalibration is refit monthly on all prior games.

## Fitted recalibration (chronological)
Fitted form: `sigmoid(a + b·logit q + c·(logit p − logit q))`.
* b ≈ 1.13–1.20: the market is slightly under-confident at close.
* c ranges from −0.00 to +0.12: the model-minus-market disagreement carries almost no weight, consistent with the earlier diagnosis.
* Dec 2024 used c = 0, because fewer than 300 games had been seen.

## Results
| segment | raw +EV plays: n, ROI [CI] | raw claimed EV ≥ 20%: n, ROI [CI] | retained: n, mean EV, ROI [CI] | suppressed: n, ROI [CI] | LL p / p_used / q | p_used − q LL CI |
|---|---|---|---|---|---|---|
| S1 2025-26 DK Dec15+ | 2,843, −12.2% [−17.5, −7.0] | 766, −18.0% [−28.7, −6.7] | 202, 0.8%, −7.1% [−16.4, +2.4] | 2,641, −12.6% [−18.2, −7.1] | 0.5730 / 0.5592 / 0.5585 | [−0.0013, +0.0026] |
| S2 2025-26 DK early | 550, +2.0% [−7.1, +14.5] | 230, +7.8% [−12.1, +35.8] | 53, 1.0%, +5.7% [−10.4, +20.8] | 497, +1.6% [−9.3, +16.0] | 0.5232 / 0.4991 / 0.5005 | [−0.0072, +0.0041] |
| S3 2024-25 ESPN BET Jan1+ | 2,542, −14.7% [−19.7, −9.8] | 739, −18.8% [−33.3, −3.6] | 359, 1.9%, −8.1% [−18.0, +2.1] | 2,183, −15.7% [−21.7, −9.8] | 0.5638 / 0.5487 / 0.5495 | [−0.0037, +0.0020] |

Suppression reasons in S1: 1,840 had shrunk EV ≤ 0, 552 had a model–market gap > 0.50, and 249 were longshots (q < 0.15).

## Pre-registered criteria
* **(i) No retained play claims EV ≥ 20%: PASS** in all segments. The 766 + 230 + 739 raw 20%+ claims fall to 0.
* **(ii) The suppressed set's ROI CI upper bound is < 0 in S1: PASS** (−12.6% [−18.2, −7.1]).
* **(iii) The log loss of p_used is not significantly worse than q: PASS** in all segments. Raw p is significantly worse than q in all three.

## Interpretation
* The rule removes the artificial EV. What remains is essentially the market price plus a small calibration tilt.
* Retained plays have ROI CIs that include 0 and negative point estimates in S1 and S3. **This is not an edge.**
* S2 (early season) is the only segment where raw plays are not significantly negative. It is n = 550 and the CI spans 0, so it is noted, not claimed.
* Recommendation (research only, no production change): never surface a v2.2 ML "EV" without rule R or something equivalent.
