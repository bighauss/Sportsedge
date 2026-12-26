# Preregistered Slow-Track Validation Design: CFB Injury & Neutral-Site Adjustments

- **Status:** PREREGISTERED — PAPER / 0u (`MODEL_UNVALIDATED_PAPER_0U`)
- **Date:** 2026-12-23
- **Spend:** $0
- **Frozen Code Policy:** `models/cfb/sportsedge_cfb_model.py` is SHA-pinned and untouched. Current hardcoded constants under test:
  - Neutral site / HFA: `HFA_DEFAULT = 2.5` (clamped `[0.0, 4.0]`), `0.0` when `neutralSite == True`.
  - Injuries (`status == "OUT"`): `INJ = {"QB": -5.5, "STAR_SKILL": -1.5, "OL": -0.75}` (QB override clamped `[-7.0, -4.0]`).

## 1. Research Questions
Code guards (`cfb_neutral_strict.py`, PR #824, `test_cfb_neutral_site_guard.py`, `test_cfb_venue_hfa.py`, `cfb_injury_intake.py`) verify fail-closed *input integrity*, NOT statistical accuracy of the point adjustments. We test two core questions:
1. **Neutral-Site & HFA Calibration:** Does setting `hfa = 0.0` on neutral sites and `HFA_DEFAULT = 2.5` (or venue HFA) on campus sites reduce margin MAE and improve spread Brier/log-loss vs an unadjusted baseline and vs DraftKings closing lines? Does semi-home bowl proximity (distance differential > 500 mi) create residual home-crowd bias on nominal neutral sites?
2. **Injury & Bowl Opt-Out Calibration:** Do the fixed `INJ` point deltas (`QB: -5.5`, `STAR_SKILL: -1.5`, `OL: -0.75`) improve margin/total MAE and Brier score vs (a) zero injury adjustment (ablation) and (b) same-timestamp DK no-vig probabilities, without double-counting information already priced into DK closing lines?

## 2. Preregistered Stratification (5 Families)
1. `NEUTRAL_REG`: Regular-season neutral-site games (`neutralSite == True, seasonType == "regular"`).
2. `NEUTRAL_BOWL`: Postseason bowl/CFP neutral-site games (`neutralSite == True, seasonType == "postseason"`).
3. `CAMPUS_HFA`: Campus games (`neutralSite == False`), stratified by venue HFA `default (2.5)` vs custom venue HFA.
4. `INJ_QB_OUT`: Games with at least one verified starting `QB` ruled `OUT` (`captured_utc < kickoff_utc`, team or beat-reporter sourced).
5. `INJ_NON_QB_OUT`: Games with verified `STAR_SKILL` / `OL` / `DB` `OUT` (no QB out), including bowl opt-outs.

## 3. Chronological Holdout & Ablation Protocol
- **PIT Requirement:** Every injury/opt-out record MUST carry a verified public source URL and `post_utc < captured_utc < kickoff_utc`. Unconfirmed social rumors are excluded.
- **Chronological Split:**
  - Historical diagnostic (2018–2024 CFBD completed games + archived venue/neutral flags) for HFA & neutral-site residual calibration only (no peeking at 2025–2026+ holdout).
  - Forward chronological holdout (2025–2026 regular season + 2026–27 bowl season onward) for both neutral-site and PIT-captured injury/opt-out adjustments.
- **Paired Ablation:** For every game `i`, run the frozen model twice:
  - `M_full`: with verified neutral-site/HFA and PIT injury adjustments enabled.
  - `M_ablated`: with the target adjustment zeroed out (`hfa = 0` or `injuries = []`).
  Compare `MAE(M_full) - MAE(M_ablated)`, `Brier(M_full) - Brier(M_ablated)`, and `Brier(M_full) - Brier(DK_novig)`.

## 4. Calibration & Multiple-Testing Correction
- **Metrics:** Margin MAE, signed home-margin bias, spread/ML Brier score, log-loss, 10-bin ECE, and residual regression slope of `(actual_margin - proj_margin)` on `hfa` and `injury_delta`.
- **Inference:** Date-clustered paired bootstrap (10,000 resamples) to account for slate-wide variance.
- **Multiple-Testing Correction:**
  - Holm-Bonferroni (`alpha = 0.05`) across the 5 preregistered families.
  - Benjamini-Hochberg FDR (`q = 0.10`) for secondary diagnostics (e.g., bowl travel-distance asymmetry, backup-QB prior experience).

## 5. Kill / Hold / Promote Gates
- **Minimum n:** `>= 60` games for `CAMPUS_HFA`, `>= 30` games each for `NEUTRAL_REG`, `NEUTRAL_BOWL`, `INJ_QB_OUT`, and `INJ_NON_QB_OUT`.
- **Kill Gate:**
  - If `M_full` worsens MAE or Brier vs `M_ablated` (positive delta), the hardcoded magnitude is over-adjusting (e.g., QB delta too large or already priced into team ratings).
  - Any unverified/post-kickoff injury record in the evaluation set fails closed.
- **Promotion Gate:** Holm-Bonferroni adjusted `p < 0.05` improvement over `M_ablated` AND non-inferiority (or superiority) vs DK no-vig with `ECE <= 0.035`, followed by independent review and explicit owner sign-off.
