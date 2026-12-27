# QBT-1 result: **CLOSED** (PAPER / 0u)

Run once, as preregistered in `PREREG_qbt1.md` (commit 43cce27c, pushed before the run). Numbers: `RESULT_qbt1.json`.

| Sample | Games | Slope b | 95% CI |
|---|---|---|---|
| **Primary: total, QB-change games** | 1,051 | **-0.17** | **[-0.43, +0.09]** |
| Total, no QB change (descriptive) | 1,404 | -0.18 | [-0.42, +0.05] |
| Spread, QB-change games (descriptive) | 1,051 | -0.05 | [-0.24, +0.15] |
| Total, QB change, 2018-20 (descriptive) | 319 | -0.47 | [-1.00, +0.06] |
| Total, QB change, 2021-25 (descriptive) | 631 | +0.03 | [-0.30, +0.36] |
| Total, QB change, 2026 (descriptive) | 101 | -0.91 | [-1.55, -0.27] |

`b = 0` means the closing line already has it right; `b = 1` means R2 is right.

- When R2's total disagrees with the close in a QB-change game, the disagreement does not predict the score.
- The same holds for games without a QB change and for QB-change spreads. The problem is not specific to quarterbacks.
- The 2026 row is one descriptive window of 101 games and was not repeated in 2021-25. It is not a signal to bet against R2.
- No forward test follows, and no variant will be run on this data. Weights, holds and pricing are unchanged.

Limits: consensus close, not DraftKings; the data was partly seen before (see the preregistration).
