# Preregistration V3 (draft): CPOE and fourth-down terms (research only, PAPER / 0u)

**Status: DRAFT, nothing fitted.** It was written on 2026-12-26 before any CPOE or fourth-down feature was computed or evaluated in this folder. No grep hit for `cpoe`, `fourth` or `4th` in `research/nfl_pbp_features` before this file. The draft becomes binding when it is committed *with* its runner and its dev choice, and before the confirmation run. Asked for on #687 (8099369187).

## Why these two
- V1 and V2 tested early-down SR, PROE, explosive rates and red-zone TD rate. V2 **failed** its 2026 holdout.
- CPOE and fourth-down tendencies were never evaluated. The diagnosed ceiling for PBP terms on top of R2 is about +0.01–0.02 points of team-score MAE (DIAGNOSIS.md), so **a fail is the expected outcome**.

## Candidate terms (fixed; dev picks at most one window and one shrinkage per term)
Each is a z-scored team-offense term added to R2 unchanged, through `v2.TermModel`, with per-term ridge r = 100. That is the V2 construction.

| Term | Definition (nflverse PBP columns) | Shrinkage toward the strictly prior league rate |
|---|---|---|
| C1 `cpoe_off` | mean `cpoe` on the offense's dropbacks with non-null `cpoe` | k ∈ {150, 300} dropbacks |
| F1 `go_rate_off` | `play_type ∈ {pass, run}` on `down == 4` ÷ all 4th-down plays with `ydstogo ≤ 4`, excluding the final 2 minutes of each half | k ∈ {15, 30} decisions |
| F2 `fourth_conv_off` | `fourth_down_converted` ÷ (`fourth_down_converted` + `fourth_down_failed`) | k ∈ {15, 30} attempts |

- Windows: the previous 10 or 32 team games.
- Point-in-time: plays from games dated **strictly before** the target game only.
- A missing term keeps z = 0. Coverage is reported.

## Data roles
- **Dev (choice):** 2019–2024 games, with features from 2017 on. Configurations: 3 terms × 2 windows × 2 k = 12, plus one combined C1+F1+F2 at the chosen settings. Every configuration examined is listed.
- **Confirmation (primary, one run):** 2025 REG plus 2026 REG weeks 1–15 (about 496 games).
  - These games' outcomes have been seen in earlier studies, but **never with these terms**.
  - That is a weaker holdout than unseen games, and the result will say so.
- **Prospective (secondary, reported, never used to adopt):** 2026 REG weeks 16–18 and the 2026–27 postseason, once played. That is about 61 games, too few to decide anything. PBP will be pinned by sha256 at download.

## Metric, inference, decision (as V2)
- **Primary:** team-score MAE vs R2 on the same games. Margin and total MAE are secondary.
- **Inference:** Δ = MAE(R2) − MAE(spec). Game-clustered bootstrap, B = 2000, seed 20261226. Holm correction across the at most 4 confirmation specs (C1, F1, F2, combined).
- **Adopt-candidate** only if Δ > 0, the raw 95% CI is above 0, and Holm p < 0.05. Even then it needs owner approval and the RISK_POLICY / Issue #10 gates. **R2 and `runit_nfl.py` are frozen through Week 18 and are not changed by this study.**
- **Power:** with n ≈ 496, the CI half-width is about ±0.035. A fail is the expected outcome and will be reported plainly, with no retry on these games.
