# NFL game model R2 — walk-forward backtest (PAPER / 0u / NON_COUNTED)

**Bottom line: the independent model is better than league average and better than the points-only model, but it does NOT beat the closing market on 2021–2025.** The validation-chosen blend weight on the model was 0.0: the market alone was best on the tuning years. Nothing here is an edge claim.

## Data
- nflverse `games.csv` 2015–2025, 3,028 completed games, from the Drive extract `SportsEdge_Private_NFL_Finals_2015-2025_Source_Extract_2026-11-22`. The parsed CSV SHA-256 is `ce68154f…2511`. It differs from the doc's stated hash because the Google Doc conversion changed the formatting.
- `spread_line` / `total_line` are nflverse **closing** lines, **not authenticated DraftKings** captures. They serve as the market reference only and are never a model input.
- Reproduce: `python evaluate.py games_2015_2025.csv results.json` then `python distributions.py games_2015_2025.csv results.json dist.json` (rerun was byte-identical).

## Method (`nfl_game_model.py`)
- One team-score model: `score = mu + home + off[team] + def[opp] + QB-change + rest + wind + cold`. It uses weighted ridge with exponential time decay, refit every week on games **before that week's first kickoff** only (3 prior seasons of history). Margin and total come from the same model.
- QB-change proxy: the listed starter differs from the team's most frequent starter over its previous 8 games. **Caveat:** the nflverse QB column is the actual starter, a mild hindsight advantage. Live, this comes from the pregame depth chart / injury feed (#597). It fires in 631 of 1,424 test games, which is broad.
- Hyperparameters (half-life ∈ {60,120,240,400} days, ridge ∈ {3,8,20,50}) and the model/market blend weight were tuned on **2018–2020 only**. **2021–2025 was evaluated once**, and nothing was changed after seeing it.

## Test results, 2021–2025 (n = 1,424, same games for every row)
| Forecast | Margin MAE | Total MAE | Margin slope* | Projected margin SD |
|---|---|---|---|---|
| League average | 10.99 | 10.90 | — | 0.2 |
| Points-only model (≈ current) | 10.25 | 10.65 | 1.29 | 4.07 |
| **Full model R2** (QB + rest + weather) | **10.24** | **10.56** | **1.14** | **4.64** |
| 30% model / 70% market | 9.82 | 10.34 | 1.16 | 5.46 |
| Closing market | **9.76** | **10.31** | 1.05 | 6.06 |

\*Slope of actual on projected. 1.0 is ideal; above 1 means projections are still too compressed.

- **Compression improved but isn't fixed.** The share of games projected within 3 points dropped from 52% (points-only) to 48% (full). The market's share is 38%.
- **Totals now beat league average** (10.56 vs 10.90). The Nov 15 audit found no totals skill.
- **QB-change games (n=631):** the full model's margin MAE is 10.22 vs 10.32 points-only, and its slope goes 1.29 → 1.03, so the QB feature is doing real work. The market is still 9.67.
- Final-fit coefficients (points per team score): home +2.0 (half of the margin effect), own QB new −2.2, opponent QB new +2.6, rest +1.7 per 7 days of advantage, wind −1.5 per 10 mph over 10, cold −3.7 per 20°F under 40.
- **The 30/70 blend is slightly worse than the market alone** on this test (9.82 vs 9.76 margin). On this evidence the model's 30% weight costs accuracy.

## Distributions (`distributions.py`, fit 2016–2020, tested 2021–2025)
- Residual SD: margin **13.1** and total **13.4–13.8**, vs the frozen ledger constants 13.5 / 13.0.
- Key-number weights (|margin| = 3 ×2.5, 7 ×1.8, 14 ×1.7, 6 ×1.3, 10 ×1.1) improve holdout exact-margin log loss from 3.997 to 3.925. Predicted push rate on integer spreads goes 2.96% → 4.11%, against 5.23% actual. Still under, but much closer.

## Not done / next
- Wire R2 as the base projection provider for `runit_nfl.py` (#600) and key-weighted push probabilities into pricing. Both are model changes, so they need Isaac's approval.
- An efficiency (EPA) challenger needs play-by-play data that isn't in this repo or Drive.
- Props, team totals and quarters have no validated distributions yet.
