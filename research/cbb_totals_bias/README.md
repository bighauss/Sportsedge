# CBB totals bias (D3) and the T1 challenger (PAPER / 0u)

## Diagnosis, Dec 19 2026 (`diag_totals.py` → `diag_totals_20261219.json`)
- **Method:** weekly walk-forward over the 2026-27 season. **RETRO:** the ratings are the Dec 19 snapshot (in-sample), and finals are re-stamped as captured at tip + 3h. Pace, league pace, HCA and SD are refit on games before each cut. 1,334 games; 1,328 have a DK total (CBBD `/lines`).
- **Model total − actual:** **+2.03**, 95% CI [+1.08, +2.80], clustered by date.
- **DK total − actual:** −0.78, CI [−1.85, +0.13]. DK is close to unbiased.
- **Model − DK:** **+2.84**, CI [+2.43, +3.23]. The model is above DK on 62% of games.
- **Model pace − actual possessions:** **+1.28**, CI [+1.06, +1.51]. At about 2.1 points per possession (both teams combined), that accounts for roughly 2.7 points. So **the bias is mostly a pace over-projection** (the `paceH·paceA/league` product), shrinking from +1.5–1.7 in November to +0.6 in mid-December.
- **MAE:** model 13.25 vs DK 13.16. Total-residual SD: model 16.70 vs DK 16.92.
- **The prospective graded-card figure (+3.53, D3) points the same way.**

## T1 preregistration, committed before any T1 result
- **Hypothesis:** subtracting a point-in-time pace-bias correction reduces total error.
- **T1 total** = model total − `β·mean(pace_model − pace_actual over all prior games before the cut)`, with β = 2.1 fixed (points per possession, both teams). Only games before each cut are used; nothing is fitted on test weeks.
- **Test weeks:** the cuts after the first (Nov 24, Dec 1, Dec 8, Dec 15); the first week only seeds the correction.
- **Primary:** paired absolute total error vs actual, A (current) − T1. 95% CI from a bootstrap with 2,000 resamples clustered by date, seed 20261219. **Pass:** gain > 0 with CI lower bound > 0.
- **Secondary (reporting only):** T1 − DK bias, and MAE vs DK.
- **If it passes:** T1 is an EXPERIMENTAL challenger only. A prospective forward run is required before any card use. The frozen model file is untouched.
