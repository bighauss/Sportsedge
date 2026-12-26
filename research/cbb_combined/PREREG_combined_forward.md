# CBB combined challenger forward test: T1, HCA-J, TT-ρ and their combination. Preregistration (PAPER / 0u)
Committed **before** any forward outcome is known, and before the first enrolled slate (Dec 19 2026) tips off. Owner directive, Dec 19: preregister combined testing, test for interaction, and never promote on historical screens that use future-informed ratings.

## Arms
All arms are computed from the **same frozen run inputs** as the production card: freeze-time CBBD ratings, prior finals and DK quotes. Nothing after the freeze is used.
- **A, production:** the card's projection with the constants from `cbb_pricing.py` (margin 12.5, total 17.0, team total 17/√2). The card file supplies it.
- **T1, pace correction:** total −= 2.1 × (mean of prior-game *point-in-time* possession error). Each prior game's possession error is predicted from team paces using only games before that game. The correction is split evenly between the two teams' points. Margin is unchanged.
- **H, HCA-J:** margin = b·x + h·[non-neutral], where x = (eh − ea)·poss/100. b and h come from OLS on all prior finals at the freeze, using freeze ratings as the current HCA does. Total is unchanged.
- **R, TT-ρ:** team-total SD = 17/√(2(1+ρ̂)), where ρ̂ is the correlation of home and away point residuals over prior finals at the freeze. Means are unchanged.
- **C, combined:** T1 + H + R.
- **V1 is excluded:** it is moot for production, since the 17.0 constant already matches.

## Markets and scoring
- **Markets:** FG moneyline, spread and total (DK quotes on the card) and FG team totals (DK quotes on the board).
- **Probabilities:** every arm uses the production pricing formulas (Normal on margin, total and team points). Only the inputs differ.
- **Score:** binary log loss of the priced side-A probability (home or over). Pushes are excluded. Outcomes come from CBBD finals captured after tip.

## Primary tests (Holm, k = 4)
1. T1 vs A on FG totals.
2. H vs A on FG spreads plus moneylines.
3. R vs A on FG team totals.
4. C vs A on all FG rows.

- **Inference:** each test is the mean paired log-loss gain, with a 95% CI from a bootstrap with 10,000 resamples clustered by **game**, seed 20261219. Two-sided p, Holm at α = 0.05.
- **Adoption eligibility also requires beating the market:** the arm's log loss must be below the DK proportional no-vig log loss on the same rows, with the CI of (arm − DK) wholly below 0. This follows the standing rule to beat both the current model and the market.

## Interaction (secondary)
- C's gain vs A is compared with the sum of the single-arm gains on the shared rows. **Interaction = gain(C) − [gain(T1) + gain(H) + gain(R)].** It is reported with a CI and is not part of the pass.
- Also reported: T1+H without R, and per-market breakdowns.

## Stopping rule
- **One read**, at ≥ 400 graded FG total rows from ≥ 10 slate dates, or at the end of the 2026-27 regular season, whichever comes first.
- No peeking: interim files record counts only.

## Integrity
- The shadow output is private (it holds DK prices). The repo gets only the per-slate sha256 and row counts.
- A slate is enrolled only if its shadow file's mtime and the commit time precede the slate's first tip.
- No card change from this test until the read and the owner's go.
