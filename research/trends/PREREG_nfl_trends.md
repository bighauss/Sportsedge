# PREREGISTRATION: eight classic NFL betting trends against the closing line

Owner go: "Yes" (#57, 2026-12-06), in reply to the offer of a preregistered trends test. PAPER / 0u. This is research
and no card use. Written and pushed **before** any trend below was computed on any season.

## Data and label
- `nflverse` `games.csv`, file SHA-256 `8735bb118125cf9465b74e36ddf9017353c1a1b70e2d9e55ee71c47a1256d3f4`.
  Regular season only. Not committed (it is public; fetch from nflverse).
- `spread_line`, `total_line` and the listed odds are labelled **NFLVERSE_CLOSING_LINE_NOT_DRAFTKINGS**. nflverse does
  not name its book. A trend that passes here is a market-level finding. It is not evidence against DraftKings until it
  is retested on genuine timestamped DK prices.
- Convention: `result` = home − away, and `spread_line` > 0 means home favoured. The home side covers if
  `result` > `spread_line`. Equal values are a push, which is counted but not scored. Over wins if `total` > `total_line`.

## The trends (fixed, k = 8)
Each is a bet side chosen by a pre-game rule.

| id | rule (pre-game fields only) | bet |
|---|---|---|
| T1 | home team is underdog (`spread_line` < 0) | home ATS |
| T2 | a team had 13 or more days' rest (bye) and is the underdog | that underdog ATS |
| T3 | division game (`div_game` = 1) | under |
| T4 | away team on short rest (`away_rest` ≤ 4) | home ATS |
| T5 | a team covered its previous game this season by 14 or more points (result vs its spread) | against that team ATS |
| T6 | favourite of 10 or more points | underdog ATS |
| T7 | every game (underdog base rate) | underdog ATS (pick'em games excluded) |
| T8 | every game (under base rate) | under |

Notes on the rules:
- T5 uses only that team's earlier game in the same season.
- If both teams qualify for T2 or T5, that game is excluded from that trend and counted.

## Samples
- **DISCOVERY:** seasons 2018-2024.
- **CONFIRM:** 2025, plus 2026 games completed before this file's push (weeks 1-13 as available). This is the
  out-of-sample holdout and is read once.

## Statistics
- Score each bet as win = 1 or loss = 0. Pushes and missing lines are counted and excluded.
- The estimate is the win rate. The standard error is clustered by season-week. The test is against 0.5, two-sided,
  with a normal reference: there are more than 100 week clusters in discovery.
- ROI is also reported at the listed odds (−110 when missing). ROI is reported only, not tested.
- **Discovery gate.** A trend advances only if both hold:
  - p < 0.05 / 8 = 0.00625;
  - the win rate is above 0.5238, the −110 break-even.
- **Confirmation.** Among the m trends that advanced, a trend passes only if all three hold on CONFIRM:
  - the win rate is above 0.5238;
  - it is in the same direction as discovery;
  - one-sided p < 0.05 / m.
- **Expected.** Most trends are known to be near 50% in recent seasons, so a result of zero passes is plausible and will
  be reported as zero.

## What a pass means
- A pass means the trend is a candidate for a genuine-DK retest on forward captures. It is not a validated edge and
  stays 0u.
- A fail retires that trend definition. It is not re-cut with other thresholds, rest cutoffs or seasons.
