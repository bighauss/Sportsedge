# Pre-registration T1: skewed full-game totals distribution (written and committed BEFORE running)
2026-12-02 ~22:25 CST. PAPER / 0u / NON_COUNTED. Development seasons only (2024-25, 2025-26). The spent 2026-11-10..12-01 holdout and 2026-27 are never loaded.
The production/normal pricer is not modified; this is a research module only.

## Motivation (from earlier dev-data residual diagnostics)
FG total residuals vs DK have skew 0.33–0.36 and excess kurtosis 0.7–1.0 (`research/cbb_market_specific`).

## Hypothesis
Pricing P(over closing total) with a skew-normal distribution improves probabilistic accuracy over the current normal curve.
The skew-normal has the same mean and the same rolling sd as the normal; only the shape differs. Its shape is fitted by method of moments on **prior out-of-sample** total residuals: a rolling window of the last 1,500 graded games before the refit day, refit weekly.
Null: no improvement.

## Quantity scored
For each game with a closing total line L, and excluding pushes (actual == L): p = P(total > L) vs outcome y = 1[actual > L].

## Comparison set (identical rows)
| name | mean | distribution |
|---|---|---|
| DK | — | no-vig over probability from the closing over/under prices (book of the segment) |
| NORMAL (current base) | v2.2 frozen total | Normal(mean, rolling sd `sig_t`) |
| SKEW | v2.2 frozen total | skew-normal with mean, sd = `sig_t`, skewness = rolling prior-residual skewness (clipped to ±0.95) |
| V23 | v2.3 checkpoint mean (market + `full_lam200` residual) | Normal(mean, `sig_t`) |
| V23_SKEW | v2.3 checkpoint mean | skew-normal as above |

The residual sign convention is (actual − predicted), so positive skew means a long right (over) tail.

## Metric
**Primary:** mean log loss of p. **Secondary:** Brier score. Both are reported with a paired day-block bootstrap 95% CI (2000 reps, seed 20261202) of the differences.

## Segments
* S1: 2025-26 DraftKings, Dec 15+ (primary).
* S2: 2025-26 DraftKings, Nov 17–Dec 14.
* S3: 2024-25 ESPN BET, Dec 15+ (secondary book, kept separate).

## Accept / reject rule (fixed now)
* **ACCEPT-AS-EVIDENCE only if all of these hold:** in S1, the log-loss CI upper bound is < 0 for SKEW − NORMAL **and** for SKEW − DK; and S2/S3 are not significantly worse than NORMAL (CI lower bound ≤ 0).
* Separately, V23_SKEW is judged against V23 and DK with the same rule.
* Otherwise **REJECT**.
* Even on ACCEPT there is no promotion. Results stay PAPER / 0u / NON_COUNTED and need prospective validation.
* No other shapes, windows or clips will be tried after seeing results.
