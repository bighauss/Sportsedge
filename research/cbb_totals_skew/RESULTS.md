# T1 results: skew-normal FG totals. **REJECTED**, exactly as pre-registered
The pre-registration was committed before running (`ca6c5e0`); the module and tests were committed before the results were seen.
Output: `results/t1_totals_skew_dev.json`. Dev only; the spent holdout was never loaded. The normal pricer is untouched. PAPER / 0u / NON_COUNTED.
The rolling prior-residual skewness ranged from −0.17 to +0.45 over the walk.

## Primary metric: log loss of P(over closing total), pushes excluded
| segment | n | DK no-vig | NORMAL | SKEW | V23 | V23_SKEW |
|---|---|---|---|---|---|---|
| S1 2025-26 DK Dec15+ | 3,896 | 0.69313 | 0.70955 | 0.70861 | 0.69404 | **0.69266** |
| S2 2025-26 DK early | 713 | 0.69264 | 0.72649 | 0.72500 | 0.69446 | 0.69356 |
| S3 2024-25 ESPN BET | 3,331 | 0.69280 | 0.71011 | 0.71048 | 0.69379 | 0.69446 |

## Paired day-block 95% CIs in S1
* SKEW − NORMAL: [−0.00214, +0.00014].
* SKEW − DK: [+0.00987, +0.02085]. DK is significantly better.
* V23_SKEW − V23: [−0.00284, +0.00003].
* V23_SKEW − DK: [−0.00161, +0.00068]. Numerically below DK, but the CI includes 0.

## Verdict
* **SKEW: REJECT.** It does not significantly beat NORMAL, and it is significantly worse than DK.
* **V23_SKEW: REJECT.** It does not significantly beat V23 or DK. In S3 it is also slightly worse than V23, though not significantly.

The skew shape does move log loss in the expected direction in S1 and S2, but the effect is within noise. No other shapes, windows or clips will be tried. Brier scores lead to the same conclusion; see the JSON.
