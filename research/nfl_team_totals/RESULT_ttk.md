# RESULT TT-K (as preregistered in `PREREG_ttk.md`, commit 2262aa52): NFL team totals

PAPER / 0u. Nothing here is a validated play. Numbers: `RESULT_ttk.json` (made by `ttk_test.py`).

| Period | Dev games | Test games | Line evals | Brier baseline | Brier TT-K | Gain (baseline − TT-K) | 95% CI | Verdict |
|---|---|---|---|---|---|---|---|---|
| FG | 1,622 (2016–21) | 1,348 (2022–26 wk 15) | 21,568 | 0.24052 | 0.24122 | −0.00070 | [−0.00164, +0.00025] | **FAIL** |
| 1H | 1,056 (2018–21) | 1,348 | 16,176 | 0.24017 | 0.23896 | +0.00121 | [+0.00000, +0.00243] | **PASS (narrow)** |

Exact-score log loss (secondary, descriptive): FG 3.640 → 3.518; 1H 3.235 → 2.924. TT-K describes exact scores better in both periods. At realistic full-game lines that does not turn into better over/under probabilities.

## Baseline calibration (no fitted parameters)
- FG team score, Normal sd 9.49 (sd_margin and sd_total from `game_model_r2/dist.json`). Walk-forward 2016–2026: 80% coverage 0.797 (2022–24: 0.800; 2025–26: 0.793). The residual home/away correlation is +0.05 against the −0.05 implied by the two constants.
- At realistic lines (within 4 pts of the projection), the largest misses in both periods are at 17.5 (−4.2 / −2.8 pp, Over overstated) and the extreme lines (13.5, 29.5–30.5: +4 to +9 pp, Over understated). The extreme-line misses mean projections far from average are too extreme. That is a separate, untested shrinkage question.
- 1H team score: mean 0.5 × FG projection, sd 6.72. 2024–26 coverage 0.80, but Over was overstated 3–4 pp near the projection in 2025–26. TT-K addresses this discreteness.

## What was built (owner go: NFL team totals and alts)
`models/nfl/extra_markets.py` prices a board's `extra` section:
- FG team total: baseline Normal (TT-K FAILED for FG).
- 1H team total: TT-K, labelled `TTK_1H_EXPERIMENTAL`. Weights are frozen in `models/nfl/team_totals/ttk_1h_weights.json`.
- FG alt spread / alt total: the runner's existing R2 key-weighted margin PMF and R2 total Normal. At the main line, an alt prices identically to the main row (tested).
- 1H alt spread / total: the ledger's existing 1H Normal.

The main full-game spread or total holds propagate to every dependent team total and alt (`XMARKET_DEP_HOLD`). Unsupported markets are rejected as `NO_MODEL:...`; missing prices are labelled `NO_PRICE`. Stakes are always 0.

## Not shown, not claimed
There is no historical DK team-total or alt price archive here, so no EV, CLV or profitability is measured. These results are calibration against final scores only.
