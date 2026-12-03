# Why v2.2 "model EV 20%+" moneyline plays lose 18–20% (dev seasons only)

PAPER / 0u / NON_COUNTED. Data: v2.2 frozen walk-forward predictions, dev seasons 2024-25 and 2025-26 only.
The spent 2026-11-10..12-01 holdout is not loaded. Closing prices are from ESPN core odds and have no timestamps.
A bet is any side with model EV > 0 at the close, which is the rule in `evaluate_v22.market_block`.
Run: `python3 diagnose_ml_edges.py games_v22.jsonl results/ml_edge_diagnosis_dev.json <cache.pkl>`. Output file: `results/ml_edge_diagnosis_dev.json`.

## Finding: selection on noise, not overconfidence in general
| segment | n (20%+) | model p | market no-vig p | realised win | ROI (SE) |
|---|---|---|---|---|---|
| 2024-25 Dec15+ ESPN BET | 898 | 0.363 | 0.252 | 0.236 | −20.4% (5.7) |
| 2025-26 Dec15+ DK | 766 | 0.347 | 0.246 | 0.235 | −18.0% (6.3) |
| 2025-26 Nov17–Dec14 DK | 220 | 0.484 | 0.330 | 0.336 | +7.2% (15.3), which is noise |

* In every slice (price band, favourite/dog, spread size, games played, home/away/neutral, conference/non-conference, size of the model–market gap), the realised win rate is within about 0.01–0.03 of the **market** no-vig probability. The model's stated probability is 0.10–0.15 too high in the same slices.
* Over all games the model is not grossly overconfident: the logit slope of outcome on model probability is 1.15 (2024-25) and 0.98 (2025-26). What happens is that the model's disagreement with the market carries no information. In `y ~ logit(q) + c·(logit p − logit q)` the coefficient c is **+0.02** (2024-25 ESPN BET, n=3,826) and **−0.13** (2025-26 DK, n=3,848).
* Ranking plays by model EV therefore picks the games where the model's error is largest in the dog's favour (the winner's curse). 836 of 898 (2024-25) and 725 of 766 (2025-26) of the 20%+ plays are market underdogs.
* The worst losses come from longshots. Prices above +600: −57% (n=233) and −45% (n=195). Spread 15 or more: −89% (n=115) and −66% (n=90). For these teams even the proportional no-vig probability is too high (favourite–longshot bias): the market slope is 1.19 and 1.06.
* Away-side dogs are the worst site group: −23.0% (n=485) and −22.6% (n=486).
* The early-season positive ROI rests on small samples with SE ≥ 15 points. It is not evidence of an edge.

## Fix (challenger research code, not production)
Any EV claim must use a market-recalibrated probability: `sigmoid(a + b·logit(q) + c·(logit p − logit q))`, fit on **earlier data only** (`fit_market_recalibration`).
The coefficients fitted on 2024-25 ESPN BET are a=−0.014, b=1.192, c=0.022. Applied unchanged to 2025-26 DK:

* **Dec15+ (n=3,848):** zero plays with EV ≥ 5%. 1,384 plays at 0–5% EV, ROI −3.7% (SE 1.5). Brier: model 0.1964, market 0.1905, recalibrated 0.1912.
* **Early season (n=645):** zero plays with EV ≥ 5%. 226 plays at 0–5% EV, ROI −0.7% (SE 3.5). Brier: model 0.1772, market 0.1659, recalibrated 0.1655.

This is consistent with D9: the anchor weight was w=0. The fix removes the false 20%+ edges. It does not create a profitable edge.
Tests: `test_ml_edge_diagnosis.py` uses synthetic market-truth data to reproduce the mechanism and checks that the fix removes the fake edges.
