# TT1 — CBB team totals from DK spread + total with a shrunk skew term (PAPER / 0u / NON_COUNTED)

Pre-registered in e5aa9e2. Data: Odds API DK lines (jdsb123 NCAAM archive; raw data not committed) joined to hoopR
results. The spent CBB holdout (Nov 10-Dec 1 2026) is guarded out by `guard_spent` (no rows from it).
Aggregates: `tt1_results.json`. Units are team-game rows (two per game).

## Verdict: REJECT (null)
| season | n | RMSE raw implied TT | RMSE TT1 | diff (95% CI) | bias raw -> TT1 |
|---|---|---|---|---|---|
| 2024 | 10,354 | 9.9603 | 9.9520 | -0.0083 [-0.0200, +0.0034] | +0.48 -> +0.01 |
| 2025 | 11,050 | 9.8620 | 9.8586 | -0.0033 [-0.0092, +0.0027] | +0.35 -> +0.13 |
| 2026 (Nov 2025-Jan 6 2026) | 4,530 | 10.3869 | 10.3882 | +0.0013 [-0.0069, +0.0108] | +0.27 -> +0.05 |
| pooled TEST | 25,934 | 9.9947 | 9.9902 | -0.0045 [-0.0101, +0.0009] | +0.39 -> +0.07 |

The skew term removes most of the bias (DK totals run about 0.4 pts per team low), but the RMSE gain is about
0.005 pts and its CI crosses 0. Criterion 1 fails. Implied team totals from DK spread + total are already as good as
this correction; there is no DK team-total price history to test an edge against. Kept only as a bias diagnostic.
