# How much does de-vigging change these NFL prop probabilities?

This is a retrospective, price-only audit of the two private DraftKings captures identified by the [existing NFL baseline manifest](https://github.com/bighauss/Sportsedge/blob/09a1d831238c9472266d063e2a7a379f7bc44e70/research/nfl_prop_baseline/results/nfl_prop_market_baseline_20261205.json). It does not pool DraftKings into external consensus, change frozen POWER_V1, read a grade, or fit a model. PAPER / 0u / NON_COUNTED.

## Reproduce

From the repository root, with the original named CSVs in a private directory:

```sh
python -m research.market_implied.nfl_prop_sensitivity /path/to/private/captures
SPORTSEDGE_NFL_CAPTURE_DIR=/path/to/private/captures python -m pytest -q tests/test_market_implied*.py
```

The CLI checks both SHA-256 digests before analysis and emits aggregates only. The optional regression test skips without the originals. No downloaded odds or private row-level outcomes belong in git. Nothing here assumes the file labelled “close” proves a last executable quote.

## Method and coverage

For each quoted Over/Under (or Yes/No) pair, apply the existing multiplicative, additive, power and Shin functions to the same American prices. Measure the range in percentage points as 100 × (highest fair Over probability minus lowest). An individual method failure excludes the row from all four summaries; counts remain visible. Quantiles weight each captured row once, not each game or player equally. The median averages the two central values for an even sample; p95 uses nearest rank. At an integer line the fair value from a two-sided pair is conditional on decisive settlement, not an unconditional win probability.

Of 775 CSV rows, 5 were not player props, 224 were one-sided, and 546 had a price under all four methods (484 morning / 62 prime-time). All 224 missing opposite prices were anytime TD props. Thus the 81 two-sided TD pairs describe only 81 of 305 captured TD rows. The quoted-pair count of 546 is intentionally different from the existing result-based denominator of 510 graded plus 36 unresolved. This audit never chooses rows based on player participation or final results.

| Market | Paired quote rows | Median range (pp) | 95th percentile (pp) |
|---|---:|---:|---:|
| All | 546 | 0.093 | 2.443 |
| Anytime TD | 81 | 2.148 | 3.019 |
| Passing TDs | 22 | 1.052 | 1.520 |
| Receptions | 138 | 0.461 | 1.279 |
| Completions | 22 | 0.106 | 0.336 |
| Pass attempts | 22 | 0.077 | 0.205 |
| Rushing yards | 66 | 0.047 | 0.138 |
| Receiving yards | 138 | 0.036 | 0.138 |
| Passing yards | 22 | 0.018 | 0.028 |
| Rush + rec yards | 35 | 0.019 | 0.058 |

The largest span was 3.468 percentage points. Larger spreads in the observed TD subset warrant showing sensitivity alongside those numbers; they do not justify switching de-vig methods. Four transforms of one offer are not four independent books, and their range is not a statistical confidence interval. There is no matched independent projection, Brier/log-loss comparison, fair execution price, quantified source independence, or CLV in this output.
