# Private replay diagnostics

PAPER / 0u. No promotion path. The December 20, 2026 board inventory in
`coverage.json` covers 12 fixtures and all 1,260 rows. The six full-game
and first-half families each have 12 paired quotes. No authenticated capture
times, pregame forecast records and linked settlements accompanied this file.
The other 451 player rows and 737 partial touchdown listings lack reciprocal
prices. NO_PRICE means no usable price pair. NO_DATA is a presence flag for
an absent family and contributes zero to the original denominator. The
player thresholds are counted under their stat families. No separate
alternate-line board was labeled. Missing metrics are unmeasured.

Run from the repository root with Python 3.11 or newer.

```sh
python -m unittest research.nfl_validation.test_private_replay
python -m research.nfl_validation.private_replay PRIVATE.csv
python -m research.nfl_validation.private_replay PRIVATE.csv --evidence PRIVATE.json
```

The optional JSON array links a single slate to pre-existing records. See
the synthetic fixture in the test for field names. Bind each forecast to the
SHA-256 of the original CSV bytes, 1-based data row, exact game label, canonical
game ID and market. Each supported family must have a single paired quote
per game. Use the original pregame selection (A, B or PASS), unconditional
side-A win and push probabilities, training cutoff, capture, forecast, kickoff
and settlement timestamps with explicit offsets. Use A, B or PUSH from a
separately verified settlement. Never infer a pregame timestamp from kickoff.
The file reader checks ordering and row identity but cannot authenticate
upstream sources or detect a backdated forecast. Keep all source files private.

Brier, log loss (floor 1e-15) and signed calibration bias compare decisive
outcomes using side A once, with proportional DraftKings probabilities.
A one-sided exact sign test measures frequency of smaller Brier error among
non-ties, adjusted conservatively over the entire listed scope. Its independence
assumption is unverified. It does not test profitability. ROI assumes equal
unit stakes for previously selected sides, pushes included. Drawdown uses
cumulative net units grouped by settlement instant. Outputs on incomplete
subsets are descriptive only. Independent chronological holdouts, verified
sources, review and approval remain outstanding.
