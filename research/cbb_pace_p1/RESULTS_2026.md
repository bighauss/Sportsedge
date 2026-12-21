# CBB-P1 design screen: season 2026 results. PAPER / 0u

The screen ran after `TEST_PLAN.md` was pushed (commit 6fda1d6, 2026-12-21T17:10Z). Inputs: private CBBD
season-2026 `games/teams` (27 GETs) and `lines` (23 GETs), 5,371 games loaded. Only metrics are
published here.

```
python research/cbb_pace_p1/screen.py --boxes BOXES.json --lines LINES.json \
  --first-window 2025-11-24 --holdout-start 2026-01-15 --out REPORT.json
```

## Hold-out (2026-01-15 → end of season, n = 2,417; 2,177 with a DK close)

| read | baseline (frozen pace) | P1 | DK close |
|---|---:|---:|---:|
| possession bias (actual − proj) | −1.378 | **+0.496** | |
| possession MAE | 4.043 | 3.765 | |
| total bias (actual − proj) | −1.446 | **+2.632** | +0.611 |
| total MAE (all hold-out) | 14.104 | 13.951 | |
| total MAE (DK games) | 14.085 | 13.949 | 13.379 |
| margin MAE (DK games) | 9.867 | 9.860 | 8.824 |
| model − DK total | +1.946 | −2.129 | |
| signal slope, totals [95% CI] | +0.018 [−0.113, +0.155] | +0.026 [−0.123, +0.170] | |
| signal slope, margin [95% CI] | −0.039 [−0.174, +0.100] | −0.037 [−0.181, +0.101] | |

**Verdict under the preset rule: `SURVIVES_TO_FORWARD_WINDOW`.** |P1 possession bias| = 0.496 ≤ 0.5
and is below the baseline's, and P1's total MAE is below the baseline's.

## What the screen also says (not part of the rule; stated so nothing is hidden)
- **The pass is marginal:** the possession bias sits 0.004 inside the limit.
- **The total bias flips sign and grows:** −1.4 to +2.6. Late in the season pace falls while
  scoring efficiency rises, and P1 corrects pace only. An efficiency-drift term would be a
  **new** challenger with its own test plan; it is not tuned into P1.
- **No signal against DK in either arm:** both slopes' 95% CIs include 0 and stay below 0.17.
  The model's disagreement with DK does not predict the result. Nothing here supports a model
  blend weight above 0, and P1 changes no card weight.
- **Fit-split SDs, now frozen in `p1.py`:** margin 14.324, total 18.379, team points 12.055
  (n = 1,663). Hold-out residual SDs were smaller (11.578 / 17.514 / 10.709) because the replica
  ratings mature. The frozen card's fixed 12.5 / 17.0 are tighter than the fit split.
- **Replica, not CBBD ratings:** both arms use a ridge replica of the ratings, because CBBD's
  adjusted ratings are not available point-in-time. This tests the pace defect, not CBBD's
  ratings.

## Engine data defect found while wiring the forward sidecar (fixed in the same PR)
`cbb_run_it.py` captured the season-to-date box scores and finals with one GET each. CBBD returns
at most 3,000 rows. On Dec 21 2026 the box-score GET returned exactly 3,000 rows, ending at
Nov 28: 1,103 of 2,596 finals had no possessions. So the frozen model's pace, league pace and HCA
came from games at least three weeks old. The season-games GET (2,596 rows) would have hit the cap
within days.

The capture now uses 7-day windows. Each window's original bytes are archived as
`*.partNN.raw.json`, a full 3,000-row window fails closed, and the merged de-duplicated file keeps
its old name with a receipt listing the parts.

Today's board (46 games, 39 with a DK total), same model code:

| | old capture | full capture |
|---|---:|---:|
| prior finals used | 1,493 | 2,587 |
| frozen model − DK total (mean) | +4.22 | +2.32 |
| games projected over | 28 / 39 | 26 / 39 |
| P1 − DK total (mean) | n/a | +0.82 (20 / 39 over) |

This changes the frozen model's inputs (more prior games), not its code or config. Card
probabilities change from the next RUN IT. Cost: 16 CBBD GETs per run instead of 2 (season-to-date,
7-day windows).
