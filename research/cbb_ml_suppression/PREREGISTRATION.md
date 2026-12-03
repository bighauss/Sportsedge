# Pre-registration T4: research-only suppression / shrink rule for unsupported moneyline estimates (committed BEFORE running)
PAPER / 0u / NON_COUNTED. Dev only. The spent holdout is never loaded. No production change.

## Background
Earlier dev diagnosis: v2.2 "EV 20%+" ML plays are 93–95% market dogs and lose 18–20%. The model's disagreement with the market has no predictive value (coefficient +0.02 / −0.13).

## Rule R (fixed now)
1. **Shrink:** p_used = sigmoid(a + b·logit q + c·(logit p − logit q)), with q = no-vig market probability of the same book.
   * a, b, c are refit on the 1st of each month, chronologically, on ALL prior graded games (both books, their own q).
   * Before 300 prior games, c = 0 and p_used = q.
2. **Suppress (flag UNSUPPORTED, emit no play)** for a side if any of these holds:
   * |logit p − logit q| > 0.50 (raw model–market gap too large to be supported);
   * q < 0.15 (longshot);
   * the shrunk EV at the actual price ≤ 0.
3. Otherwise the play is RETAINED, with EV computed from p_used.

## Evaluation (chronological, segments S1 2025-26 DK Dec15+, S2 2025-26 DK early, S3 2024-25 ESPN BET Jan1+)
* The raw-model claimed-EV ≥ 20% count before vs after the rule.
* For each set (raw positive-EV plays, retained, suppressed): n, mean claimed EV, win rate, market no-vig p, realised ROI with a day-block 95% CI.
* Log loss / Brier of p_used vs raw p vs q on all games.

## Success criteria for the safety rule (not a profitability claim)
* **(i)** No retained play claims EV ≥ 20%.
* **(ii)** The suppressed set's realised ROI CI upper bound is < 0 in S1, i.e. the suppressed plays were losers.
* **(iii)** The log loss of p_used is not significantly worse than q, i.e. no information is destroyed relative to the market.
* The retained-play ROI is reported as is. A positive point estimate is NOT evidence of an edge without a CI above 0 and prospective confirmation.
