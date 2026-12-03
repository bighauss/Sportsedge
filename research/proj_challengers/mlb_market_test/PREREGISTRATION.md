# PRE-REGISTRATION — MK1: K1 / HB1 vs DraftKings closing prop lines (MLB, Sep 15-27 2026)

Committed and pushed BEFORE the market comparison was run (Dec 3, 2026 CT). PAPER / 0u / NON_COUNTED.
K1 and HB1 are used exactly as pre-registered (06cbb58, de5ff1e); nothing is re-fitted for this test.

## Lines
PropLine 14-day graded props (Kaggle, CC BY 4.0), normalized read-only parquet from the odds-registry work; raw data
NOT committed. DraftKings rows only (never consensus, never another book). Per (event, player, market) take the
`close` pair: over and under at the SAME line with a quote timestamp strictly before commence
(`verified_pregame_timestamp`). Markets: pitcher_strikeouts, batter_hits, batter_total_bases.
Openers are reported separately and never mixed with closes.

## Join
Player name -> MLBAM id via the Chadwick register (ODC-By 1.0): exact match on normalized "first last" (accents and
punctuation stripped, Jr./II/III dropped) among players who appear in that game in 2026 statcast for one of the two
listed teams. 0 or >1 candidates -> UNMATCHED (counted, never guessed). Player listed but did not bat / pitch -> VOID.
Pitcher K lines are tested only for the game's actual starter; batter lines only for players in the starting nine.

## Model probability
P(over line) from the K1 / HB1 pmf for that player-game, computed walk-forward from dates strictly before the game.
DK probability = multiplicative no-vig from the close pair.

## Metrics (per market and pooled)
- Log loss and Brier of model vs DK no-vig on all matched pairs; day-block bootstrap (2,000 reps, seed 20261203) CI of
  log-loss difference (model - DK).
- Flat 1u paper bets on the side with model - DK no-vig >= 0.03 at DK's close price; ROI with day-block CI.
- Calibration slope of model on matched pairs.

## Pass criteria (pooled across the three markets; all required)
1. Log-loss difference CI entirely below 0 (model beats DK no-vig).
2. n_bets >= 100 and ROI CI lower bound > 0.
Otherwise REJECT. With only ~13 days this is a sanity check; a pass would still require prospective confirmation and
cannot promote anything.
