# NBA player-prop opportunity replay

**PAPER / 0u.** This replay measures next-game forecast error conditional on a
player appearing. It uses fixed forecast rules and data from earlier game dates.

## Results

Mean absolute error (lower is better), on the same player-games for all four
forecasts within each row.

| Season | Stat | Player-games | Opportunity | Season average | Last five | Neutral boxscore rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2023–24 | Points | 23,605 | **4.6351** | 4.6609 | 4.7836 | 4.6815 |
| 2024–25 | Points | 23,455 | **4.7056** | 4.7160 | 4.8601 | 4.7428 |
| 2025–26 | Points | 23,728 | **4.6576** | 4.6979 | 4.8226 | 4.6897 |
| 2023–24 | Made threes | 23,605 | 0.8709 | **0.8682** | 0.9026 | 0.8825 |
| 2024–25 | Made threes | 23,455 | 0.9075 | **0.9019** | 0.9462 | 0.9187 |
| 2025–26 | Made threes | 23,728 | 0.9030 | **0.9003** | 0.9382 | 0.9112 |

The points candidate had the lowest MAE and RMSE in all three seasons.
Pooled MAE was 4.6660 versus 4.6916 for the season average, a difference of 0.0256
points per player-game. The season average had the lowest MAE and RMSE for
made threes every season. Points merits an independent shadow test. Retain the
season average as the benchmark for threes.

| Remaining comparison | Required input |
| --- | --- |
| Assists | Historical player-game potential assists |
| Rebounds | Historical player-game rebound chances |
| PRA | Both tracking feeds on a common player-game cohort. The implemented comparison scores the mean only. A joint distribution requires separate validation. |
| DraftKings | Historical, two-sided pre-tip quotes on exact player ID, event ID, stat and line. This run had zero matching quote pairs. |

## Inputs and forecasts

The [hoopR/ESPN archive](https://github.com/sportsdataverse/hoopR-nba-data/tree/e4a0559bf034cdcea9f896889bdfbeb4fab0bf61/nba/player_box/parquet)
contained 1,230 regular-season games per year after removing All-Star games
and the NBA Cup championship. The converter verifies each source hash and
records incomplete rows on stderr. It quarantined 80 rows flagged as played
with missing boxscore fields and 33 rows with missing player IDs. Across all
three seasons, 79,431 appearances had usable boxscores and 70,788 had enough
history for the paired shooting comparisons.

The target game and immediately preceding Eastern calendar date are excluded.
Each player's forecasts start after five earlier appearances in that season.
The candidate multiplies trailing attempt or chance rates by earlier
season-to-date conversion and trailing projected minutes. It uses rates from
up to ten appearances and the mean minutes from five. Points sum expected
two-point, three-point and free-throw makes with their scoring weights.
The neutral boxscore baseline calls the existing SportsEdge prop mean with
these same minutes and trailing realized per-minute rates, with neutral
pace, opponent and usage inputs. It benchmarks rate construction. A historical
archive of the full context-adjusted SportsEdge forecast was unavailable.

This is retrospective finished boxscore data. The two-calendar-day separation
controls the replay by game date. Original publication versions, historical
availability and the sportsbook-offered cohort are unverified. The replay
includes every appearing player with sufficient prior history, including
very low minutes. The table describes forecast error and does not establish
an edge, statistical significance, or prospective calibration.

## Reproduce

Run from the repository root with Python 3.12 and pyarrow 26.0.1 available for
the archive converter. The replay itself uses the standard library.

```sh
set -e
mkdir -p /tmp/nba-hoopr
for year in 2024 2025 2026; do
  curl -fLsS "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-data/e4a0559bf034cdcea9f896889bdfbeb4fab0bf61/nba/player_box/parquet/player_box_${year}.parquet" \
    -o "/tmp/nba-hoopr/${year}.parquet"
done
python research/nba/prepare_hoopr_boxscores.py /tmp/nba-hoopr > /tmp/nba-hoopr/boxscores.csv
python -m models.nba.prop_opportunity_replay /tmp/nba-hoopr/boxscores.csv > /tmp/nba-hoopr/replay.json
python -m unittest models.nba.test_prop_opportunity_replay -v
```

Normalized CSV SHA-256
`4a50b3d585361688c9104ff0038dfb8b5c2c2565f56c860ad4b3c579203f59c4`.

Replay JSON SHA-256
`0113173eac50ded01aea8578b3bd20f99d8aa31f83d59121bfcc3ff57725b8d0`.

Optional `potential_assists` and `rebound_chances` columns must use the
[NBA tracking definitions](https://www.nba.com/stats/help/glossary) and be
mapped to the exact input player-game IDs. Blank tracking values are missing.
Historical tracking is required on at least five of the ten recent boxscores
for the corresponding forecast.

Pass `--draftkings /path/to/paired-quotes.csv` for a market comparison. Its
columns are `game_id,player_id,stat,book,line,over_price,under_price,snapshot_utc,tipoff_utc`.
Use one row per player-game-stat, `book=DraftKings`, and integer American
prices for both sides of a single line captured pre-tip on the target
Eastern game date. Reconcile provider IDs to the selected boxscore provider
before running. Quotes and timestamps are input assertions. The replay reports
match coverage, integer pushes, non-push Brier score, log loss and reliability
bins. It uses the existing research model's dispersion for a common scoring
comparison, with probabilities conditional on a non-push. It computes no
betting returns.
