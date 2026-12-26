# Preregistration V2: repaired PBP specs on a fresh 2026 holdout (research only, PAPER / 0u)

Written and committed **before** any 2026 play-by-play is downloaded and before any 2026
projection or score is examined. V1 (`PREREG.md`, `RESULT.md`) failed. The repairs follow
`DIAGNOSIS.md` and were chosen on **development 2022–2024 only**. This holdout runs once.
If it fails, the study stops: there will be no iteration on 2026.

## Specs (fixed)
Both specs are R2 unchanged (`R2_CFG`, 3 prior seasons, weekly walk-forward refit) plus one
z-scored PBP term. The z mean and SD come from each fit's training rows. Each term has its
own ridge penalty **r = 100**, implemented as a column scale of 1/√r under R2's
`ridge_cov = 1`, so R2's own covariate penalties are unchanged. Shrinkage k is the V1 value
(scale 1.0) toward the strictly-prior league rate.

| Spec | Term | Window |
|---|---|---|
| **S1** | z(`ed_sr_yds`, team offense). Model-free early-down success: 1st down gains ≥ 40% of `ydstogo`, 2nd down ≥ 60%, on `play_type in {pass, run}`. Shrinkage k = 100 plays. | previous 32 team games |
| **S2** | z(`ed_sr_yds` off) + z(`expl_pass` off) + z(`rz_td` off), one composite term for the team's offense. k is 100, 100 and 15 respectively. | previous 10 team games |

The code is `v2.TermModel` with `v2.OFFENSE_TERMS["EDSR_YDS_off"]` and
`v2.OFFENSE_TERMS["OFF3_composite"]`. The point-in-time rule is unchanged: a feature uses
only plays from games dated strictly before the target game.

**Evidence behind the choice (dev 2022–2024, n = 854).**
- S1: Δ +0.019 [−0.008, +0.047].
- S2: Δ +0.018 [−0.027, +0.065].
- About 190 dev configurations were examined, so these are winner's-curse-inflated.
- On the burned 2025 holdout, computed after the choice was made and for context only,
  S1 scored +0.020 [−0.039, +0.077] and S2 +0.006 [−0.098, +0.109].

## Fresh holdout
- **Games:** the 2026 regular season, weeks 1–15, completed games only (both scores
  present) in the pinned `games.csv`. That is nflverse `schedules/games.csv`, sha256
  `92f0caa1…d5996ba0`, captured 2026-12-26 00:36 UTC, already in `MANIFEST.json`.
- **What has been seen:** only the 2026 rows were opened, and only to count schedule
  rows (272 REG rows, max week 18). No 2026 score or projection has been examined.
- **PBP:** nflverse `pbp/play_by_play_2026.parquet`, downloaded after this commit. Its
  sha256 is pinned in `MANIFEST_V2.json` at download time.
- **Training rows:** games dated before each 2026 week's first kickoff, from seasons
  2023–2026, with 2026 rows limited to REG weeks ≤ 15. Features come from 2019–2026 plays.
- A game missing PBP features keeps z = 0. Coverage is reported.

## Metric, inference, decision
- **Primary:** team-score MAE, with two rows per game, vs the R2 baseline on the same games.
  Margin and total MAE are reported as secondary.
- **Inference:** Δ = MAE(R2) − MAE(spec). Game-clustered bootstrap with B = 2000 and seed
  20261226. Two-sided bootstrap p = 2·min(P*(Δ* ≤ 0), P*(Δ* ≥ 0)), floored at 1/B.
- **Holm** correction across S1 and S2.
- **Adopt-candidate** only if Δ > 0, its raw 95% CI excludes 0 on the positive side, and its
  Holm-adjusted p < 0.05. Otherwise the verdict is **not adopted**. An adopt-candidate still
  needs owner approval and the RISK_POLICY / Issue #10 gates before any change to R2 or
  `runit_nfl.py`. This study changes no official model.
- **Power, stated in advance:** about 220–240 games, so the expected CI half-width is about
  ±0.04–0.06. The diagnosed ceiling is +0.01–0.02. A **fail is the expected outcome**
  even if the signal is real. A fail will be reported plainly, not retried on 2026.
