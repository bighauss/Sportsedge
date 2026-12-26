# Preregistered Slow-Track Validation Design: CFB Alternate Spreads & Alternate Totals

- **Status:** PREREGISTERED — PAPER / 0u (`MODEL_UNVALIDATED_PAPER_0U`)
- **Date:** 2026-12-23
- **Spend:** $0
- **Frozen Code Policy:** `models/cfb/sportsedge_cfb_model.py` (`SD_MARGIN = 15.5`, `SD_TOTAL = 15.0`) is SHA-pinned and untouched. `models/cfb/cfb_alt_lines.py` (merged via #799) prices rungs strictly from the frozen projection and SDs through `models/common/alt_line_pricing.py`.

## 1. Research Question & Structural Risks
Alternate lines live in the distribution tails, where a normal assumption (`N(mu, 15.5^2)` for margin, `N(mu, 15.0^2)` for total) can fail even when the main line is well-calibrated:
1. **Tail thickness & skew:** CFB blowouts, garbage-time scoring, and overtime rules induce excess kurtosis and asymmetry relative to a pure normal distribution.
2. **Whole-point push mass:** `alt_line_pricing.line_probs` uses continuity-corrected normal intervals for integer rungs (`±3, ±7, ±10, ±14`); key-number clustering (3, 7, 10, 14) may deviate from smooth Gaussian mass.
3. **Selection / rung-shopping bias:** Evaluating many rungs per game inflates false positives unless correlation within game and multiple testing across distance buckets are controlled.

## 2. Preregistered Evaluation Buckets (6 Families)
Rungs are partitioned strictly by absolute distance `d = |alt_line - main_line|` from the game's admitted DK main line:
- `ALT_SPREAD_NEAR`: `0 < d <= 3.5`
- `ALT_SPREAD_MID`: `3.5 < d <= 7.5`
- `ALT_SPREAD_FAR`: `d > 7.5`
- `ALT_TOTAL_NEAR`: `0 < d <= 3.5`
- `ALT_TOTAL_MID`: `3.5 < d <= 7.5`
- `ALT_TOTAL_FAR`: `d > 7.5`

Only rungs that pass all existing integrity guards (`ALT_NO_MAIN_LINE`, ladder monotonicity, `MAX_OFF_MAIN = 0.15`, quote sanity, and owner `+250` price scope cap) are admitted.

## 3. Chronological Holdout Design
- **Training / Diagnostic Window (no parameter refit on frozen model):** Historical CFB regular-season + bowl residuals (2016–2024) used solely to test normality (Shapiro-Wilk / kurtosis / empirical key-number push frequencies at 3, 7, 10, 14) and specify any future challenger distribution *before* holdout.
- **Chronological Holdout Window:** 2025–2026+ forward-captured DraftKings alt ladders with `captured_utc < kickoff_utc`. No future games leak into earlier buckets.
- **Clustered Resampling:** Because all rungs on the same game share one realized margin/total, all CIs and p-values use **game-level cluster bootstrap** (10,000 resamples by `cfbd_game_id`), never assuming rung independence.

## 4. Calibration, Push Accuracy & Multiple-Testing Correction
- **Metrics per bucket:**
  - Tail Brier Score & Log-Loss vs DK rung no-vig probability (`p_market`).
  - 10-bin ECE and Hosmer-Lemeshow tail calibration ratio (`observed_win_rate / mean_p_model`).
  - Integer-rung push calibration: observed push rate vs predicted `p_push` at key numbers `{3, 7, 10, 14}`.
- **Multiple-Testing Correction:**
  - Holm-Bonferroni (`alpha = 0.05`) across all 6 rung buckets.
  - Benjamini-Hochberg FDR (`q = 0.10`) across secondary key-number push diagnostics.

## 5. Kill / Hold / Promote Gates
- **Minimum n:** `>= 100` distinct games per bucket (`>= 50` integer-rung games for key-number push audit).
- **Kill Gate:** Tail calibration ratio outside `[0.85, 1.15]`, `Delta_Brier > 0` vs DK rung no-vig, or `ECE > 0.04`.
- **Challenger Trigger:** If normal tails fail calibration while main-line mean MAE is acceptable, register a separate versioned Student-t / empirical-CDF challenger wrapper (leaving `sportsedge_cfb_model.py` frozen) under its own preregistration.
- **Promotion Gate:** Holm-Bonferroni adjusted `p < 0.05` on game-clustered `Delta_LogLoss < 0` AND `Delta_Brier < 0` vs DK rung no-vig, `ECE <= 0.03`, independent exact-head review, and explicit owner sign-off.
