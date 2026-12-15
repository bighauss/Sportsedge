# Retrosheet starter strikeouts: retrospective benchmark

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at 20 Sunset Rd., Newark, DE 19711.

Use the pitching CSV from the authorized Retrosheet [2025](https://www.retrosheet.org/downloads/2025/2025csvs.zip) or [2026](https://www.retrosheet.org/downloads/2026/2026csvs.zip) release. This script does not download data, use market prices, or change a production model. No source rows are included here.

```sh
python -m research.mlb_starter_k.replay /path/to/2025pitching.csv --season 2025 --pitching-sha256 1c7556cf743939d396464d32a88eaee42c6264aa91520c49ffaa1a5f08eff64e
python -m research.mlb_starter_k.replay /path/to/2026pitching.csv --season 2026 --pitching-sha256 3a0a7af02432b171884574a8c9e60fc42c59d4666a419ec0662bb3578ebdb220
```

Require eight strictly prior starts. Score every start on the date before
adding any results from that date. Both arms forecast the identical eligible
regular-season starts from July 1 onward. Baseline: last eight starts' mean K.
Challenger: prior up-to-20-start K/BF multiplied by the last five starts'
mean BF. Resample paired differences by date 20,000 times with seed 1776.

| Season | Matched / attempted | Baseline K MAE | Challenger K MAE | Paired delta MAE, date-bootstrap 95% |
| --- | ---: | ---: | ---: | ---: |
| 2025 | 1,821 / 2,328 | 1.871 | 1.839 | −0.032 [−0.054, −0.010] |
| 2026 | 1,825 / 2,296 | 1.900 | 1.866 | −0.034 [−0.063, −0.005] |

This is a modest improvement over a simple baseline using retrospectively
known starters. It is not a point-in-time lineup replay or a comparison
against the approved SportsEdge model or DraftKings. The next test requires
timestamped starter confirmations and the existing model on matched games.
No pricing or promotion decision follows from these results.

### Crossed dependence sensitivity

The same fixed paired errors can also be resampled by both date and starter
using the [pigeonhole bootstrap](https://doi.org/10.1214/07-AOAS122). Each draw
independently samples dates and pitchers with replacement. An observed
date-pitcher cell receives the product of the two multiplicities; missing
cells are not imputed. The weighted mean divides by the weighted count of
matched starts, and draws with no observed cells are counted separately.
Use 20,000 draws with seed 1776 and report the percentile interval.

This is a conditional sensitivity check, not a confirmatory wild cluster
bootstrap or a correction for selecting starters after the fact. It does not
model serial correlation across nearby dates, and sparse crossed sampling
can overstate uncertainty in cell-level noise. No model is refitted in a draw.

| Season | Dates × pitchers | Matched starts | Crossed 95% sensitivity (K MAE difference) |
| --- | ---: | ---: | ---: |
| 2025 | 86 × 184 | 1,821 | [−0.0726, +0.0092] |
| 2026 | 86 × 188 | 1,825 | [−0.0814, +0.0145] |

All draws had an observed intersection. Both crossed intervals include zero
despite the original negative point estimates and date-only intervals.
