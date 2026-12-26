# Preregistered Slow-Track Validation Design: CFB Bowl-Game Forward Validation (2026–27)

- **Status:** PREREGISTERED — PAPER / 0u (`MODEL_UNVALIDATED_PAPER_0U`)
- **Date:** 2026-12-23
- **Spend:** $0 (free public sources + owner-captured DraftKings rendered pages only)
- **Frozen Code Policy:** `models/cfb/sportsedge_cfb_model.py` is SHA-pinned and untouched. No model parameters are tuned during forward collection.
- **Registration Timestamp:** The git commit timestamp of this file. Only bowl games kicking off strictly after registration and whose pregame capture timestamp precedes kickoff (`captured_utc < kickoff_utc`) are admissible.

## 1. Motivation & Baseline Evidence
- Historical blind-angle scan (`research/cfb_bowls/results/bowl_holdout_2016_2025.json`, 2016–2025, n=568 bowl games) found no raw blind bowl edge: `dog_all` 49.85% (-4.83% ROI at -110), `fav_all` 50.15% (-4.26% ROI), `over_all` 50.88% (-2.87% ROI).
- Dec 12, 2026 bowl paper run revealed a +7.75 pt total bias vs DraftKings (7/7 leans were Overs), triggering `BIAS_SUSPECT_431` withholding on all postseason Overs (`models/cfb/cfb_run_it.py::bowl_over_bias`) and preregistration of challenger C431-A (`research/cfb_bias/PREREG_CFB_TOTALS_FIX.md`).
- Bowl season (Dec 2026 – Jan 2027) is live now. Forward validation must capture **only real public data with real timestamps** — never manufactured probabilities, quotes, timestamps, or EV.

## 2. Data Sources & Point-in-Time (PIT) Integrity
| Input | Free Source | PIT / Provenance Contract |
|---|---|---|
| Schedule, neutralSite, venues, finals | CFBD public API / ESPN public scoreboard | Exact game ID + team IDs; second-source confirmation (`models/common/second_source.py`) before grading; raw bytes SHA-256 receipted. |
| Weather | Open-Meteo primary + NWS (`api.weather.gov`) fallback | Strict 4-hour kickoff window; fail-closed on missing hours, non-finite/negative values, or overlapping NWS gaps; raw bytes SHA-256 receipted. |
| Opt-outs, transfers, coaching changes | Team releases & verified beat reporters only | Logged with source URL + post timestamp `< kickoff_utc`; unconfirmed rumors marked `UNCONFIRMED` and excluded from model adjustments. |
| Market lines & odds | Owner-captured DraftKings rendered pages only (never DK API) | Private capture; `captured_utc < kickoff_utc`; reciprocal two-sided pair required for no-vig benchmark; raw CSV SHA-256 receipted. |

## 3. Preregistered Hypotheses & Market Families
We evaluate 4 disjoint primary bowl market families on the frozen model (plus shadow C431-A for totals):
1. `BOWL_SPREAD` (full-game spread, neutral-site `hfa = 0.0`, `week = last_regular_week + 1` so preseason prior is fully faded).
2. `BOWL_ML` (full-game moneyline, subject to owner price scope `+250` cap).
3. `BOWL_TOTAL_FROZEN` vs `BOWL_TOTAL_C431A` (shadow evaluation of C431-A vs frozen totals; `BIAS_SUSPECT_431` remains active on cards).
4. `BOWL_1H` (1H spread and 1H total, graded strictly on Q1+Q2 line scores excluding OT).

## 4. Chronological Holdout, Calibration & Multiple-Testing Correction
- **Ordering:** Strictly chronological by `kickoff_utc`. Every forecast is frozen and hash-chained in `research/cfb_bowls/bowl_forward_logger.py` before kickoff.
- **Primary Accuracy Metrics (reported separately from hypothetical flat-1u PAPER returns):**
  - Brier Score and Log-Loss vs same-timestamp DraftKings no-vig probability (`p_market`).
  - Expected Calibration Error (10-bin ECE) and reliability slope/intercept.
  - Mean Absolute Error (MAE) and signed bias (mean `proj - actual`) for margin and total.
  - Wilson 95% confidence intervals for hit rates; paired block-bootstrap (10,000 resamples by kickoff date cluster) for `Delta_Brier = Brier(model) - Brier(market)` and `Delta_LogLoss`.
- **Multiple-Testing Correction:**
  - Holm-Bonferroni family-wise error control (`alpha = 0.05`) across all 4 primary bowl families.
  - Benjamini-Hochberg FDR (`q = 0.10`) reported for any secondary diagnostic slices (e.g., opt-out tier, CFP vs non-CFP bowls). No slice may be promoted based on unadjusted p-values.

## 5. Minimum Sample Size & Kill / Hold / Promote Gates
- **Minimum n:** At least `n >= 35` graded bowl games per family (2026–27 bowl slate is ~45 games; if `n < 35` for a family, status remains `UNDERPOWERED_HOLD` and carries forward into 2027–28).
- **Kill Gate (immediate fail/hold):**
  - Any PIT violation (`captured_utc >= kickoff_utc`), second-source final disagreement, or fabricated timestamp/quote invalidates the run.
  - `Delta_Brier > 0` (worse than DK no-vig) or `ECE > 0.06` or signed total bias `|bias| > 3.0` pts.
- **Promotion Gate (still requires independent review + owner sign-off; never automatic):**
  - Holm-Bonferroni adjusted `p < 0.05` for `Delta_Brier < 0` AND `Delta_LogLoss < 0` vs DK no-vig, `ECE <= 0.035`, and non-negative bootstrap lower 95% bound on hypothetical flat-1u PAPER ROI.
- **Status Reminder:** Passing code tests or logging forward rows is **not** validation. Zero families are validated.
