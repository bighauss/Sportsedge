# T1b addendum (committed BEFORE computing): extra metrics for the T1 arms
T1 was pre-registered with log loss and Brier only, and has already been run: **REJECT**. This addendum is post-hoc with respect to T1.
**It cannot change the T1 verdict.** It adds the metrics requested by the owner and ChatGPT, on the same rows, predictions and segments:
1. **Tail calibration** (model arms only; DK has no distribution). The PIT of the actual total under each arm's distribution. Report the observed fraction of games with PIT > 0.90 / 0.95 / 0.975 and PIT < 0.10 / 0.05 / 0.025, against the nominal values. Tail calibration error (TCE) = mean absolute deviation over those 6 cells, with a day-block 95% CI for each arm and for TCE(SKEW) − TCE(NORMAL).
2. **Pricing accuracy vs DK no-vig:** mean |p_arm − p_DK| for P(over the closing total), with a day-block CI of the arm differences. Also the share of games with |p_arm − p_DK| > 0.10.

These are descriptive only. Uncertainty is clustered by game day; games are independent within a day. Pushes are excluded.
