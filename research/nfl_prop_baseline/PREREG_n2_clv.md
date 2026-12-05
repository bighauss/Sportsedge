# PREREG N2-CLV: does frozen N2 predict DraftKings' own price moves? (committed before the first Dec 6 window)

Status: PAPER / 0u. This is evaluation only: N2 (frozen d9bb4127) is unchanged and it adds no new model.

## Why
K1, H1 and H2 lost to the DK close on outcomes, but their disagreement with the earlier DK price predicted DK's
later move beyond simple reversion (H1 A2, H2 B3). Price movement is a far less noisy target than single-game
outcomes. A model whose disagreement DK later moves toward can earn closing-line value even before it beats the
close on outcomes. This is the measurable route to a validated bet.

## Data (fresh, forward only)
- N2 enrollment LOCAL records from the Dec 6–7 windows (10:40, 14:20 and 18:25 CT Sunday; 18:20 CT Monday) and
  any later weeks.
- Pairs: the same (game_id, player, market, line) in an earlier and a later window.
  - Both rows must have status PASSED_GATE_PENDING_RECEIPT or ENROLLED.
  - Ordering: earlier capture < later capture < kickoff.
- A line change between windows is counted (LINE_CHANGED) and not paired.
- p = DK no-vig over probability from the enrollment record (POWER_V1).

## Test
- Model: move = p_later − p_early = a + b_rev · (0.5 − p_early) + b_model · (p_N2 − p_early).
- Primary: b_model(N2) > 0, one-sided α = 0.05, game-clustered bootstrap (2,000 reps, seed 20261206).
- Control: the same fit with P1R-B (`p_b`), reported beside it.
- Stopping rule: ≥ 300 pairs and ≥ 30 games, or the end of the regular season (week 18). Interim results are
  EXPLORATORY. Raw LOCAL records stay local; only `n2_clv.py` output (coefficients and counts) is committed.

## What it can and cannot show
- b_model > 0 means DK moved toward N2. That supports a timing/CLV strategy to be tested next, with its own preregistration.
- It is not a profitability claim, and it does not change N2's primary forward-outcome test.
