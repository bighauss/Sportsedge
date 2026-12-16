# PRE-REGISTRATION — CBB cross-book consensus vs DraftKings (challenger XB1)

Committed BEFORE any result was computed (Dec 3, 2026, ~00:00 CT). PAPER / 0u / NON_COUNTED. No frozen model touched.

## Hypothesis
DraftKings' pre-tip line sometimes sits away from the median line of the other US/offshore books captured in the
SAME snapshot (late, timestamped market information). When it does, the side the other books lean to is
under-priced at DraftKings.

- `consensus` = median line across non-DraftKings, non-consensus books in the same snapshot (>= 3 books required).
  It is labelled CONSENSUS, never DraftKings.
- `dev` = consensus - DK line, in DK's own line convention (home spread; total).
- Signal (spread): consensus home spread more negative than DK by >= T -> back HOME at DK's line and price;
  more positive by >= T -> back AWAY. Totals: consensus total higher by >= T -> OVER at DK; lower -> UNDER.

## Fixed parameters (chosen a priori, NOT fitted)
- Primary threshold T = 1.0 point for FG spread and FG total; T = 0.5 for 1H spread and 1H total (secondary).
- Probability model for calibration metrics: P(cover) = Normal CDF of (consensus-implied margin vs DK line) with
  sd = 11.0 (FG spread), 16.0 (FG total), 9.0 (1H spread), 10.0 (1H total) — round numbers from the published
  residual table in `wt_exp/research/cbb_market_specific` (2024-25 DK residual sds 11.03 / 16.27 / 9.16 / 9.91).
- Grading at DK's actual American price from the snapshot; pushes graded as stake returned and reported.

## Data (local research only, nothing committed)
- Lines: JDSB123/ncaam-historical-data (The Odds API pre-commence snapshots; repo has NO licence -> local research
  only). Normalized read-only parquet from the odds-registry work. Snapshots are ~5 min pre-tip: NOT certified closes.
- Results: hoopR-mbb schedules (sportsdataverse; ESPN upstream). 1H from linescores (2023+ seasons only).
- Seasons: 2021-2023 = TRAIN (reported only, nothing tuned), 2024, 2025, 2026 (Nov 2025-Jan 6 2026) = TEST.
- The spent CBB holdout (Nov 10-Dec 1, 2026, season 2027) is NOT in the data and is never loaded (guard asserts it).

## Pass criteria (all required, per market, pooled TEST seasons)
1. n_bets >= 200.
2. ROI at DK price > 0 AND day-block bootstrap (2,000 reps, seed 20261203) 95% CI lower bound > 0.
3. ROI > 0 in at least 2 of the 3 TEST seasons.
4. On the selected bets, consensus-based probability has lower log loss than DK's own no-vig probability.
Otherwise: REJECT (reported as a null). A pass is still PAPER-only: it needs prospective, timestamped confirmation.

## Secondary (exploratory, cannot pass on its own)
- MAE of consensus line vs DK line as a predictor of the realized margin / total, all matched games.
- Threshold sweep T in {0.5, 1.0, 1.5, 2.0} reported for transparency only.
