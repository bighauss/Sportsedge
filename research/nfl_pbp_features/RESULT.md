# Result: play-by-play team analytics as R2 covariates (PAPER / 0u, projection accuracy only)

**Verdict: not adopted.** None of the four feature families, and not all four together,
improves R2's out-of-sample team-score MAE on the 2025 holdout. Every 95% CI spans 0, and
every Holm-adjusted p is 1.0. On 2022–2024 development, every candidate was slightly
*worse* than R2. R2 and `runit_nfl.py` are unchanged.

This is projection accuracy only. It uses no odds and no DraftKings data, and makes no
claim about betting edge.

## Provenance and timeline (UTC)
| Step | Commit | Time |
|---|---|---|
| PREREG.md + MANIFEST.json | `7f69439` | 2026-12-26 00:38:13 |
| features.py, evaluate.py, tests (no evaluation run yet) | `3829cdb` | 2026-12-26 00:39:56 |
| First evaluation: dev 2022–2024, started | — | 2026-12-26 00:39:59 |
| Dev results committed | `ff23f3e` | 2026-12-26 00:40:20 |
| Holdout 2025 run (once), started | — | 2026-12-26 00:40:22 |

- Data comes from the nflverse-data release assets captured 2026-12-26 00:36 UTC, with
  each sha256 pinned in `MANIFEST.json`. `evaluate.py` verifies every hash before running.
- Every R2 game in 2022–2025 had PBP features (coverage 1.0).
- No deviations from PREREG.md.

## Holdout 2025 (n = 285 games, 570 team scores; all game types)
Δ = MAE(R2) − MAE(candidate). Positive means the candidate is better. The CI is a
game-clustered bootstrap (B = 2000, seed 20261226).

| Hypothesis | Team-score MAE R2 → cand | Δ team | 95% CI | Holm p | Δ margin [CI] | Δ total [CI] | Adopt |
|---|---|---|---|---|---|---|---|
| EDSR | 7.510 → 7.488 | +0.022 | [−0.079, +0.122] | 1.00 | +0.051 [−0.130, +0.228] | +0.083 [−0.122, +0.290] | no |
| PROE | 7.510 → 7.516 | −0.006 | [−0.034, +0.021] | 1.00 | +0.025 [−0.030, +0.081] | +0.007 [−0.050, +0.060] | no |
| EXPL | 7.510 → 7.563 | −0.053 | [−0.159, +0.053] | 1.00 | +0.125 [−0.093, +0.340] | −0.030 [−0.233, +0.178] | no |
| RZ | 7.510 → 7.533 | −0.023 | [−0.108, +0.064] | 1.00 | −0.073 [−0.243, +0.107] | +0.013 [−0.172, +0.202] | no |
| ALL | 7.510 → 7.567 | −0.057 | [−0.197, +0.079] | 1.00 | −0.006 [−0.274, +0.272] | +0.066 [−0.200, +0.353] | no |

Margin MAE for R2 on the holdout is 10.174, and total MAE is 10.618.

**Holdout ablation (descriptive).** Δ is MAE(ALL minus family) − MAE(ALL), so positive
means the family helps inside ALL:

| Family | Δ | 95% CI |
|---|---|---|
| EDSR | −0.000 | [−0.059, +0.055] |
| PROE | −0.014 | [−0.034, +0.004] |
| EXPL | −0.045 | [−0.116, +0.026] |
| RZ | −0.007 | [−0.056, +0.043] |

## Development 2022–2024 (n = 854 games; descriptive)
| Hypothesis | Δ team [95% CI] | Δ margin | Δ total |
|---|---|---|---|
| EDSR | −0.010 [−0.051, +0.032] | +0.045 | −0.013 |
| PROE | −0.019 [−0.042, +0.004] | +0.003 | −0.018 |
| EXPL | −0.024 [−0.077, +0.029] | −0.050 | −0.067 |
| RZ | −0.017 [−0.060, +0.027] | −0.034 | −0.020 |
| ALL | −0.068 [−0.137, −0.000] | −0.084 | −0.090 |

R2's team-score MAE on dev is 7.323. ALL was marginally *worse* than R2 on dev (raw
p = 0.05, Holm p = 0.25).

## Reading
- R2's time-decayed team offense and defense effects already absorb what these rolling
  rates measure. Adding them as extra covariates mostly adds variance.
- EDSR shows a small positive point estimate on the holdout (+0.022), but it was negative on
  dev, and both CIs span 0. This is noise, not a signal.
- EXPL's +0.125 holdout margin point estimate sits beside a worse team-score MAE, and its CI
  spans 0.
- Caveats from PREREG still apply. nflverse `xpass` and `success` come from models fit on
  multi-season data, which favors the candidate, and the candidate still did not win.
  R2's QB flag uses the actual starter.
- Personnel and usage adjustments, already tested worse on 823 games, were not rebuilt.

## Reproduce
```
python3 evaluate.py DATA_DIR --split dev results_dev.json
python3 evaluate.py DATA_DIR --split holdout results_holdout.json
```
`DATA_DIR` must hold the files listed in `MANIFEST.json` with matching sha256. The run takes
about 17 seconds.

In `ablation_vs_all` inside the JSON, the field `mae_r2` holds the "ALL minus family" MAE,
and `mae_cand` holds the ALL MAE.
