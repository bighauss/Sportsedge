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

## Amendment A2 (2026-12-06, ~15:08Z; still before any Dec 6 game-line capture exists in Drive)
This amendment answers the independent review on #57 (comment 7459502185) and the owner's decision of the same day.

1. **Integrity (fail closed).** `flag` now requires a receipt.
   - The receipt's SHA-256 must equal the file's, and its book must be DraftKings. Either failure stops the run.
   - For each game, every row needs a parseable `capture_time_ct`, read on the receipt's `capture_date` (CT). The latest row time and the receipt time must both be before kickoff, which comes from the nflverse schedule.
   - Quote skew within a game must be 30 minutes or less.
   - A game that fails any of these is QUARANTINED, with the reason recorded. It is never scored.
2. **Duplicates.**
   - Identical duplicate quotes collapse into one.
   - Conflicting duplicates (same market and side, different line or price) quarantine that game's family.
   - In `score`, each (game, family, kind, market, side, line) counts once, from the **first** qualifying capture. The power count uses distinct games, which are reported.
3. **De-vig sensitivity.** Every flag carries power, multiplicative and Shin no-vig probabilities.
   - The verdict uses power. Multiplicative and Shin are reported beside it, and a family whose sign flips across methods is reported as DEVIG_SENSITIVE.
4. **LADDER direction and noise.**
   - A monotonicity violation now produces **both** cheap legs. For totals: OVER at the lower rung and UNDER at the higher one. For spreads: HOME at the higher home line and AWAY at the lower one.
   - The violation must exceed 0.01 in no-vig probability, or 0.02 for raw prices.
   - Ladders with one-sided rungs use raw implied prices, both for the flag and for p. That is conservative, because the vig is left in.
   - MAIN_OFF_LADDER is tested only when the bracketing rungs are at most 1 point apart. It is never tested across ±3 or ±7 on spreads; those cases are recorded as LADDER_MAIN_NOT_TESTED_WIDE_OR_KEY.
5. **TT-SUM juice control.**
   - Each line becomes an implied mean: line + SD·Φ⁻¹(p_over, no-vig power). The SDs are the frozen L1 values: 13.855 for the total and 9.619 for a team total.
   - The gap is (μ_TT_home + μ_TT_away) − μ_total. Discrete score distributions are not modeled.
   - TT-SUM is **a hypothesis only**. Its flags measure model-implied gaps, not proven mispricing.
   - Under the juice-controlled rule, both exploratory Dec 1 flags disappear: 0 of 14 games. The A1 dry run's 2 flags were juice artifacts.
6. **Inference.**
   - The p-value comes from a **centred** game-cluster bootstrap under H0 (mean y − p = 0): p = (#{bootstrap mean of centred values ≥ observed} + 1)/2001, one-sided, with α = 0.05/3.
   - The scorer also reports win rate and flat-1u **ROI at the captured DK price**.
7. **Wording correction.** A1's mapping is a **historical nflverse market benchmark (NFLVERSE_NOT_DRAFTKINGS)**, not "DK's own pricing relationship". The benchmark itself is unchanged.
8. **CLV removed** (owner, 2026-12-06: CLV is no longer a SportsEdge requirement). The secondary CLV measure above is dropped, including its use of the noon-close file. MC1 adds no closing-line captures.

Unchanged: the families, k = 3, the thresholds (TT 1.5, ML 0.04, LADDER 0.04), the statistic, the stopping rule of 100 deduplicated flagged rows per family or week 18, and the retirement of a failed family.
- **A2 item 6, addendum (same commit window, before any data):** no p-value is reported for a family with fewer than 20 distinct scored games (`NOT_TESTED_FEW_GAMES`). With so few games the centred bootstrap is degenerate.

## Amendment A3 (2026-12-06, before 15:30Z; before any Dec 6 game-line capture exists)
This amendment answers the independent probe on #57 (comment 7459667279). Receipt chronology now fails closed.
- **Receipt time.** `file_receipt_utc` is required and must be a timezone-aware ISO-8601 value. Missing or naive → RECEIPT_TIME_MISSING_OR_NAIVE.
- **Capture date.** `capture_date` must equal the receipt's calendar date in CT.
- **Chronology, per game.** `max(row time) ≤ receipt < kickoff`.
  - A row after the receipt → ROW_AFTER_RECEIPT. A receipt at or after kickoff → NOT_PRE_KICKOFF. Both quarantine the game.
  - If a row UTC column exists (`capture_time_utc`/`captured_at_utc`), it must agree with the CT time to within 90 seconds. Otherwise → ROW_UTC_CT_MISMATCH.
  - A row `book` column, if present, must say DraftKings.
- **Game match.** The game must match exactly one nflverse game for that home/away pair, within capture_date to capture_date + 8 days. Otherwise → NO_UNIQUE_GAME_MATCH. Flags carry the nflverse `game_id`, and scoring joins on it.
- **Counted runs.** These require Drive metadata for the file, fetched independently from the Drive API. Its `id` must equal the receipt's `drive_file_id`, its `createdTime` must equal `file_receipt_utc`, and its `fileSize` must equal the local size.
  - The receipt must also come after **2026-12-06T15:30:00Z**, an upper bound on this amendment's commit time. Otherwise → CAPTURE_NOT_AFTER_PREREG.
- **Exploratory runs.** These are labelled `PAPER_0U_MC1_EXPLORATORY_NOT_COUNTED`, and `score` refuses them.
- **Unchanged:** everything else in A1 and A2. There are 19 tests.
