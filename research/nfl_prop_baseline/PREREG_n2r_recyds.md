# PREREG N2-R: receiving-yards low-forecast bin repair (shadow challenger to frozen N2)

PAPER / 0u / SHADOW. Not adopted. Frozen N2, P1R-B, the empirical-ratio pricer, and all enrolled rows and records are unchanged.

Owner go: 2026-12-12 (user, "yes": freeze for shadow logging on the Sunday Dec 13 slate). That go covers build plus forward shadow test. It does not cover adoption.

## Why
Diagnosis: `diagnosis_low_recyds_20261212/`.

N2 prices receiving yards for forecasts in [0, 10) from one ratio bin dominated by forecasts below 5. On TRAIN 2018–22, for forecasts in [5, 10):

| line | empirical P(over) | model P(over) |
|---|---|---|
| 6.5 | 0.347 | 0.048 |
| 9.5 | 0.280 | 0.040 |

## Challenger (frozen by this commit)
`n2r_recyds.py`. It is identical to N2 except that the receiving_yards ratio table uses these edges:

`REC_YDS_EDGES = (0, 2.5, 5, 7.5, 10, 15, 25, 50, 100, 200, inf)`

- The table is fit on the same TRAIN seasons, 2018–22.
- Bins from 25 up use N2's own edges and its rule for bins with under 200 rows (nearest fitted bin).
- Every bin below 25 must be fitted, or the run stops with PREREG_STOP.
- The N1 and m2 coefficients are N2's, unchanged.

## Known limitations (disclosed before any forward outcome)
- The edges were chosen after seeing the TRAIN calibration table.
- 2023–24 was then used once, as a model-vs-model holdout. No DraftKings comparison was possible there, so 2023–24 is exposed. Forward data is the only evidence.
- m2 (the depth term) was fit on 2025 using N2's table. The challenger keeps those coefficients rather than refitting them.

## Forward protocol
- For every N2 enrollment window: after the N2 push and verify, and before kickoff, run `n2r_recyds.py forward` on the same capture, receipt and N2 LOCAL file.
- Only receiving-yards rows that N2 enrolled are paired. One row per (game, player, line) with p_n2, p_n2r and DK no-vig p_market, all from the same capture.
- Commit the public JSON (no prices) before the earliest kickoff in the window. A run after kickoff refuses (PREDICTION_AFTER_KICKOFF). A missed window is recorded as missed and never backfilled.
- Settlement uses nflverse weekly stats, the same source as N2. A player with no stat row is VOID, never 0, and is counted in a census.

## Primary test
- **Stratum:** paired rows with line < 15 (low_line = true).
- **Metric:** mean log loss, with probabilities clipped to [1e-4, 1 − 1e-4].
- **Comparisons:**
  - (1) N2-R vs N2;
  - (2) N2-R vs DK no-vig.
- **Method:** a game-clustered paired bootstrap (2,000 reps, seed 20261213), one-sided, alpha = 0.05/2 for each comparison.
- **Stopping rule:** at least 150 settled low-line rows across at least 30 games, or the end of 2026 week 18, whichever comes first. No look before then except futility at 75 rows: stop if N2-R is worse than N2 on the point estimate.
- **Adoption criterion:** both comparisons pass. Even then, adoption is a separate owner decision.

## Secondary (descriptive, not tested)
- All paired receiving-yards rows.
- Brier score.
- Calibration by line bucket.
