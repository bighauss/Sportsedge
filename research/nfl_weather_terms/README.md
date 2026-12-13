# Do R2's weather terms earn their place? (Dec 13, 2026) — research only, PAPER / 0u

`backtest.py` runs the R2 walk-forward twice, once with `use_weather` and once without, over 2019–2026. It scores full-game total MAE on the games both runs project. Weather is nflverse's **observed** game-time temp and wind. That is the best case for the terms: a forecast made before kickoff can only be noisier.

Input: nflverse `schedules/games.csv`, captured 2026-12-12 22:03 UTC, 7,549 lines, sha256 `4d80a738eb6c052bad154b098862056945518cbdefbd2b6193cf2bc8f2c022ed`.

| Subset (outdoor, weather recorded) | n | MAE diff (weather − none) | 95% bootstrap CI | Mean total shift |
|---|---|---|---|---|
| all games | 2154 | +0.015 | — | — |
| wind ≥ 15 mph | 144 | −0.013 | [−0.701, +0.758] | −3.36 |
| temp ≤ 32 °F | 88 | +0.038 | [−0.526, +0.603] | −0.89 |
| wind > 10 or temp < 40 | 504 | +0.027 | [−0.201, +0.259] | −1.23 |

**Reading.** Even with perfect hindsight weather, the terms show no measurable gain in total accuracy, and every interval spans zero. In high-wind games they cut the total by 3.4 points on average, which does not make the projection any more accurate.

Observed weather is also patchy: in 2022, 107 of 198 outdoor games have it, and in 2026 so far only 44 of 134. So the in-season fit learns the terms from partly missing inputs, with a missing value read as neutral weather.

**Decision.** The NFL card gets no weather forecast feed. Wiring NWS or Open-Meteo into R2 would add machinery and a live dependency for an input that has shown no value. The R2 card is unchanged: slate weather stays unset and counts as neutral, as it does today. This can be revisited only through a preregistered challenger, for example a market-relative weather term judged on DK prices, never by editing R2.
