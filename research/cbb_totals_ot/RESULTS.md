# T2 (overtime mixture + empirical arms) and T1b (extra metrics for T1 arms): results
Pre-registration was committed first (`b5bc84a`); the module and tests were committed before the results were seen. Output: `results/t2_t1b_totals_dev.json`.
Dev only. Spent holdout not loaded. The normal pricer is untouched. PAPER / 0u / NON_COUNTED. Pushes excluded: 0 (all closing totals in these rows are half-point lines).

## Log loss of P(over closing total)
| arm | S1 2025-26 DK Dec15+ (n=3,896) | S2 DK early (n=713) | S3 2024-25 ESPN BET (n=3,331) |
|---|---|---|---|
| DK no-vig | **0.69313** | **0.69264** | **0.69280** |
| NORMAL (base) | 0.70955 | 0.72649 | 0.71011 |
| SKEW (T1) | 0.70861 | 0.72500 | 0.71048 |
| OTMIX | 0.70989 | 0.72815 | 0.71130 |
| EMP | 0.71000 | 0.72513 | 0.71207 |
| V23 (base) | 0.69404 | 0.69446 | 0.69379 |
| V23_SKEW (T1) | 0.69266 | 0.69356 | 0.69446 |
| V23_OTMIX | 0.69351 | 0.69398 | 0.69375 |
| V23_EMP | 0.69359 | 0.69418 | 0.69472 |

## Verdicts (pre-registered rule)
* **OTMIX vs NORMAL: REJECT.** It is worse in S2 [+0.00077, +0.00245] and S3 [+0.00066, +0.00174].
* **EMP vs NORMAL: REJECT.** It is not better in S1 and is worse in S3 [+0.00032, +0.00408].
* **V23_OTMIX vs V23: REJECT.**
  * It **is** significantly better than V23 in S1 [−0.00083, −0.00023] and not worse in S2/S3.
  * But V23_OTMIX − DK is [−0.00095, +0.00177], so it does not beat DK. It is the closest overtime arm, and it stays research-only.
* **V23_EMP vs V23: REJECT.** It does not beat V23 in S1, and V23_EMP − DK in S3 is [+0.00011, +0.00364], i.e. worse than DK.
* The T1 verdicts stay locked as REJECT.

## T1b: tail calibration (TCE = mean |observed − nominal| over the 6 tail cells) and pricing accuracy vs DK
* **S1 TCE:** NORMAL 0.0077, SKEW 0.0038, OTMIX 0.0064, EMP 0.0036; V23 0.0089, V23_SKEW 0.0067, V23_OTMIX 0.0058, V23_EMP 0.0028.
* Differences in S1 whose CIs exclude 0:
  * EMP − NORMAL [−0.0047, −0.0013].
  * V23_SKEW − V23 [−0.0054, −0.0008].
  * V23_EMP − V23 [−0.0076, −0.0028].
  * OTMIX − NORMAL [−0.0031, −0.00003].
* The non-normal shapes calibrate the tails somewhat better in S1. That improvement does not hold consistently in S2/S3, and it is not enough to beat DK on log loss.
* **NORMAL tails in S1:** PIT > 0.975 happens in 2.85% of games (nominal 2.5%); PIT < 0.025 in 1.54% (nominal 2.5%). The left tail is too fat in the normal curve and the right tail slightly too thin, which is consistent with right skew.
* **Pricing accuracy** (mean |p − p_DK|, S1): NORMAL 0.067, V23 0.019, V23_SKEW 0.015, V23_OTMIX 0.018.
  * V23_SKEW − V23 [−0.0056, −0.0033] and V23_OTMIX − V23 [−0.0021, −0.0015]: both move closer to DK prices.
  * Closer to DK is not the same as beating DK.
* Uncertainty is clustered by game day (day-block bootstrap).
