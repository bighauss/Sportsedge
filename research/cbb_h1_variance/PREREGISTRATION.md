# Pre-registration T3: first-half variance calibration (committed BEFORE running)
PAPER / 0u / NON_COUNTED. Dev only. The spent holdout is never loaded. The production pricer is untouched.
**1H lines:** DraftKings 1H spread and 1H total, taken as the last pre-commence snapshot from JDSB123 / The Odds API via the odds-registry parquet (read-only). That source has no licence, so it is local research only and not redistributed. DK rows only; never consensus; not a certified close.

## Mean (identical for all arms; FG-scaled 1H per policy D16)
* 1H total mean = s_t × v2.2 FG total; 1H margin mean = s_m × v2.2 FG margin.
* s_t and s_m are rolling prior ratios (Σ1H / ΣFG points; least-squares slope of 1H margin on FG margin), using the last 1,500 graded games before the weekly refit day.

## Arms (the sd only differs)
* **SQRT (current defective convention):** sd_1H = √0.5 × FG sd (`sig_t` / `sig_m`).
* **CAL:** sd_1H = rolling sd of prior out-of-sample 1H residuals (1H actual − 1H mean), last 1,500 graded games, weekly refit.
* **DK:** no-vig probability from the 1H prices.

## Scored quantities (pushes excluded)
P(1H total > DK 1H line) and P(home covers the DK 1H spread).

## Metrics
* **Primary:** log loss.
* **Secondary:** Brier; 1-SD and 2-SD interval coverage of the 1H actual (nominal 68.3% / 95.4%); tail calibration error as in T1b; pricing accuracy, mean |p − p_DK|.
* Day-block 95% CI.

## Segments
P1: 2024-25 DK 1H, Dec 15+ (primary). P2: 2025-26 DK 1H, Nov 17 to the end of the snapshot file (2026-01-06).

## Accept rule
* **ACCEPT-AS-EVIDENCE for CAL only if both hold:** in P1, the log-loss CI upper bound is < 0 for CAL − SQRT, for both the 1H total and the 1H spread; and P2 is not significantly worse.
* CAL vs DK is reported; no edge claim unless CAL − DK has CI upper < 0.
* Otherwise **REJECT**.
* No retuning.
