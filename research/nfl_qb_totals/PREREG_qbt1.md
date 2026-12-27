# QBT-1: in NFL QB-change games, does R2's disagreement with the total carry information? (PAPER / 0u)

Committed before the QBT-1 result was computed. Owner go: "Yes" (2026-12-27) to dropping the totals level fix and
testing backup quarterbacks. This tests the existing R2 model. It adds no model, feature, weight, hold or bet.

## Why
In 2026, R2's total sat about 2 to 3 points above the close when a team's listed starter had changed, and near the
close otherwise. That pattern was found after looking. It does not say whether R2 or the line is right.
Earlier QB changes to the margin model failed: `../nfl_margin_challengers/REPORT.md` (model B) and
`../nfl_qb_regime/RESULT_stage1_20261219.md` (QBR-17).

## Already seen (this data is not blind)
Before writing this: mean R2 - actual and R2 - close by number of QB changes for 2018-20, 2021-25 and 2026, and the
over hit rate when R2 is 2+ above the close, for all games pooled (0.483, 0.464, 0.494). The slope below had not been
computed. A pass here therefore earns a forward test only.

## Data and model
- nflverse `games.csv`, sha256 `fc6adf31acabfc0f8628d2bb572329486a5c981a35701dedf72983bb3b9c9a89`.
- R2 locked config, `walk_forward` 2018-2026 with weekly refits, games through 2026-12-25.
- Sample: every game with a total line and `home_qb_new + away_qb_new >= 1`.
- Line: nflverse `total_line` (consensus close, not authenticated DraftKings).

## Primary test (one)
OLS with intercept: `actual total - close = a + b * (R2 total - close)`; standard errors clustered by season-week.
`b = 0` means the line already has it right. `b = 1` means R2 is right.

| Result | Decision |
|---|---|
| 95% CI lower bound > 0 | Forward test on games after 2026-12-27, written separately |
| CI includes 0 and upper bound < 0.30 | CLOSED: the disagreement is noise; no forward test |
| Anything else | INCONCLUSIVE: no change, no bets |

A CI wholly below 0 is CLOSED. It is not a reason to bet the other side.

## Descriptive only (cannot change the decision)
The same slope for games with no QB change, for the spread, and by window (2018-20, 2021-25, 2026).

## Limits
- The nflverse QB is the actual starter, a small hindsight advantage for R2.
- The flag marks any starter change, including a regular starter returning.
- No other variants will be run on this data.
