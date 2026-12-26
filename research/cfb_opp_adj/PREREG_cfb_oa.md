# CFB challenger OA-1: opponent adjustment on game results. Preregistration (PAPER / 0u)

Committed **before** any OA-1 result was computed. Owner direction (Dec 19): CFB P0, opponent-adjusted efficiency, without forcing the model toward DK.

## Diagnosis (D9, measured before this preregistration)
The frozen CFB model blends a ratings half (CFBD `/ratings/sp`, SP+) with a "matchup" half built from **raw** season advanced stats, which are not opponent-adjusted.
- **Boise State @ Texas, Dec 19:** the ratings half has Texas by **8.9**; the matchup half has **Boise State by 4.0**. The blend plus a 2.5 HFA gives Texas by 5.0. DK has Texas −17.5.
- **Independent CFBD benchmarks (2026, free key)**, team rating difference Texas − Boise State before HFA: SP+ 8.3 · SRS 10.6 · FPI 15.4 · Elo 330 pts. All of them have Texas by more than our model does.
- **Texas Tech @ Miami:** both halves agree (2.5 to 4.3 pts), and the model (6.9) sits close to the market (−7.5).

## Hypothesis
Opponent adjustment of the same inputs reduces out-of-sample margin error compared with the unadjusted version.

## Models (one challenger, fixed)
- **A, unadjusted:** each team's offense = exponentially weighted mean points scored minus the league mean; defense = the same for points allowed. Projected home points = league mean + off[H] + def[A] + HFA/2. HFA is the mean home margin of prior non-neutral games.
- **B, OA-1:** the same inputs, but off/def/HFA are fitted jointly by weighted ridge regression on team-game scores (each game counted from both sides), as in NFL R2.
  - Half-life 120 days, ridge 8.
  - Non-FBS opponents pooled into one "FCS" team.
  - Neutral sites take no HFA.
- **Training window:** games before each week's first game, from the 2 prior seasons plus the current one.

## Screen
- **Data:** CFBD `/games` for 2023–2025 (regular season and postseason), FBS vs FBS/FCS with final scores. Test folds are each week of the **2025** season, with weekly refits.
- **Metric:** paired absolute margin error `|m − A| − |m − B|`, FBS-vs-FBS test games only.
  - 95% CI: bootstrap with 2,000 resamples, clustered by week, seed 20261219.
- Also reported (never used to pass): MAE of the closing consensus spread (CFBD `/lines`, where present) on the same games.
- **Pass:** gain > 0 with CI lower bound > 0. Otherwise **REJECTED**, with no further variants under this hypothesis.

## If it passes
- OA-1 becomes the candidate replacement for the raw matchup half, as a separate EXPERIMENTAL challenger. It needs a forward comparison against the current model and DK before any card change.
- The frozen model file is never edited.
- Advanced-stat (PPA) opponent adjustment, field-position-adjusted points per drive, opt-outs and the QB are separate later preregistrations.
