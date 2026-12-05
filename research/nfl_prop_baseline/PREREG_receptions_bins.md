# Preregistration — receptions low-forecast bin fix (challenger P1R-B). PAPER / 0u / NON_COUNTED.

Committed before any P1R-B number is computed. Research only; no production or frozen file changes.
Owner direction for model development: #57, Dec 5 2026 ("60% model development and backtesting").
Adoption is NOT requested here; any adoption still needs the owner's per-item go and must beat BOTH
the current model and the market out of sample.

## Diagnosis (training data only, 2018-22; no DK row used)
#670's receptions table has one bin for forecasts in [0, 2.5). Under P1 forecasts it holds 44,406 training
rows, 76% with forecast < 0.9 (fringe players, mostly 0 catches). A player projected 1.64 catches is
priced at P(Y > 1.5) = 0.134, while the training rows with forecasts in [1.4, 1.9) went over 0.426 of
the time (n = 3,291). Other bins and receiving yards agree with the training frequencies to within 0.03.

## The one change
Receptions bin edges become (0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.5, 4.5, 6, inf): the existing edges above 2.5
are kept, and [0, 2.5) is split at round half-catches. The edges are fixed here and not tuned. Each bin
must hold >= 200 training rows (the pricer's MIN_BIN), or the run stops. Every other stat, the
projection, the training window and the pricer code are unchanged from P1R (`p1_reconstructed.py`
at 203f6d34).

## Test (k = 2 comparisons, alpha = 0.05 / 2 each, game-clustered bootstrap, seed 20261205)
Rows: every graded two-sided DK row that P1R prices (the 358 rows of
`results/p1_reconstructed_full_list_20261205.json`), plus any later captures graded the same way and
reported separately as forward.
- C1: Brier(P1R-B) - Brier(P1R) < 0, with the 97.5% CI excluding 0.
- C2: Brier(P1R-B) - Brier(market) < 0, with the 97.5% CI excluding 0.
Secondary (descriptive only): the receptions subset, log loss and calibration by decile.
A C1 pass with a C2 fail means: defect fixed, still no edge over DraftKings.
