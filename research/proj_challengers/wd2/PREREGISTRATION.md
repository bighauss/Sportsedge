# WD2 pre-registration (committed and pushed before any WD2 code runs). 2026-12-03, about 06:00 CT

PAPER / 0u / NON_COUNTED. These are challengers only; frozen `models/mlb` and the locked NFL models are untouched. No CBB data is used, so the spent CBB holdout is not touched. Nothing here is a recycled rejected experiment: MA1's walk-forward β anchor is not re-fit, and recalibration of hits/TB is not attempted because WD1 showed it does not help.
Data: local MIT-licensed sportsdataverse statcast 2023–2026, the same pipeline as K1/HB1 (`truncated_pa` excluded). The date-ordered state is updated only after each date is evaluated.

## Holdouts (declared now)
- **Primary, untouched:** the **2026 postseason** (game_type F/D/L/W, 2026-09-29..10-28). No WD-series model has ever been scored on it. Evaluation is projection-only, because there are no timestamped DK prop lines for it.
- **Secondary:** the 2025 and 2026 regular seasons. These were scored once by K1/HB1 against naive baselines and never used to fit anything here.
- **Diagnostic only (already used by MK1/MA1/WD1):** the DK closes Sep 15–27 2026. It is reported, never used for fitting or for any pass decision.
- **Fit set:** the 2024 regular season only.
- Bootstrap: day blocks, 2,000 reps, seed 20261203, at least 5 blocks.

## A. K1 component ablation (declared in WD1 as part E)
Variants, all computed from the same per-start inputs:
- V0 is full K1.
- V1 has no opponent term.
- V2 has no previous-season prior.
- V3 has no pitcher rate (opponent and league only).
- V4 sets expected BF to the league mean.
- V5 uses a Poisson shape with V0's mean.

Metric: mean log score −log p(K_obs) and the mean ladder log loss over 3.5..7.5. Each variant is reported against V0 with a CI on 2025, 2026 and the postseason. Diagnostic only.

## B. KD1: strikeout distribution width and level (the WD1 calibration finding)
KD1 is K1 plus three parameters fitted **on 2024 only**, stagewise, by maximising the mean log pmf of the observed K:
1. A k-rate multiplier c from the grid 0.90..1.10, step 0.01, with SD 4.5 and no overdispersion.
2. The BF SD from the grid 3.0..8.0, step 0.5, holding c.
3. A beta-binomial k-rate overdispersion φ from {25, 50, 100, 200, 400, ∞}, holding c and SD.

**PASS (projection)** requires both of these:
- (i) log score KD1 − K1 < 0 with CI upper < 0 in **each** of 2025 and 2026.
- (ii) the point estimate < 0 on the 2026 postseason holdout.

Also reported, without being criteria: the dispersion ratio and the mean P(over) bias. On the DK window: log loss for KD1 (independent), DK (market) and a fixed card blend 0.30·model + 0.70·DK, each separately. Edge versus DK uses the usual rule: LL CI upper < 0, at least 100 bets, and ROI CI > 0. The expected result is REJECT.

## C. HB2: new inputs for hits and total bases (the WD1 information-gap finding)
HB2 is HB1 plus the following inputs. All are free and computed from local statcast only, using strictly earlier dates. Shrinkage constants are fixed now.
1. **Starter versus bullpen split.** For slot s and PA j, the team PA index is s + 9(j−1). A PA faces the opposing starter if that index ≤ the starter's expected BF (from K1: last 10 starts plus 3 league pseudo-starts); otherwise it faces the bullpen.
   - Starter PAs use HB1's starter adjustment (log5 on hits allowed).
   - Bullpen PAs use the opposing team's season-to-date reliever hits-per-BF, shrunk to the league reliever rate with M = 1,500 BF.
2. **Pitcher handedness (platoon).** For starter PAs, compare the batter's career-to-date hit rate against that hand with the league rate for the batter's usual side against that hand. Shrink the batter-specific ratio toward the league platoon ratio with M = 500 PA, then scale the hit types by it. Bullpen PAs use multiplier 1.
3. **Park factor.** For each hit type, the home park's per-PA rate across all prior dates (both teams) divided by the league rate, shrunk toward 1 with M = 10,000 PA.
4. **Bullpen fatigue.** The opposing bullpen's pitch count over the previous 3 calendar days, as a z-score against the league mean. The bullpen hit rate is multiplied by (1 + γ·z), clipped to [0.85, 1.15], where γ comes from the grid −0.04..0.04, step 0.01, **fitted on 2024 only** with items 1–3 fixed. Leverage is not modelled; that needs a win-probability state and is deferred.
5. **Weather: not included.** Statcast has no weather. Archived observed weather is not what was known pregame, so it is not leakage-safe. A historical *forecast* source is deferred to a later pre-registration.

**PASS (projection), per target (hits, TB):**
- (i) the mean ladder log loss HB2 − HB1 < 0 with CI upper < 0 in each of 2025 and 2026.
- (ii) the point estimate < 0 on the 2026 postseason.

Each input's contribution (an ablation that drops one input at a time) is reported for 2025 and 2026, as a diagnostic. On the DK window: independent, market and fixed-blend log losses are reported separately, and edge versus DK uses the same rule as KD1.

## D. Largest-disagreement audit (MLB, DK window, diagnostic)
For the top decile of |p_model − p_dk| per market, for K1, KD1, HB1 and HB2: n, mean p_model, mean p_dk, realised over-rate, and LL model − DK. Aggregates only.

All results get reported, including nulls.
