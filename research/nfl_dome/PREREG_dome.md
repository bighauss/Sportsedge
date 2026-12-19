# NFL challenger DOME: indoor scoring term on R2. Preregistration (PAPER / 0u)

Committed **before** any result was computed. Research only. Authority: the owner's Prompt 6 feature-ablation directive (Dec 19). The prompt came from an owner-supplied chart (FantasyPoints, nflverse + NOAA, 2001–2026): "Dome / Closed Roof: team scoring +4.1%".

## Why
R2 uses `indoor` only to switch off its wind and cold terms. It has no indoor scoring term. Team offense and defense effects already absorb each team's *home* venue, so the open question is whether an explicit term adds anything out of sample.

## Ablation (Prompt 6 A/B; one variant)
- **A:** R2 exactly as in `runit_nfl.py`.
- **B:** R2 plus a feature `dome = 1[roof in {dome, closed}]` on both team-score rows of the game, with the same ridge as the other covariates.
- **C:** not run. R2 has no clearly redundant dome-correlated feature to remove.

## Screen
- **Folds:** walk forward with weekly refits over 2023–2025 (`walk_forward` convention, previous 3 seasons).
- **Primary metric:** paired absolute **total** error `|T − A| − |T − B|`.
  - 95% CI: bootstrap with 2,000 resamples, clustered by (season, week), seed 20261219.
- Also reported: margin MAE for A and B, total MAE of the closing `total_line`, the fitted dome coefficient, and the paired gain on indoor games only.
- **Pass:** pooled gain > 0 with CI lower bound > 0. Otherwise **REJECTED**, with no further variants.
- **Holdout (only on a pass):** 2026 games before 2026-12-19, with the same rule.
