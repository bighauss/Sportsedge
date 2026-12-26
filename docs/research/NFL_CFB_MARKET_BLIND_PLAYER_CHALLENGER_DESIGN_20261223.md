# Preregistered Validation Design: Market-Blind NFL & CFB Player Challenger (#455, Slow Track)

- **Date**: 2026-12-23
- **Issue**: https://github.com/bighauss/Sportsedge/issues/455
- **Sports**: NFL & CFB (research-only, PAPER / 0u, zero families validated)
- **Frozen baselines**: Frozen NFL v3 prop research lane & `models/cfb/sportsedge_cfb_model.py` (`a07f4cd429e344e8ee0d131bdfa8e1ef7a91da20` — **untouched**)
- **Status**: PREREGISTERED DESIGN ONLY (no model edit, no wagering, no holdout spend)

## 1. Observed Circularity Defect
Both the frozen NFL v3 prop lane and CFB `sportsedge_cfb_model.py` / `cfb_run_it.py` invert or blend a market-implied mean (`mkt_mean`) derived from the same sportsbook odds later used to compute EV. Any quote-anchored lane must remain explicitly labeled `MARKET_ANCHORED_RESEARCH` and never treated as independent EV.

## 2. Market-Blind Challenger Architecture
- Build an isolated versioned challenger forecasting player opportunity (snaps/routes/targets/carries) and efficiency (yards/target, yards/carry, TD rate) strictly from authenticated historical PIT usage, opponent defense, game environment, and verified PIT roster/availability.
- **Strict separation**: Freeze and hash the full market-blind stat distribution artifact **before** any sportsbook quote file is opened or joined.
- **Joint correlation**: Model shared game/team volume factors explicitly rather than assuming independent SGP legs.

## 3. Mandatory Acceptance & Adversarial Negative Control
1. **Adversarial odds-invariance test (blocking)**: Hold all non-odds inputs fixed and perturb sportsbook lines/prices arbitrarily; challenger stat means, variances, and frozen forecast SHA-256 must exhibit **zero delta** (`delta == 0.0`).
2. **Chronological OOS evaluation**: Walk-forward by week against official box scores and two-sided same-book closing quotes; report Brier, log-loss, CRPS, and full attempted denominator (including blocked player identities).
3. **Governance**: Frozen NFL/CFB model hashes unchanged; independent review required before any challenger promotion; PAPER / 0u.
