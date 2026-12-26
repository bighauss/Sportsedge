# Preregistration (draft): does the CBB four-factor leg help? (research only, PAPER / 0u)

**Status: DRAFT, nothing fitted or scored.** Written 2026-12-26 from the #687 inventory finding (8099524744). It becomes binding only when committed together with the pinned data manifest, before the confirmation run.

## Question
Every frozen CBB projection is `0.5·ratings_ppp + 0.5·matchup_ppp` (`models/cbb/sportsedge_cbb_model.py:152`). The matchup leg uses eFG, TOV, ORB, FTR and 3P with hand-set coefficients 0.018 / −0.012 / 0.005 / 0.002 / 0.25. Nothing in the tree has tested either the blend or the coefficients. **The frozen model is not edited.** Every variant is a research copy.

## Variants (fixed)
| Id | Points per possession |
|---|---|
| A (frozen) | 0.5·ratings + 0.5·matchup, unchanged |
| B | ratings only |
| C | matchup only |
| D | w·ratings + (1−w)·matchup, with w fitted on dev only, on a grid {0, 0.1, …, 1} |

Possessions, HCA and all other adjustments are unchanged, taken from the frozen model.

## Data (pinned before any look)
- **Ratings:** point-in-time Torvik-shaped snapshots with four-factor fields. A snapshot counts only if published strictly before tip. The source is the existing permitted snapshots (Rocky's daily Drive jobs, `cbb_ratings_snapshots.py`). Nothing is fetched by me.
- **Outcomes:** the existing graded CBB pool, plus ESPN finals.
- **Split:** chronological. Dev is the earlier ~60% of game dates; confirmation is the later ~40%, run once. The exact date boundary and the sha256 of every input are written into the manifest before dev.
- **The open risk, stated now:** if the point-in-time snapshots cover only a few weeks, n will be small, and the study will say "underpowered" rather than extend.

## Metric, inference, decision
- **Primary:** team-score MAE vs A on the same games. Secondary: margin and total MAE, and the error vs the DK close where a captured close exists.
- **Inference:** Δ = MAE(A) − MAE(variant). Game-clustered bootstrap, B = 2000, seed 20261226. Holm correction across B, C and D.
- **Adopt-candidate:** Δ > 0, a raw 95% CI above 0 and Holm p < 0.05. Even then this is **research only**: changing the frozen CBB model would need owner approval and the RISK_POLICY / Issue #10 gates. CBB pricing stays at 0.25 and card selection at 0.0.
- A result where B beats A, meaning the four factors hurt, is reported the same way, with no retry on the confirmation dates.
