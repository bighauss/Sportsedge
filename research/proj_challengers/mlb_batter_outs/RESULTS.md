# HB1 (batter hits / total bases) and O1 (pitcher outs) — results (PAPER / 0u / NON_COUNTED)

Pre-registered in de5ff1e before any run. Walk-forward by date over Statcast 2023-2026 (2023 = prior only,
2024 reported, 2025 and 2026 = test). Bootstrap: 2,000 day-block reps, seed 20261203. Aggregates: `hb1_o1_results.json`.
No market evidence here; see `../mlb_market_test/RESULTS.md` for the DraftKings comparison.

| market | pooled test n | MAE model | MAE B0 | diff vs B0 (95% CI) | log loss vs B0 at every line | calib slope 2025 / 2026 | verdict |
|---|---|---|---|---|---|---|---|
| batter hits | 87,462 | 0.6854 | 0.7024 | -0.0170 [-0.0197, -0.0142] | better at 0.5 and 1.5 | 0.961 / 0.961 | **PASS** (projection) |
| batter total bases | 87,462 | 1.3447 | 1.3638 | -0.0191 [-0.0228, -0.0155] | better at 0.5, 1.5, 2.5 | 0.963 / 0.962 | **PASS** (projection) |
| pitcher outs | 9,718 | 2.9794 | 2.9930 | -0.0136 [-0.0438, +0.0166] | better at 14.5-18.5 | 1.105 / 1.130 | **REJECT** |

- Hits, pitcher term (pre-registered ablation B1 = no pitcher factor): B1 MAE 0.6841 beats HB1 by 0.0013 [0.0009, 0.0016]
  -> the pitcher hit-allowed term is DROPPED for hits.
- Total bases: HB1 beats B1 by -0.0044 [-0.0052, -0.0035] -> pitcher term KEPT.
- Outs fails on two counts: 2026 MAE is worse than the B0 baseline (+0.0246 [-0.0184, 0.069]); the 2025 gain does
  not repeat. And calibration slope is 1.11-1.13, outside [0.9, 1.1] (underconfident).
- Run note: the first HB1 launch was killed before it wrote anything and was relaunched with the same model code plus a
  dump of pmfs for Sep 14-27 2026 (used by MK1). No result was seen before the relaunch.
