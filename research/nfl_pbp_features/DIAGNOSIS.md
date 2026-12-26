# Why the V1 PBP families did not improve R2 (diagnosis, PAPER / 0u)

This uses only the 2019–2025 data V1 already used. Development is 2022–2024. 2025 is the
burned V1 holdout and is shown for context only. The code is `v2.py diagnose` and
`v2.py diagnose_extra`, with outputs in `diagnosis.json` and `diagnosis_extra.json`.
All Δ values are MAE(R2) − MAE(candidate), so positive means better. CIs come from a
game-clustered bootstrap.

## Bottom line
- The four families carry a **very small** amount of information that R2's own team ratings
  do not already have. That information sits almost entirely in the **offense** side.
- V1 lost accuracy for two reasons:
  1. It added defense terms that carry no residual signal.
  2. With `ridge_cov = 1` on z-scored columns, the extra terms were close to unpenalized,
     so the weekly fits chased noise.
- Even after repair, the realistic ceiling is about **+0.01 to +0.02 points** of team-score
  MAE. That is below the roughly ±0.04 CI half-width a single season can resolve.

## (a) Redundancy: residualize on R2's ratings
For every 2022–2024 team-score row, each feature was regressed on R2's own
`off[team]` and `def[opp]` ratings from that week's fit. The residual was then
correlated with R2's score error (actual − projected).

| Feature | Share explained by R2 ratings | Raw r with R2 error | Residual r [95% CI] |
|---|---|---|---|
| ed_sr off | 0.39 | +0.071 | +0.037 [−0.008, +0.086] |
| ed_sr_yds off (model-free) | 0.37 | +0.079 | **+0.049 [+0.004, +0.098]** |
| expl_pass off | 0.29 | +0.076 | **+0.050 [+0.006, +0.097]** |
| expl_rush off | 0.09 | +0.061 | +0.043 [−0.006, +0.091] |
| rz_td off | 0.33 | +0.068 | +0.037 [−0.008, +0.083] |
| proe off | 0.13 | +0.020 | −0.004 [−0.049, +0.041] |
| ed_sr / expl / rz **def** (opponent) | 0.04–0.24 | −0.015 to +0.015 | −0.034 to +0.030, all CIs span 0 |

- **Redundancy is real.** R2's ratings already explain 30–40% of the variance of the
  offense efficiency rates. That cuts the raw signal roughly in half.
- **Offense keeps a small positive residual.** It means R2 slightly under-projects teams
  whose recent offense is efficient.
- **Defense and PROE keep essentially none.**
- On 2025, ed_sr off and ed_sr_yds off show residual r ≈ +0.09 (CI above 0). The other
  features span 0 there.
- **Ceiling.** R2's team-score error has SD 9.30 and MAE 7.32. With r ≈ 0.05, the best
  possible linear correction removes r² ≈ 0.25% of the squared error. That is about 0.01
  points of RMSE or MAE.

## (b) Window and shrinkage grid (dev only)
The grid crossed 5 windows {4, 6, 10, 16, 32}, 3 shrinkage scales {0.25, 1, 4}× k, 2 forms
and 5 specs, for 150 dev runs.

- Only 6 of 150 runs had Δ > 0. The best was +0.010 (RZ, window 32), and no CI excluded 0.
- Mean Δ by window: 4 → −0.031, 6 → −0.020, 10 → −0.022, 16 → −0.023, 32 → −0.013.
  Longer windows hurt less.
- Shrinkage scale is irrelevant (−0.022 / −0.022 / −0.021). A 10-game pool already holds
  about 400 plays, so k = 25–400 barely moves the rates.
- So the window and prior were not the main problem.

## (c) Functional form: matchup sums vs raw levels (dev)
The matchup form uses one term per stat, z(team offense) + z(opponent defense allowed).

- It hurt less than the level form (mean Δ −0.018 vs −0.026), mainly because it fits fewer
  coefficients. It was still negative.
- The best matchup run was EDSR at window 6, Δ −0.002.
- Form alone does not fix it. In (a), the defense half of each matchup carries no signal.

## (d) Margin and total vs team score (dev, mean over the 30 grid runs per spec)
| Spec | Δ team | Δ margin | Δ total |
|---|---|---|---|
| EDSR | −0.009 | **+0.049** (positive in 30/30 runs) | −0.035 |
| PROE | −0.014 | −0.008 | −0.013 |
| EXPL | −0.017 | −0.033 | −0.018 |
| RZ | −0.017 | −0.024 | −0.021 |
| ALL | −0.051 | −0.048 | −0.071 |

- EDSR's information is relative. It helps *margin* consistently but hurts *total*.
- The other families do not help margin either.
- The V1 holdout EXPL margin +0.125 was not supported by dev (−0.033).

## (e) nflverse model hindsight
Two model-free twins were built:
- `ed_sr_yds`: 1st down gains ≥ 40% of yards to go, 2nd down ≥ 60%. No EPA.
- `npr`: neutral-situation pass rate (downs 1–2, |score diff| ≤ 7, quarters 1–3). No `xpass`.

| Dev, window 10 | Level Δ | Matchup Δ |
|---|---|---|
| EDSR (EPA success) | −0.010 | −0.004 |
| EDSR_YDS (model-free) | −0.003 | −0.008 |
| PROE (xpass) | −0.019 | −0.014 |
| NPR (model-free) | −0.020 | −0.011 |

- The model-free versions perform about the same.
- nflverse model hindsight is **not** what V1 was picking up, and it is not hiding a signal.
- The model-free success rate has a slightly larger residual correlation in (a), so V2 uses it.

## Follow-up grid: offense-only terms and a stronger covariate ridge (dev only, 36 runs)
- Diagnosis (a) suggested dropping defense terms and penalizing harder.
- The PBP terms got a separate ridge r ∈ {1, 10, 100}, implemented as a column scale of
  1/√r. R2's own covariate penalties are untouched.

| Layout | Window | r | Dev Δ team [95% CI] | Δ margin | Δ total |
|---|---|---|---|---|---|
| EDSR_YDS_off | 32 | 100 | **+0.019 [−0.008, +0.047]** | +0.071 | +0.005 |
| OFF3_sep | 10 | 100 | +0.018 [−0.023, +0.061] | +0.029 | +0.019 |
| OFF3_composite (one term: ed_sr_yds + expl_pass + rz_td, offense) | 10 | 100 | **+0.018 [−0.027, +0.065]** | +0.033 | +0.025 |
| V1 level EDSR | 32 | 100 | +0.018 [−0.011, +0.048] | +0.062 | +0.002 |
| V1 level ALL | 10 | 100 | −0.021 | +0.013 | −0.033 |

- Offense-only terms with r = 100 turned Δ positive in most cells.
- No dev CI excludes 0.
- About 190 dev configurations were examined in total, so the best dev Δ is inflated
  (winner's curse).

## Causes, ranked by evidence
1. **Near-unpenalized extra coefficients, and defense terms with no residual signal.** This
   is the main reason V1 was *worse* than R2.
2. **Redundancy with R2's time-decayed team ratings.** About half the raw signal is
   already in R2.
3. **Tiny remaining effect.** The ceiling is about +0.01–0.02 MAE, below what one season can
   detect.
4. The window and prior (b), the functional form (c) and nflverse hindsight (e) were
   secondary or not causes.
