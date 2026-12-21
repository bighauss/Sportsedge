# CBB-H1 design screen: season 2026 results. PAPER / 0u

The screen ran after `TEST_PLAN.md` was pushed (commit 76125b2, 2026-12-21T18:40Z). Inputs: the same
private CBBD season-2026 `games/teams` and `lines` captures as CBB-P1 (5,371 games loaded; the
files' sha256 are kept with the private report). Only aggregate metrics are published here.

```
python research/cbb_hca_h1/screen.py --boxes BOXES.json --lines LINES.json \
  --first-window 2025-11-24 --holdout-start 2026-01-15 --out REPORT.json
```

## Hold-out (2026-01-15 → end of season, non-neutral, n = 2,131; 1,949 with a DK spread)

| read | baseline (frozen method, in-sample HCA) | H1 (out-of-sample HCA) | DK close |
|---|---:|---:|---:|
| home-margin bias (actual − pred) | −3.301 | **−1.483** | −0.280 |
| margin MAE (all hold-out non-neutral) | 9.455 | **9.144** | |
| margin MAE (DK games) | 9.512 | 9.195 | 8.846 |
| model − DK home margin (mean) | +3.101 | +1.283 | |
| HCA applied, mean over 21 freezes (first → last) | 5.76 (7.21 → 5.23) | 4.09 (5.09 → 3.81) | |
| spread cover log loss / Brier (n = 1,949, no pushes) | 0.7347 / 0.2692 | 0.7150 / 0.2603 | 0.6931 / 0.25 `NO_PRICE` ¹ |
| moneyline log loss / Brier (n = 587, both DK prices) | 0.6395 / 0.2239 | 0.6178 / 0.2153 | 0.5961 / 0.2065 (no-vig) |
| signal slope, margin [95% CI] | −0.192 [−0.386, −0.009] | −0.186 [−0.373, −0.009] | |

¹ The capture holds no DK spread prices, so the DK reference is 0.5 per side (symmetric vig assumed).

**Verdict under the preset rule: `KILLED`.** H1's margin MAE is below the baseline's (9.144 vs
9.455), but |H1 home-margin bias| = 1.483 is above the 0.5 limit. H1 is recorded as killed and gets
no forward window.

## What the screen also says (not part of the rule; stated so nothing is hidden)
- **H1 fixes about 55 % of the home bias, not all of it.** Every hold-out read improves over the
  baseline (bias, MAE, cover and ML log loss and Brier), and H1's HCA is lower than the baseline's at all 34 freezes.
- **Why it still runs high (hypothesis, untested):** H1 is a season-to-date mean, so the early-
  season residuals, taken against immature ratings and during buy-game weeks, stay in it. Its HCA
  falls from 7.37 (Nov 24 freeze) to 3.81 (last freeze, Apr 5) but never reaches the roughly 2.5
  that the hold-out results imply for this replica (mean HCA applied + bias: 5.76 − 3.30 and
  4.09 − 1.48). A recency-windowed or late-season-only estimate would be a **new** challenger
  with its own test plan; it is not tuned into H1.
- **Neither arm beats DK.** DK's margin MAE (8.85), home bias (−0.28) and ML no-vig log loss
  (0.596) are better than both arms on every read.
- **The model's disagreement with DK is anti-predictive on the hold-out.** In both arms the slope
  of (actual − DK) on (model − DK) is about −0.19, and its 95% CI excludes 0: where the replica
  departs from DK, the result tends to move the other way. Nothing here supports a model blend
  weight above 0. (On the fit split the slopes are about +0.03, CI including 0.)
- **Fit split (before 2026-01-15, n = 1,491 non-neutral):** baseline bias −4.10, MAE 10.60; H1
  −1.63, 10.11; DK +0.01, 8.91. Same direction as the hold-out.
- **Replica, not CBBD ratings:** both arms use a venue-blind ridge replica, because CBBD adjusted
  ratings are not available point in time (audit D6). The frozen engine's live HCA (4.80 on
  2026-12-21) comes from CBBD ratings and is not tested here. This tests the in-sample HCA method.

## Not changed
`models/cbb/cbbd_native_score_model.py`, `models/cbb/cbb_pricing.py` and the card path are
untouched. D5 stays **Open**: the defect is confirmed, but this candidate did not pass its rule.
