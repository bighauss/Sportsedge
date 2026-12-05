# PREREG C1: market-relative calibration challenger for card probabilities

Status: RESEARCH CHALLENGER, PAPER / 0u. Owner per-item go (#57, 2026-12-05). This is not a live change. The frozen
engine and its cards are untouched; C1 is computed beside them. Adoption would need this test passed plus
owner-specific approval.

## Question
Card rows carry the frozen model's `model_p` and the card's own no-vig `market_p` (pairs sum to 1). Does any
weight on the model improve on the market? C1(p) = market_p + w * (model_p - market_p).

## Fit (training only, done before any forward slate exists)
- Data: graded CBB card pool `graded_pool.csv` (SHA-256 3214397f…), rows with market_p and a WIN/LOSS outcome,
  slate dates 2026-11-30 … 2026-12-03 (524 rows, 84 games). The exposed Dec 4–5 cards are NOT used.
- One global w on a 0.00–1.00 grid (step 0.01), minimising log loss. Frozen result: **w = 0.00**
  (`c1_params.json`). So C1 currently equals the market.
- Chronological development check (historical, exposed, not evidence). For each date, w was fitted on the earlier
  dates and scored on that day:

  | Day | w | Log loss C1 | Log loss market | Log loss model |
  |---|---|---|---|---|
  | Dec 1 | 1.00 | 0.7161 | 0.6812 | 0.7161 |
  | Dec 2 | 0.11 | 0.6737 | 0.6751 | 0.6870 |
  | Dec 3 | 0.16 | 0.6789 | 0.6737 | 0.7281 |

  w = 0 is a legitimate result, not a tuning failure, and it will not be re-tuned on forward data.

## Forward test (untouched slates only)
- Eligible: card slates dated after 2026-12-05. Each slate needs an independent card receipt time (Drive
  createdTime of the card file). Only rows whose ESPN tip time is strictly after that receipt are scored.
- Fixed universe: every priced PROJECTION row the grader can settle. Pushes and unmatched games are counted, not
  scored. Nothing is dropped by market type.
- Primary comparisons (k = 2, α = 0.025 each), on log loss, game-clustered bootstrap (2,000 reps, seed 20261206):
  1. C1 − market. With w = 0 this is identically 0, which is reported as such.
  2. C1 − frozen model.
- Also reported: frozen model − market (the question the card cares about), Brier for all three, coverage.
- Stopping rule: decide only at ≥ 600 scored rows **and** ≥ 60 games, or on 2027-01-31, whichever comes first.
  Interim reports are labelled EXPLORATORY and are not decisions.

## Fixed-universe diagnostics (owner item 3: first-half and long shots)
These are reported on the same scored rows and are never live suppression:
- FIRST_HALF (`1H_*` bet types) vs FULL_GAME;
- LONGSHOT (price ≥ +400) vs NOT_LONGSHOT;
- BY_SPORT (CBB, CFB).

Each gets n, games, coverage share, log loss and Brier for C1, market and model, and a game-clustered CI for
model − market. One slate cannot establish persistent failure; no market is removed on this evidence.

## What would count
- C1 ≠ market (w > 0) beating BOTH the market and the frozen model at the stopping rule is the only path to a
  candidate.
- With w = 0, the honest expected outcome is: the frozen card model shows no edge over the no-vig market. Card
  value then has to come from elsewhere: line shopping, CLV timing, or a different model.
