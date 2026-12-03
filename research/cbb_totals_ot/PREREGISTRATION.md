# Pre-registration T2: explicit overtime-mixture FG totals, plus an empirical-residual arm (committed BEFORE running)
PAPER / 0u / NON_COUNTED. Dev only (2024-25, 2025-26). The spent holdout and 2026-27 are never loaded. The production/normal pricer is untouched.
Independent of T1: these are separate arms with separate verdicts. No claim is made that the skew is caused solely by overtime.

## Arms (identical rows; P(over the closing total), pushes excluded and reported as a count)
* **NORMAL:** v2.2 mean, Normal(sd = `sig_t`). This is the current base.
* **OTMIX:** v2.2 mean, two-component mixture.
  * π = P(regulation tie) ≈ φ(μ_m/σ_m)/σ_m (normal margin density at 0 × 1 point), using the v2.2 margin mean μ_m and `sig_m`.
  * OT component = regulation + K, with K ~ Normal(μ_OT, σ_OT). μ_OT and σ_OT are the mean and sd of (actual − v2.2 mean) in prior OT games (`periods > 2`) minus that in prior non-OT games.
  * The regulation component is Normal(μ − π·μ_OT, σ_reg), with σ_reg = sd of prior non-OT residuals.
  * All parameters come from a rolling window of the last 1,500 graded games before the weekly refit day. With fewer than 300 graded games, the arm defaults to NORMAL.
* **EMP:** v2.2 mean plus the empirical CDF of the last 1,500 prior residuals (weekly refit), rescaled to the current `sig_t`. P(over) = share of the standardized empirical residuals > (L − μ)/`sig_t`.
* **V23, V23_OTMIX, V23_EMP:** the same three distributions centered on the v2.3 checkpoint mean (market + `full_lam200` residual).
* **DK:** no-vig over probability.

## Metrics
* **Primary:** log loss.
* **Secondary:** Brier; tail calibration error (as in T1b); pricing accuracy, mean |p − p_DK|.
* Day-block bootstrap 95% CI (2000 reps, seed 20261202).

## Segments
S1 2025-26 DK Dec15+ (primary), S2 2025-26 DK early, S3 2024-25 ESPN BET Dec15+.

## Accept rule (each non-base arm X judged against its own normal base B ∈ {NORMAL, V23})
* **ACCEPT-AS-EVIDENCE only if all of these hold:** in S1, the log-loss CI upper bound is < 0 for X − B **and** for X − DK; and S2/S3 are not significantly worse than B.
* Otherwise **REJECT**.
* Accept means no promotion; prospective validation is required.
* No retuning after results are seen.
