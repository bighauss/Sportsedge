# CBB challenger HCA-J: joint home-court + rating-slope fit. Preregistration (PAPER / 0u)

**Status:** written and committed **before** any HCA-J holdout result was computed.
- Owner go: "Approved: A, B and C" (Dec 19 2026, relayed in session).
- Research only. Adoption requires this screen plus the forward confirmation below, and the challenger must beat both the current model and DK.

## Why (defect D2, `research/audit/DEFECT_REGISTER_20261219.md`)
The current model prices the margin as `x + HCA`, where:
- `x = (eh − ea) · poss / 100` comes from CBBD adjusted ratings;
- `HCA` is the mean residual of prior non-neutral finals.

On Dec 19 the residual rose with `x` (slope 0.260, SE 0.030; that was in-sample and limited to November games because of D1). The suspicion is that the "HCA" absorbs rating under-dispersion.

## Challenger (fixed, no tuning)
- **HCA-J:** `margin = b · x + h · 1[non-neutral home]`. `b` and `h` are fitted jointly by OLS on every prior final, neutral and non-neutral, with no intercept term for neutral games.
- **Baseline A (current):** `b = 1`, with `h` = the mean residual of prior non-neutral finals. This equals `cbbd_native_score_model.fit_context`.
- No other variant is tested under this preregistration.
  - Team- and conference-specific HCA are **out of scope**: too few games per team this season. A separate preregistration would need hierarchical shrinkage.
  - A replacement constant (for example, HCA = 3.2) is **not** a candidate.

## Stage 1: retrospective design screen (not confirmation)
- **Data:** the CBBD season finals and windowed box scores captured Dec 19 (complete after the D1 fix), plus the Dec 19 CBBD adjusted-ratings snapshot.
  - Limitation: the ratings include the test games, so they are in-sample. Stage 1 can therefore only *screen*.
- **Folds:** expanding walk-forward cuts at 2026-12-01, 2026-12-08 and 2026-12-15 (UTC). Fit on finals tipped before the cut; test on finals from the cut until the next cut, or until the Dec 19 capture for the last fold.
- **Metric:** paired absolute margin error `|m − A| − |m − B|`, pooled over the three test folds.
  - 95% CI: bootstrap with 2,000 resamples, clustered by tip date (UTC), seed 20261219.
  - Also reported (never used to pass): RMSE, and mean signed error for non-neutral home games and for neutral games.
- **Screen passes** only if the pooled paired gain is > 0 **and** the 95% CI lower bound is > 0. Otherwise HCA-J is **REJECTED** for this season and is not refitted with other variants.

## Stage 2: forward confirmation (only if Stage 1 passes)
- **Data:** daily slates from the first slate after a pass. Use the point-in-time CBBD ratings frozen pre-tip by the existing runner, plus DK spreads from owner/Muse captures with a pre-tip receipt.
- **Compare three forecasts:** HCA-J, A, and the DK no-vig spread.
  - Metrics: ATS cover probability Brier and log loss on the home side, and margin MAE where DK lines exist.
- **Minimum sample:** 60 gradable games (existing CBB protocol), with ESS ≥ 30.
- **Adoption candidate** only if HCA-J beats **both** A and DK on Brier, each with a 95% date-clustered CI excluding 0. Otherwise it stays EXPERIMENTAL or is REJECTED.
- **Owner sign-off** is required before any change to the run-it card.

## Fixed now
- Code path: `research/cbb_hca_j/screen.py`, committed with its results.
- Frozen engine `sportsedge_v5.py` and all frozen artifacts: untouched.
