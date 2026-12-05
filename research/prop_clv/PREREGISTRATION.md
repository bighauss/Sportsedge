# Preregistration — do our prop models anticipate DraftKings' open-to-close move? PAPER / 0u / NON_COUNTED.

Committed before any opening price in the PropLine files is read or computed on. Research only; no frozen model,
no challenger promotion. Uses NO outcomes: only DraftKings opening and closing prices and the model probability.

## Why this question
On fresh PropLine closes, P1R-B (NFL, 801 rows, prereg a1fb893c) and K1 (MLB strikeouts, 311 rows, prereg
53204506) were both significantly less accurate than DraftKings' close, and outcomes did not move with the
model's disagreement from the close. A model can still carry market-relative value if it is right about where the
price is GOING (closing-line value), which is the market benchmark in the owner's validation order.

## Rows (fixed)
The already-scored rows of the two holdouts above (same keys; NFL P1R-B probability `p_b`, MLB K1 `p_k1`, both
computed at the closing point). Kept only if, for that same pair, DraftKings' `opening_point` equals the
`closing_point` on both sides, both `opening_price`s are present, and both sides share one `opening_at` before the
close. Others are counted by reason, never imputed. Opening and closing no-vig P(over): POWER_V1 (frozen v5).

## Statistic (per model; k = 2: NFL P1R-B, MLB K1; alpha = 0.05 / 2 each)
d = p_model - p_open, move = p_close - p_open. On rows with |d| >= 0.05 (threshold fixed here), the model's side is
the over when d > 0, else the under; signed move s = sign(d) * move.
- CLV-N (NFL P1R-B) and CLV-M (MLB K1): mean(s) > 0, with the 97.5% event-clustered bootstrap interval (2,000 reps,
  seed 20261205) entirely above 0. >= 30 events confirmatory, < 5 withheld.
Secondary, descriptive: the share of rows with s > 0; the OLS slope of move on d over all eligible rows; the count of
rows whose line moved (excluded here, reported).

## Reading the result
A pass means the model's disagreement with the open tends to be confirmed by the close: market-relative signal worth
forward capture-and-CLV testing. It is not profitability (the closing price is not a result), not a validated play,
and not adoption. A fail means no evidence of closing-line value.
