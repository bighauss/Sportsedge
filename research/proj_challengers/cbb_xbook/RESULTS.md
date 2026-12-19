# XB1 results — CBB cross-book consensus vs DraftKings: **REJECT (null)**

PAPER / 0u / NON_COUNTED. Pre-registration: `PREREGISTRATION.md` (commit 9fab40f, pushed before any run).
Aggregate numbers only: `xb1_results.json`. Raw lines (JDSB123, no licence) and hoopR results are NOT committed.
Spent holdout (Nov 10-Dec 1 2026) not in the data; `guard_spent` asserts it on both inputs.

Data: 27,513 snapshot events (2021-2026 seasons), unmatched to results 145-212 per season. The 2025-26 slice has
DraftKings only (no other books), so it produces no consensus and no bets. 1H lines exist only from 2023-24.

| market (T) | TEST n bets | W-L-P | ROI at DK price | day-block 95% CI | seasons ROI>0 | log loss consensus vs DK no-vig | verdict |
|---|---|---|---|---|---|---|---|
| FG spread (1.0) | 139 | 84-55-0 | +13.1% | [-0.7%, +28.1%] | 2 of 2 with data | 0.6751 vs 0.6899 | REJECT (n<200) |
| FG total (1.0) | 393 | 193-198-2 | -7.0% | [-16.8%, +2.3%] | 1 | 0.6966 vs 0.6937 | REJECT |
| 1H spread (0.5) | 2,512 | 1255-1200-57 | -5.6% | [-9.1%, -2.1%] | 0 | 0.6936 vs 0.6939 | REJECT |
| 1H total (0.5) | 3,430 | 1796-1565-69 | -1.5% | [-4.4%, +1.5%] | 0 | 0.6911 vs 0.6920 | REJECT |

TRAIN (2021-23, nothing tuned): FG spread 219 bets ROI -5.9% [-16.8%, +5.7%]; FG total 1,128 bets ROI +3.4% [-2.0%, +8.9%].

Secondary: the consensus median is NOT a better predictor than DK's own line (MAE difference consensus-DK, TEST:
FG spread -0.006 [-0.014, +0.001]; FG total +0.003 [-0.006, +0.011]; 1H spread +0.003; 1H total -0.006, all CIs span 0).

Sweep (exploratory, cannot pass): FG spread T=1.5 33 bets ROI +29.6% [+1.3%, +56.7%]; T=2.0 22 bets +43.3%.
Train FG spread was negative, the sample is tiny and the threshold was picked after seeing the sweep would be
selection bias, so this is NOT a finding. At most it is a candidate for a pre-registered PROSPECTIVE test on fresh,
timestamped multi-book snapshots (needs a forward capture; JDSB has no 2025-26 multi-book data).

Interpretation: on these snapshots (~5 min pre-tip, not certified closes) DraftKings tracks the other books closely,
and fading DK toward the other books did not make money at DK's prices.
