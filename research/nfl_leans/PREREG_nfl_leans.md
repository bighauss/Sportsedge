# PREREGISTRATION: NFL paper leans for every captured DK market (L1)

Owner go (main chat, 2026-12-06): "every model every market should be like that". This is a **build + paper test, not
adoption**. PAPER / 0u / NON_COUNTED.

- N2 (receptions, receiving yards, rushing yards, passing yards) is untouched. Those rows are labelled
  `N2_MARKET_SEE_N2_RECORD` here and get no second lean.
- Frozen v5 and every N2 file are unchanged.

Frozen with this commit: `leans.py`, `results/params_20261206.json` (fitted on TRAIN 2018-2022 only) and `test_leans.py`.

## What gets recorded (every captured row, before kickoff)
Every row gets:
- the DK no-vig P(over / home / yes), by power de-vig;
- the model P, a lean side, and model − market;
- or an explicit status, so no row is ever blank. The statuses are:
  - `NO_MODEL_MARKET_PRICE_RECORDED`
  - `NO_MODEL_DST`
  - `NO_MATCH_PLAYER`
  - `AMBIGUOUS_PLAYER`
  - `NOT_PRICEABLE_FEWER_THAN_3_GAMES_OR_POSITION`
  - `NO_SCHEDULE_MATCH`
  - `TEAM_UNMATCHED`
  - `|NOT_TWO_SIDED`

**One-sided rows** (for example, anytime TD with a "yes" price only) are compared with the **vig-included** price, which is
conservative.

**Public and local files.** The public record (no prices) is committed and pushed before kickoff. The local file keeps
prices and is hashed.

## Models (frozen)
All models use only weeks before the game's week.

| family | markets | form |
|---|---|---|
| ATD | Anytime TD | Poisson; λ = shrunk (rush + rec) TDs per game, last ≤ 8 games; k = 8; position priors |
| PASS_TD | Passing TDs | Poisson, QB; k = 3 |
| ATT / CMP | Pass Attempts / Completions | Normal; shrunk trailing mean; constant SD 10.57 / 7.25 |
| RR | Rush + Rec Yards | Normal; SD = 12.40 + 0.423·mean |
| GAME | Spread / Moneyline / Total / Team Total | Ridge ratings from this season (λ = 8); Normal SDs 13.35 (margin), 13.86 (total), 9.62 (team) |

**DEV 2023-25, descriptive** (`results/dev_20261206.json`, nflverse lines, not DK):
- The game model is **less accurate than the closing line**. Margin RMSE is 13.53 vs 12.74. The lean side covered
  48.4% ATS (704 games) and hit 49.7% on totals.
- The ATD and PASS_TD models are roughly calibrated.
- **Expected forward result: no edge.**

## Tests (one per family, k = 6, α = 0.05/6 each, one-sided)
**Scored rows.** Only two-sided rows, recorded before kickoff with a public record pushed first.

**Settlement.**
- Props: nflverse weekly stats, with ESPN box as a cross-check. Inactive or DNP players are void, counted and not scored.
- Game lines: nflverse final scores.
- Pushes are counted and not scored.

**Statistic.** Brier(model) − Brier(DK no-vig). The bootstrap is clustered by game: 2,000 reps, seed 20261206.

**Pass rule.** The upper end of the (1 − α) interval is below 0.

**Stopping rule** (per family). At least 300 scored rows from at least 20 games, or after regular-season week 18,
whichever comes first. Before that point, only counts are reported.

**Also reported, descriptive only:**
- one-sided ATD log loss vs the raw price;
- flat-1u ROI of the lean side;
- CLV, where a later capture exists.

## What results mean
- **Pass:** eligible for independent review and a separate owner decision. Still 0u.
- **Fail:** retired. Not re-cut with other cuts.
- A lean is never a play.
