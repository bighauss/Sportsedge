# College recalibration: diagnosis and hold-out results. PAPER / 0u

The preregistration `PREREG.md` was committed at 2026-12-26T00:58:43Z (`f2bcf146`). The hold-out
was scored once, at 2026-12-26T00:58:47Z (`cbb_holdout_results.json`). No edge is claimed. Card
weights are unchanged (CBB and CFB model weight 0). Only aggregates are published here.

## CBB (season 2027, frozen-method replica; not CBBD ratings)

### Why the model loses to DK (fit split: 2026-11-12 to 12-05, 1,016 games, 998 with DK)

| Finding | Number | Reading |
|---|---|---|
| Total MAE, model vs DK (DK games) | 14.19 vs 12.95 | about 1.2 points worse |
| Mean total bias (actual − model) | −0.89 (DK +0.41) | small. Bias is not the problem |
| Slope of actual total on projected total | **0.597** [0.501, 0.694] | projections are far too extreme |
| SD of projected total vs DK total | 13.4 vs 9.5 | same issue: too much spread |
| Bias by pace tercile (actual − model) | fast −4.9, mid −0.8, slow +3.3 | the extremes come from pace: the multiplicative pace product is not shrunk |
| Possessions bias | −1.40 | league pace is falling (P1's defect D4) |
| Margin MAE, model vs DK (non-neutral DK games) | 12.08 vs 9.59 | about 2.5 points worse |
| HCA applied / home-margin bias | 11.1 (13.6 → 10.0 over the freezes) / **−4.96** | in-sample HCA inflated by buy games (D5, H1 killed) |
| Slope of actual margin on projected margin | 1.08 [0.97, 1.18] | apart from the HCA level, the margin scale is about right |
| Margin slope by \|proj margin\| | < 5: 0.03; 5–12: 0.44; ≥ 12: 1.10 | no information in close games |
| Encompassing OLS: actual on model + DK | total 0.13 model / 0.79 DK; margin 0.05 / 0.97 | DK already holds nearly all of the model's information |
| Signal slope (actual − DK on model − DK) | total 0.115 [−0.013, 0.244]; margin 0.034 [−0.111, 0.147] | no reliable signal against DK |
| Early season (< Nov 22) vs later | margin MAE 13.10 vs 11.39 (DK 10.34 vs 9.08) | early ratings are noisier, but the gap to DK holds in both periods |
| Days since the ratings refit (0–3) | no trend | 4-day staleness is not a driver |

Stale inputs outside the replica are already documented: the live engine's box-score capture stopped at
Nov 28 until the #802 fix (D1), and CBBD ratings are not point in time (D6).

**Diagnosis:** the replica loses to DK in two ways. (1) Totals are badly over-dispersed (slope 0.6),
driven by unshrunk pace extremes. (2) Margins carry an inflated home edge (≈ −5 bias). Beyond that,
the model carries almost no information that the DK line lacks.

### Hold-out (2026-12-06 to 12-19, 441 DK games, 14 date clusters)

| Test | MAE baseline → candidate (DK) | Δ baseline − candidate [date-cluster 95% CI] | game-cluster CI | Holm p | Verdict |
|---|---|---|---|---:|---|
| LIN total | 14.758 → 14.430 (13.625) | +0.328 [+0.014, +0.725] | [−0.132, +0.784] | 0.074 | **FAIL** |
| LIN margin | 10.849 → 10.489 (9.028) | +0.359 [−0.121, +1.009] | [−0.078, +0.791] | 0.162 | **FAIL** |
| MKT total (w = 0.120) | 14.758 → 13.667 | +1.091 [+0.706, +1.522] | [+0.633, +1.547] | 0.0008 | **PASS** (repair only) |
| MKT margin (w = 0.005) | 10.849 → 9.030 | +1.818 [+1.180, +2.528] | [+1.264, +2.380] | 0.0008 | **PASS** (repair only) |

Secondary reads vs DK (not promotion reads):
- MKT total MAE minus DK: −0.042 [−0.113, +0.041]. MKT margin: −0.002 [−0.006, +0.002]. Neither beats DK.
- LIN is worse than DK: total −0.81 [−1.12, −0.42], margin −1.46 [−1.99, −0.87].
- Moneyline log loss (n = 396): DK no-vig 0.4604, MKT 0.4629, LIN 0.5189, baseline 0.5468.
  MKT − DK: −0.0025 [−0.0070, +0.0015], so MKT is not better than DK.

**Verdict:** LIN fails. MKT passes only as a repair of the replica, because with w ≈ 0.12 (totals)
and 0.005 (margins) it is essentially the DK line. That is the diagnosis restated: the best fitted
use of this model is to defer to the market. No candidate beats DK. Nothing is promoted, and nothing
changes the card's weight-0 default. PAPER / 0u.

## CFB: diagnosis from existing evidence; hold-out NO_DATA

| Finding | Source | Number |
|---|---|---|
| Model total − final | CI run 44938348354 (2026 weeks 4–12, n = 484), `PREREG_CFB_TOTALS_FIX.md` | **+5.51** (market −0.35). Model says Over 86% of the time; 47.8% went Over |
| Fixed baseline `LG_PPG = 28.0` vs realised FBS-vs-FBS points per team, weeks 4–12 | computed here from local CFBD games (no call) | 2023 26.63 · 2024 27.10 · 2025 26.40 · **2026 25.83** |
| Implied total bias from the baseline alone (2 × (28 − realised)) | same | about **+4.3** in 2026 |
| Point-in-time league PPG (candidate C1) | #426 backtest | bias falls only to **+3.28** |
| DK total − final, FBS-vs-FBS weeks 4–12 | local CFBD lines | 2023 −1.08 · 2024 −1.80 · 2025 −0.43 · 2026 −0.30 (DK slightly low, near unbiased) |
| Bowl paper run Dec 12 | prereg | model above DK in every game, mean +7.75 |

**Diagnosis:** the fixed 28-point league baseline is too high for the current scoring environment.
It explains roughly 2–4 of the +5.5 points, depending on how the baseline enters the matchup terms.
The rest comes from the additive matchup terms. Those cannot be checked without point-in-time
advanced stats.

**Hold-out: NO_DATA.** No point-in-time frozen-model projections can be rebuilt locally. Doing so needs
CFBD `/stats/season/advanced` with endWeek = W − 1 per week (about 11 calls for 2026 weeks 4–14), and
CFBD calls are barred. The Dec 19 advanced snapshot leaks into every regular-season week. The
owner-approved CFB totals replacement is C431-A, registered forward (n = 300). It is followed
exactly and not scored or refit here.

## Reproduce
```
python research/college_recal/cbb_recal.py rows --boxes cbbd_games_teams.raw.json --lines cbb_lines_s2027.json --out ROWS_LOCAL.json
python research/college_recal/cbb_recal.py diagnose --rows ROWS_LOCAL.json --out cbb_diagnosis_fit.json
python research/college_recal/cbb_recal.py fit --rows ROWS_LOCAL.json --out cbb_params.json
python research/college_recal/cbb_recal.py score --rows ROWS_LOCAL.json --params cbb_params.json --prereg research/college_recal/PREREG.md --out cbb_holdout_results.json
```
