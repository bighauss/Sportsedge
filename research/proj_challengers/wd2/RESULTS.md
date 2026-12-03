# WD2 results (PAPER / 0u / NON_COUNTED)
Pre-registered in `9c0a0ba`, which was pushed before any WD2 code existed. The code and the run came afterwards, Dec 3 2026, about 06:00 CT.
- Fit set: 2024 regular season only.
- Test sets: the 2025 and 2026 regular seasons, plus the untouched 2026 postseason (game types F/D/L/W). Postseason games are predicted but never update the model state.
- The DK window (Sep 14–27 2026, verified-pregame closes) is a diagnostic only.
- Confidence intervals are 95% day-block bootstraps (2,000 reps, seed 20261203).
- Aggregate outputs: `kd1_results.json`, `hb2_results.json`.

Sanity checks:
- V0 reproduces published K1: 2025 MAE 1.8148, the same as K1.
- The HB1 arm reproduces published HB1 ladder log loss: 2025 hits 0.59107, TB 0.6038.

## A. K1 ablation (log score; positive = worse than V0)
| variant | 2025 Δ [CI] | 2026 Δ [CI] | post-2026 Δ (n=80) |
|---|---|---|---|
| V1 no opponent K% | +0.0158 [+0.011, +0.020] | +0.0084 [+0.004, +0.012] | +0.072 |
| V2 no prev-season prior | +0.0147 [+0.011, +0.019] | +0.0129 [+0.009, +0.017] | −0.014 (CI spans 0) |
| V3 no pitcher K% | +0.0699 | +0.0707 | +0.021 (CI spans 0) |
| V4 league-mean BF | +0.0184 | +0.0461 | +0.130 |
| V5 Poisson | +0.0003 (CI spans 0) | +0.0016 [+0.0009, +0.0022] | +0.006 (CI spans 0) |

Every K1 input earns its place. Pitcher K% matters most, then BF. Binomial-over-BF is a little better than Poisson in 2026.

## B. KD1 (width/level fix for strikeouts)
- The fit on 2024 (n=4,858) chose c = 0.98, BF_SD = 5.5 (was 4.5), and φ = ∞, so the beta-binomial was not selected.
- Log-score change vs V0: 2025 −0.0034 [−0.0057, −0.0010]; 2026 −0.0059 [−0.0084, −0.0035]; post-2026 −0.035 [−0.058, −0.011].
- Verdict: **PASS (projection only).**
- Dispersion ratio, V0 → KD1: 2025 1.089 → 1.012; 2026 1.067 → 0.984; post 1.21 → 1.08.
- Mean of observed minus predicted K: 2025 −0.057 → +0.040; 2026 −0.185 → −0.088.
- On the 5-line ladder log loss, KD1 is flat in the regular seasons (CIs span 0) and better in the postseason (−0.008 [−0.014, −0.002]).

DK window, strikeouts (n=307):
| | independent LL | DK LL | 0.3/0.7 blend LL | indep − DK [CI] | blend − DK [CI] | 3pp paper bets |
|---|---|---|---|---|---|---|
| V0 (K1) | 0.7403 | 0.6860 | 0.6943 | +0.054 [+0.032, +0.079] | +0.008 [+0.003, +0.014] | n=230, ROI −9.1% |
| KD1 | 0.7344 | 0.6860 | 0.6937 | +0.048 [+0.029, +0.070] | +0.008 [+0.003, +0.013] | n=227, ROI −13.9% |

KD1 cuts the overprediction bias, from +3.3 points to +1.2 points P(over), but it is still clearly worse than DK. Blending does not beat DK either. **No market or edge claim, and no promotion.**

## C. HB2 (hits / TB: starter-bullpen split, platoon, park, bullpen fatigue)
γ fitted on 2024 = 0.03. The objective was flat: 0.594710 at γ=0 against 0.594670 at γ=0.03.

| target | 2025 HB2 − HB1 [CI] | 2026 HB2 − HB1 [CI] | post-2026 (n=720) | verdict |
|---|---|---|---|---|
| hits ladder LL | −0.00059 [−0.00097, −0.00020] | −0.00044 [−0.00080, −0.00010] | −0.00098 | **PASS (projection only)** |
| TB ladder LL | −0.00056 [−0.00088, −0.00021] | −0.00043 [−0.00074, −0.00011] | −0.00164 | **PASS (projection only)** |

The gains are real but small, about 0.1% of log loss.

Per-input contribution (drop the input, minus HB2; positive means the input helps), 2025 / 2026:
- Starter/bullpen split: hits +0.00063 / +0.00063; TB +0.00055 / +0.00044. All CIs are above 0. **This helps.**
- Park factor: hits +0.00042 / +0.00038; TB +0.00030 / +0.00031. All CIs are above 0. **This helps.**
- Platoon (M=500): hits −0.00014 / −0.00022, with CIs below 0. **This hurts.** TB is −0.00008 / −0.00010, with CIs reaching about 0.
- Bullpen fatigue: about 0 in both years. **Null.**

A refit without platoon would be post hoc. It needs a new pre-registration before anyone can claim it.

DK window, independent / DK / blend:
| | hits (n=2,996) | TB (n=704) |
|---|---|---|
| HB1 independent − DK | +0.0029 [−0.0008, +0.0070] | +0.0049 [−0.0002, +0.0103] |
| HB2 independent − DK | +0.0030 [−0.0005, +0.0063] | +0.0020 [−0.0026, +0.0074] |
| HB2 blend − DK | −0.0002 [−0.0012, +0.0007] | −0.0001 [−0.0015, +0.0015] |
| HB2 3pp paper bets | n=1,701, ROI −4.4% | n=327, ROI −5.6% |

Neither the independent nor the blended HB2 beats DK. **No edge.**

## D. Top-decile disagreement audit (DK window)
| model / market | n | mean p_model | mean p_DK | realised over | LL model − DK |
|---|---|---|---|---|---|
| K1 strikeouts | 30 | 0.726 | 0.500 | 0.433 | +0.364 |
| KD1 strikeouts | 30 | 0.654 | 0.493 | 0.333 | +0.294 |
| HB1 hits | 299 | 0.584 | 0.513 | 0.525 | −0.004 |
| HB2 hits | 299 | 0.597 | 0.518 | 0.512 | +0.004 |
| HB1 TB | 70 | 0.390 | 0.439 | 0.386 | +0.027 |
| HB2 TB | 70 | 0.391 | 0.429 | 0.357 | +0.019 |

When the strikeout models disagree most with DK, the model leans toward the over, and DK is right. For hits and TB, the top-decile disagreements are roughly a coin flip between model and book.

## Bottom line
- KD1 and HB2 both pass their pre-registered projection tests on untouched holdouts.
- Neither shows any evidence against the DK market.
- Nothing is promoted, and nothing is wagered (0u).
- Weather and leverage remain excluded or deferred, for the reasons given in the pre-registration.
