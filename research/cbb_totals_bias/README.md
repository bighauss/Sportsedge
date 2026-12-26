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

## T1 result, Dec 19 (`t1_screen.py` → `t1_result_20261219.json`). **PASS (EXPERIMENTAL)**
- **Sample:** 1,018 test games over 26 dates.
- **Point-in-time corrections:** 3.08, 3.29, 2.93 and 2.85 pts for the weeks of Nov 24, Dec 1, Dec 8 and Dec 15.
- **MAE:** A 13.248 → **T1 12.959**. Gain **+0.289**, CI [+0.122, +0.443].
- **Bias:** A +2.39 → T1 −0.69. T1 is now slightly low, consistent with the pace bias shrinking during the season.
- **Against DK (secondary):** on the same 1,015 rows, T1's MAE is 12.96 vs DK's 13.39. **This is not a claim of beating DK.** The ratings are the in-sample Dec 19 snapshot, which flatters every model-vs-market comparison. A valid comparison needs a prospective forward run with freeze-time ratings.
- **Next:** shadow-compute T1 next to A on each daily CBB card's totals (freeze-time ratings), then score against DK under a new forward preregistration. No card change.

## D11 variance diagnosis, Dec 19 (`diag_variance.py` → `diag_variance_20261219.json`)
- **Margin SD is calibrated:** 10.61 used vs 10.50 realized; coverage 0.498 at 50% and 0.795 at 80%.
- **Total SD is too tight:** **14.54 used vs 16.70 realized**; coverage 0.443 at 50% and **0.754 at 80%**. The SD comes from in-sample retro residuals (`RETRO_PRIOR_FINALS_IN_SAMPLE_LIKELY_UNDERSTATED`), as the code itself warns. Together with the +2 pace bias, total probabilities are **overconfident toward the Over**.

## V1 preregistration, committed before any V1 result
- **V1 total SD** = population SD of the *walk-forward* total residuals (model total − actual) from all prior test weeks, each computed with its own cut-time context. For test week w, only weeks before w are used.
- **Test weeks:** Nov 24 → Dec 15. A uses its own `ctx.sd.total`. Both use the same mean (the current model total), so this isolates the SD.
- **Primary:** paired log score of the actual total under Normal(mean, SD), V1 − A. 95% CI from a bootstrap with 2,000 resamples clustered by date, seed 20261219. **Pass:** gain > 0 with CI lower bound > 0.
- **Secondary:** 50%/80% coverage.

## V1 result, Dec 19 (`v1_screen.py` → `v1_result_20261219.json`). **PASS (EXPERIMENTAL)**
- **Sample:** 1,018 games over 26 dates.
- **Walk-forward SDs:** 17.4, 17.0, 16.6 and 16.7, against A's 14.56.
- **Log score gain:** **+0.0191**, CI [+0.0068, +0.0326].
- **Coverage:** 50% interval A 0.442 → V1 0.528; 80% interval A 0.757 → V1 0.816.
- **Caveat:** the ratings are the same in-sample snapshot. Prospective residuals with freeze-time ratings will likely be *wider*, so V1 is if anything still too tight.
- **Next:** shadow-compute T1 + V1 on daily card totals, then run a forward preregistration against DK. No card change until then.

## CORRECTION, Dec 19: production does not use the fitted SD (`diag_constants.py` → `diag_constants_20261219.json`)
- The CBB card prices with **constants** from `models/cbb/cbb_pricing.py`: `sd_margin 12.5`, `sd_total 17.0`, team total `17/√2 = 12.02`, all with `sd_basis CONFIG_CONSTANT_NOT_FITTED`. The fitted `ctx.sd` that V1 beat (14.5) is **not what prices the card**.
- On the same 1,334 retro residuals:

| | constant | realized SD | 50% cov | 80% cov |
|---|---|---|---|---|
| margin | 12.5 | 10.50 | 0.569 | 0.872 (too wide) |
| total | 17.0 | 16.70 | 0.533 | 0.816 (about right) |
| team total | 12.02 | 9.87 | 0.596 | 0.885 (too wide) |

- **V1 is therefore MOOT for production:** the 17.0 constant already matches V1's 16.6–17.4. The V1 screen result stands only against the fitted-SD path.
- **Margin:** the retro residuals use in-sample ratings, which *understate* real error. "12.5 is too wide" is **not established** until prospective residuals exist.
- **Team totals, structural (D14):** the home and away residuals correlate at **ρ = 0.433**. The team-total SD `17/√2` assumes ρ = 0, but under ρ the consistent value is `17/√(2(1+ρ)) ≈ 10.1`, close to the realized 9.87. This conclusion depends on the correlation, not on rating hindsight. Any fix needs its own preregistration and the owner's go.
