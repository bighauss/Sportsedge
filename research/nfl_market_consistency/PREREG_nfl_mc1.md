# PREREG MC1: NFL DraftKings cross-market consistency (forward)

Status: **PAPER / 0u**. Research only. This file is written and committed **before** any Dec 6, 2026 capture arrives.
Authority: owner go on 2026-12-06. The owner's direction is that the biggest opportunity may be where DK prices related markets inconsistently, rather than trying to beat its whole game projection.
Exploratory precedent: CBB TT consistency (`research/dk_edge_hunt/tt_consistency.py`). There, 4 of 21 games were flagged, and the result was not validated.

## Rows
- Use DK rendered-page captures only, from the Drive folder, with a receipt (Drive `createdTime`).
  - Every comparison is made **within one capture file**. Prices from different times are never mixed.
  - The capture must come before kickoff, and this prereg commit must come before the capture.
- Use whatever markets the file contains. A family whose markets are missing records `NO_DATA` for that game and is never imputed.
- De-vig uses power as the primary method. Multiplicative and Shin are reported as a sensitivity check, and the verdict is taken from power.

## Families (k = 3; α = 0.05/3 each)
1. **TT-SUM.** Compare the home team-total line plus the away team-total line with the game total line.
   - Flag a game when |TT_home + TT_away − total| ≥ 1.5 points.
   - Implied side: if the team totals sum higher than the game total, the implied side is game OVER. If lower, it is UNDER.
2. **ML-SPREAD.** Compare the no-vig home moneyline probability with the spread-implied probability.
   - Spread-implied probability: `Φ(−home_spread / 13.352)`. The 13.352 is the L1 TRAIN margin SD, frozen at `27868628`.
   - Flag when |diff| ≥ 0.04.
   - Implied side: the moneyline side that is cheaper relative to the spread-implied probability.
3. **LADDER.** Use alternate spreads and totals.
   - Flag (a) a **monotonicity violation**: a less likely outcome priced as more likely, after no-vig, for two-sided rungs; one-sided rungs use raw prices.
   - Flag (b) a **main line off its ladder**: the main line's no-vig probability is more than 0.04 away from the linear interpolation between its two adjacent alternate rungs.
   - Implied side: the side the ladder makes cheaper.

## Outcome and statistic
- For each flagged implied side, record `y` (1 = win, 0 = loss). Pushes are void.
- Statistic: mean(y − p_novig_DK), where p_novig_DK is the price of that leg in the **same** capture.
  - Game-clustered bootstrap: 2,000 reps, seed 20261206. One-sided test that the mean is above 0.
- Secondary (descriptive): CLV of the implied side against the latest pre-kickoff DK capture of the same game.
  - This may include the 11:40 CT `*_noon_close*` file **for MC1 only**. This does not change N2, whose rules are unchanged.
- **Stopping rule:** 100 flagged rows per family, or after week 18 of the 2026 season, whichever comes first.
  - A family short of 100 is reported as UNDERPOWERED, with its count. It is not extended.
- Exploratory runs on earlier captures (Nov 29, Dec 1, Dec 3) may be reported. They can never count toward validation.

## Recording
- Thresholds and the SD are fixed above. A capture with no game-line, team-total or alternate markets records NO_DATA per family.
- Public files hold counts and flags only. Files with prices stay local.
- A failed family stays retired.

## Amendment A1 (2026-12-06, ~14:53Z; still before any Dec 6 capture exists in Drive)
- **What changes.** ML-SPREAD stops using `Φ(−home_spread/13.352)`. It now uses the typical market mapping from spread to no-vig moneyline.
  - Source: nflverse closing lines, 2018–2022 REG, n = 1,311 (NFLVERSE_NOT_DRAFTKINGS).
  - For each half-point spread with at least 20 games, the mean no-vig home ML probability is used (24 table points).
  - Elsewhere a logistic fit applies: logit p = b0 + b1·s + b2·s³.
  - Both are frozen in `results/ml_spread_map_A1.json`. Each flag records whether it used the table or the logistic fit.
- **Why.** The normal mapping ignores key numbers. Against 2018–22 closes it is off by 3–4 points of probability at spreads of ±7 and −10, which would trip the 0.04 threshold systematically. MC1 asks whether DK departs from its **own usual** pricing relationship, not from an idealized normal curve.
- **What does not change.** All thresholds stay as they are (TT 1.5 pts, ML 0.04, LADDER 0.04), as do the families, k = 3, the statistic, the bootstrap and the stopping rule.
- **Scorer.** `mc1.py` (flag / score), with tests in `test_mc1.py`.
  - Exploratory dry run on the Dec 1 Tuesday-early capture: TT_SUM evaluated 14 and flagged 2 (both UNDER, gap −1.5); ML_SPREAD evaluated 14 and flagged 0; LADDER had no data (no alternate lines captured).
  - The dry run is not evidence.
