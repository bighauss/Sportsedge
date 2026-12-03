# Accuracy breakdown: v2.2 frozen base / v2.3 checkpoint (`full_lam200`) vs the same closing snapshot (dev only)
Output: `results/breakdown_dev.json`. Books are kept separate. CIs are paired day-block bootstraps (95%, 2000 reps).

**DraftKings 2025-26 (all dates ≥ Nov 17):**
* **Spread MAE (n=4,621):** DK 8.846, v2.2 9.177 (CI of diff [+0.235, +0.430]), v2.3ckpt 8.863 ([+0.005, +0.029]).
* **Total MAE (n=4,610):** DK 13.354, v2.2 13.771 ([+0.309, +0.528]), v2.3ckpt 13.373 ([−0.009, +0.048]).
* **Moneyline Brier (n=4,493):** market 0.1870, v2.2 0.1937 ([+0.0044, +0.0091]).
* **By phase, spread MAE:**
  * Early (<Dec 15): DK 9.315, v2.2 9.978, ckpt 9.322.
  * Mid (Dec 15–Jan 31): 8.797, 9.226, 8.819.
  * Late (Feb 1+): 8.717, 8.817, 8.733.
  * v2.2 is closest to the market late in the season, but it never beats it.
* **v2.2 ATS by EV bucket:** every bucket has negative ROI. 20%+: n=809, −3.7% [−9.5, +2.4]. Favourites: −9.2% [−14.3, −4.1]. Dogs: +0.6% [−2.8, +4.2], which is no edge.
* **v2.2 O/U:** overs −6.3% [−9.9, −2.5] (n=2,193); unders −4.8% [−10.2, +0.3].
* **v2.2 moneyline by odds band:** every band is negative. +600 and longer: −33.9% [−55.3, −9.2] (n=370); −149..+149: −7.9% [−13.7, −1.5].
* **Reliability:** the model's probability buckets roughly track the win rate. The problem is selection (see `cbb_ml_edge_diagnosis`), not global calibration.

**ESPN BET 2024-25 (Dec 15+):** spread 8.629 vs v2.2 8.961 vs ckpt 8.652. Total 12.766 / 13.130 / 12.774. Brier 0.1812 vs 0.1876.

**Gaps:**
* First half: no 1H lines in the ESPN snapshot. They are now partly available from JDSB123 DK snapshots; see `cbb_market_specific`.
* Team totals: no posted lines, only market-implied.
