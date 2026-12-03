# Hierarchical-Bayesian early-season CBB ratings + returning-minutes ablation (RESEARCH ONLY)

PAPER / 0u / NON_COUNTED. Separate challenger module; it does not modify v2.2/v2.3.
Dev data only: 2024-25 is used as the previous season and 2025-26 Nov 3–Dec 14 is evaluated. The spent 2026-11-10..12-01 holdout is never loaded.
Walk-forward with weekly refits; each prediction uses only games before its refit day. A test checks that changing future scores leaves earlier predictions unchanged.

## Model (`hb_ratings.py`)
Gaussian partial pooling on offense/defense team ratings:
* **Returning team prior:** N(b·prev + (1−b)·conference mean, τ²). Conferences are the connected components of last season's conference-game graph; this recovers 31 conferences.
* **Unrated team prior:** pooled to a learned new-team group mean, with τ_new = 8.
* **Prediction:** posterior mean plus predictive variance, with the parameter covariance added to an a-priori 11-point margin noise.
* **Hyper-parameters:** (b, τ) are picked at each refit by prequential log score on the current season's already-played games (`hb_tuned`), or fixed at b=0.8, τ=4 (`hb_default`).

## Results: 2025-26 Nov 17–Dec 14, matched to v2.2, vs DraftKings close (n=725; `results/hb_early_dev.json`)
| | margin MAE | ML Brier (n=645) |
|---|---|---|
| DraftKings close / no-vig | **9.315** | **0.1659** |
| hb_tuned | 9.863 | 0.1754 |
| hb_default | 9.867 | 0.1781 |
| v2.2 frozen | 9.978 | 0.1772 |

* hb_tuned − v2.2: −0.115 MAE, paired day-block 95% CI [−0.319, +0.102]. **Not significant.**
* hb_tuned − DK: 95% CI [+0.288, +0.836]. **DK is significantly better.**
* Predictive sd is calibrated: the sd of the z-scores is 0.985.
* Nov 3–16, 2025: the ESPN snapshot has **no DraftKings lines** for these games, so the comparison is against ESPN BET (n=609). ESPN BET 9.147 vs hb_tuned 10.832 and hb_default 10.803. The market is far ahead in the first two weeks, which points to roster information the ratings do not have.

## Controlled ablation of one new input: returning minutes / transfers (`run_returning_ablation.py`)
* **Source:** sportsdataverse-data (MIT) ESPN player box scores 2024-25 plus the 2025-26 roster snapshot. The roster file carries **no capture timestamp**, so the data may include in-season roster changes.
* **Coverage:** 577 teams, with both teams covered in 5,988 of 6,195 2025-26 games. Mean returning-minutes share is 0.345 (p10 0.097, p90 0.612); mean transfer-in share is 0.270.
* **Pre-registered variants (no tuning):** b_t = returning share (`hb_ret`), and b_t = min(1, ret + 0.5·transfer_in) (`hb_ret_tr`).
* **Result: worse than b=0.8 for every team.**
  * Nov 3–16 vs ESPN BET: 11.096 and 11.049 vs 10.803. The difference CIs [+0.055, +0.514] and [+0.023, +0.445] exclude 0, so both variants are significantly worse.
  * Nov 17–Dec 14: 9.930 and 9.900 vs 9.867. The CIs include 0.
* Conclusion: shrinking toward the conference mean in proportion to returning minutes discards information. This simple team-level form is rejected and will not be re-tuned. The next genuinely new input to test is player-level value aggregated to rosters (sportsdataverse `mbb_player_value` / RAPM) as a prior *shift*, not a shrinkage weight.
