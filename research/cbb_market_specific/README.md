# Market-specific accuracy and residual distributions vs DraftKings pre-commence snapshots (dev only)
**Lines:** JDSB123/ncaam-historical-data (The Odds API snapshots, median ~5 min before tip), read **read-only** from the odds-registry worker's normalized parquet.
The upstream repo has **no licence**, so this is local research use only; no data is committed or redistributed.
DraftKings rows only, last snapshot strictly before commence. This is not a certified close.
**Join:** ESPN team ids + date. Matched games: 5,424 of 6,169 (2024-25) and 2,269 of 6,195 (2025-26; the snapshot file ends 2026-01-06).
**Model:** the v2.1-style walk-forward ratings (Cfg lam 0.5, ρ 0.8). The 1H model is the independent 1H rating fit. Per D16, a FG-scaled 1H was better on the holdout; that comparison is not repeated here.

| season | market | n | DK snapshot MAE | model MAE | model−DK 95% CI | DK residual sd / skew / excess kurtosis |
|---|---|---|---|---|---|---|
| 2024-25 | FG spread | 3,886 | 8.651 | 9.028 | [+0.284, +0.468] | 11.03 / 0.08 / 0.38 |
| 2024-25 | FG total | 3,884 | 12.668 | 13.270 | [+0.482, +0.734] | 16.27 / **0.36** / **1.01** |
| 2024-25 | team total (implied) | 7,764 | 7.739 | 8.061 | [+0.263, +0.383] | 9.83 / 0.19 / 0.40 |
| 2024-25 | 1H spread | 3,857 | 7.255 | 7.535 | [+0.199, +0.370] | 9.16 / 0.07 / 0.23 |
| 2024-25 | 1H total | 3,857 | 7.904 | 8.293 | [+0.296, +0.486] | 9.91 / 0.03 / −0.06 |
| 2025-26 | FG spread | 1,729 | 9.056 | 10.039 | [+0.737, +1.248] | 11.58 / 0.04 / 0.52 |
| 2025-26 | FG total | 1,730 | 13.514 | 14.607 | [+0.755, +1.412] | 17.22 / 0.33 / 0.68 |
| 2025-26 | team total (implied) | 3,456 | 8.249 | 8.917 | [+0.510, +0.817] | 10.38 / 0.15 / 0.26 |
| 2025-26 | 1H spread | 1,672 | 7.450 | 8.171 | [+0.555, +0.893] | 9.42 / 0.00 / 0.20 |
| 2025-26 | 1H total | 1,672 | 7.980 | 8.703 | [+0.516, +0.952] | 9.98 / 0.06 / 0.10 |

* DK beats the model in every market, both seasons, with every CI excluding 0. The 2025-26 rows run Nov–Jan only, so they are early-heavy and the gaps are larger.
* **Distributions:**
  * FG totals are right-skewed (0.33–0.36) and fat-tailed (excess kurtosis 0.7–1.0), consistent with overtime, so a symmetric normal total distribution is misspecified for totals pricing; not yet corrected.
  * 1H markets are close to normal.
  * FG totals also show a mean actual-minus-line of +0.90 (2024-25) and +0.49 (2025-26).
* **Validation of ESPN "close" (D20):** ESPN DK close vs these timestamped DK snapshots (n=1,381): identical 89.0%, within 1 point 98.8%, mean absolute difference 0.13 points.
