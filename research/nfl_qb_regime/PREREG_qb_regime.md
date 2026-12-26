# NFL challenger QBR-17: persistent non-primary-QB indicator. Preregistration (PAPER / 0u)

Committed **before** any QBR-17 result was computed. Owner go: "Approved: A, B and C" (Dec 19 2026, relayed in session). Research only.

## Why (audit D8, corrected)
The Dec 19 PHI disagreement (model SEA by 7.6, DK −11.5) is **not** a broken flag. R2's `qb_new` compares the listed starter with the team's modal starter over its **last 8** games. Joe Milton III has started PHI's last 5 games, so `qb_new = 0`.

The likely cause is that PHI's team offense rating (half-life 120 days, 4 seasons) is still mostly built from Jalen Hurts games. Once a backup has started for more than about 3 games, the model has no way to say "this is not the team's primary QB".

## Challenger (one variant, fixed)
- **QBR-17:** R2 plus one extra feature per side, `qb_alt[team]`. It is 1 when the game's listed starter differs from the team's modal starter over its previous **17** games, provided the team has at least 8 prior games; otherwise 0. The opponent's term is `qb_alt[opp]`.
- The same ridge (`ridge_cov`) applies as for R2's covariates. All other R2 settings are unchanged (`R2_CFG`).
- **Baseline:** R2 exactly as used by `runit_nfl.py`.
- **Market reference:** nflverse `spread_line` (closing; positive means home favored).

## Stage 1: design screen
- **Folds:** walk forward with weekly refits over seasons **2023–2025**, regular season plus postseason. Training uses games before each week's first game, from the previous 3 seasons (`walk_forward` convention).
- **Metric:** paired absolute home-margin error `|m − R2| − |m − QBR17|`.
  - 95% CI: bootstrap with 2,000 resamples, clustered by (season, week), seed 20261219.
- Also reported:
  - the same metric on the subset where either team has `qb_alt = 1`;
  - margin MAE for R2, QBR-17 and the closing spread;
  - the fitted `qb_alt` coefficients.
- **Passes** only if the pooled gain is > 0 **and** the CI lower bound is > 0. Otherwise QBR-17 is **REJECTED**, with no further variants this season.

## Stage 2: holdout (only if Stage 1 passes)
- **Data:** 2026 weeks 1–15 games completed before 2026-12-19, using the same procedure. These games were not inspected for this challenger.
- **Pass:** a paired gain with CI lower bound > 0, **and** QBR-17's margin MAE moves toward the closing spread's MAE.
- Even on a pass, it stays EXPERIMENTAL. Any change to the card needs the owner's sign-off. Beating the market is the bar for promotion, not for this screen.

## Not in scope
- QB-specific player-level efficiency (EPA by QB). That would be a separate preregistration.
