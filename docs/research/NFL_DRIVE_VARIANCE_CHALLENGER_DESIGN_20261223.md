# Preregistered Validation Design: NFL Drive-Count Variance Challenger (#338, Slow Track)

- **Date**: 2026-12-23
- **Issue**: https://github.com/bighauss/Sportsedge/issues/338
- **Sport**: NFL (research-only, PAPER / 0u, zero families validated)
- **Frozen baseline**: `engine/sportsedge_v5.py` (git blob SHA-1 `e7f282e2ece2506227fed1681aab9c33607e50bc` — **untouched**)
- **Status**: PREREGISTERED DESIGN ONLY (no model edit, no activation, no holdout spend)

## 1. Observed Defect
Frozen v5 fixes NFL drive count at `9.0` with zero drive-count variance. This compresses total-points and team-total tail dispersion, potentially mispricing alternate totals, extreme spreads, and high/low pace matchups.

## 2. Versioned Challenger Specification (Isolated, Shadow Only)
- Build in a new versioned challenger module (never edit `engine/sportsedge_v5.py`).
- Model pre-kickoff team/game drive count distribution `N_drives ~ NegativeBinomial(mu_pit, phi_pit)` (or Poisson-Gamma mixture) using strictly point-in-time pre-kickoff features only: prior-week offensive/defensive pace, plays-per-drive, turnover rates, neutral-situation seconds-per-snap, weather/dome indicator, and explicit PIT availability flags.
- Zero sportsbook odds or closing lines as input features.
- Preserve full attempted denominator (including blocked/unsupported games with explicit reason codes).

## 3. Preregistered Out-of-Sample Validation Protocol
- **Split**: Strict chronological walk-forward by NFL week (train on prior weeks/seasons strictly `< week t`, evaluate on `week t`).
- **Metrics**: Proper scoring rules (Brier score, log-loss, CRPS on total points and team totals), tail calibration at +/-1 SD and +/-2 SD alt lines, and paired block-bootstrap 95% CI vs. frozen v5 constant `9.0` drives.
- **Negative control**: Verify drive-count distribution is invariant to sportsbook quote perturbations.
- **Promotion gate**: Independent audit review of code, PIT provenance, and OOS metrics; remains PAPER / 0u.
