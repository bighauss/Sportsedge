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

## Amendment R1 (2026-12-06, before any pair was scored; owner exact-code review #57 c7447929433)
The owner reproduced a defect on 28dab6aa: `pairs()` paired two synthetic rows that were still
PASSED_GATE_PENDING_RECEIPT and whose prediction (22:00Z) came after kickoff (21:05Z). **Results under the
original rules are not counted.** Binding rules from now on (`n2_clv.py` R1, `test_n2_clv.py` reproduces the case):
- Each window is LOCAL:PUBLIC:VERIFY. sha256(LOCAL) must equal PUBLIC.local_record_sha256, and git-blob(PUBLIC)
  must equal VERIFY.blob. A row counts only if VERIFY lists it as ENROLLED (server push before kickoff), with an exact
  gsis_id and 0 < p < 1. A missing or pending receipt means the row is not counted.
- Key = (game_id, gsis_id, market, line). A LOCAL file supplied twice counts once. A key repeated in one window
  with different values is CONFLICT (rejected).
- One pair per key per adjacent pair of windows in which the key was enrolled:
  early prediction < early push receipt < later capture < later kickoff, and the later row is ENROLLED.
  The same prop at different lines in both windows is LINE_CHANGED (counted).
- Bootstrap draws with a rank-deficient design are skipped and counted. More than 5% skipped withholds the interval.
- Zero verified pairs are reported as ZERO_VERIFIED_PAIRS / BLOCKED, never backfilled.
- **Capture gap (owner-confirmed):** the four existing capture windows (10:40, 14:20, 18:25 CT Sun; 18:20 CT Mon)
  each target only their own kickoff wave, so they cannot form pairs. Pairs need an additional, overlapping DK
  rendered-page snapshot of the SAME later games, taken after the earlier window's push receipt. The existing outcome
  windows stay as they are. Without overlapping snapshots, this test reports BLOCKED_NO_OVERLAPPING_CAPTURE.
- A positive b_model is not profitability, and not closing-line value unless the later snapshot is verified as the close.
