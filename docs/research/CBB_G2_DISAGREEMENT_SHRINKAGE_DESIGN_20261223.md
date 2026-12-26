# Preregistered Validation Design: CBB Candidate G2 Monotone Disagreement Shrinkage (#329, Slow Track)

- **Date**: 2026-12-23
- **Issue**: https://github.com/bighauss/Sportsedge/issues/329
- **Sport**: CBB (research-only, PAPER / 0u, zero families validated)
- **Frozen baseline**: `models/cbb/sportsedge_cbb_model.py` (untouched); reuses `models/audit_disagreement_calibration.py` and `sportsedge/markets/chronological_calibration.py` without duplication.
- **Status**: PREREGISTERED DESIGN ONLY (shadow only, no live blend, no holdout spend)

## 1. Hypothesis & Bounded Functional Form
Model-vs-market divergence drives apparent EV ranking while large gaps remain unvalidated. Test a monotone shrinkage candidate:

- Inputs at decision time `t_dec < tip_utc`: frozen model probability `model_p`, prior registered model `prior_p`, decision-time two-sided same-book no-vig probability `market_p`.
- Evaluation-only (strictly excluded from training/features): independently captured pre-tip closing probability `close_p` and official final outcome `y`.
- Bounded weight: `w(gap) = exp(-a - b * abs(model_p - market_p))` with `a >= 0, b >= 0` fitted strictly on chronological training folds; shrunken probability `p_g2 = w * model_p + (1 - w) * market_p` (or logit-space equivalent, preregistered before fit).

## 2. Preregistered Chronological Holdout & Acceptance
- **Zero leakage**: Parameters `(a, b)` fitted only on games with `tip_utc < eval_date_utc`; `close_p` never enters feature formation or parameter fitting.
- **Comparators**: (1) raw `model_p`, (2) `prior_p`, (3) `market_p`, (4) `p_g2`.
- **Metrics**: Out-of-sample log-loss, Brier score, gap-bucket reliability calibration (`|model_p - market_p|` bins), and CLV against `close_p`, with cluster-bootstrap CIs by game date.
- **Fail-closed rules**: Cross-book pairs rejected (see #333 guard); full attempted denominator retained; PAPER / 0u.
