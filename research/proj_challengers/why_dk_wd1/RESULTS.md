# WD1 results: why DK beats us (diagnostic; PAPER / 0u / NON_COUNTED)

Pre-registration: commit 1f67c29, pushed before the run. The data are DK closes from PropLine, Sep 15–27 2026: 13 days and 4,007 MLB pairs. The close census matches MA1 exactly (4,007 / 722 / 98).
NFL: 894 NP2 close pairs over 2 weeks, using the pair-level bootstrap; treat NFL as descriptive only. Full numbers are in `wd1_results.json`.
95% CIs come from a 13-day block bootstrap.

## MLB close, per market
| market | n | LL model | LL DK | REL model / DK | RES model / DK | ΔREL (CI) | ΔRES (CI) | bias P(over) model / DK |
|---|---|---|---|---|---|---|---|---|
| strikeouts (K1) | 307 | 0.7403 | 0.6860 | 0.0235 / 0.0041 | 0.0060 / 0.0076 | +0.0194 [+0.0008, +0.0420] | −0.0016 [−0.0188, +0.0145] | +0.033 / +0.004 |
| hits (HB1) | 2,996 | 0.6706 | 0.6677 | 0.0011 / 0.0005 | 0.0076 / 0.0086 | +0.0006 [−0.0009, +0.0025] | −0.0010 [−0.0030, +0.0016] | +0.021 / −0.005 |
| total bases (HB1) | 704 | 0.6798 | 0.6749 | 0.0022 / 0.0051 | 0.0014 / 0.0067 | −0.0029 [−0.0064, +0.0056] | −0.0053 [−0.0087, +0.0034] | −0.009 / +0.000 |
| pooled | 4,007 | 0.6775 | 0.6704 | 0.0023 / 0.0004 | 0.0091 / 0.0105 | +0.0019 [−0.0000, +0.0038] | −0.0013 [−0.0032, −0.0001] | +0.016 / −0.003 |

## Findings
1. **Strikeouts: the deficit is mainly calibration and is partly fixable, but not enough.**
   - REL is about 6× DK's, with a CI above 0.
   - K1 puts P(over) 3.3 points too high, and its mean is on average 0.29 K above DK's line.
   - Across all 368 window starts, its pmf is too narrow: dispersion ratio 1.25 (observed squared error / pmf variance).
   - Walk-forward Platt improves LL by 0.0195 [−0.0404, −0.0034]. It still trails DK by 0.0348 [+0.0132, +0.0575].
   - Caveat: only 93 of 307 strikeout pairs had at least 200 prior pairs, so the Platt correction was active for only those.
2. **Hits and total bases: the deficit is resolution, meaning missing information, not calibration.**
   - ΔREL is about 0 for both.
   - ΔRES is negative for both, but each CI crosses 0.
   - Pooled across markets, ΔRES is −0.0013 [−0.0032, −0.0001], with a CI below 0. DK sorts outcomes better than we do.
   - Recalibration does not help: hits −0.0002 [−0.0022, +0.0018]; total bases +0.0035 [−0.0027, +0.0100].
   - The HB1 distribution width is roughly right (dispersion ratios 1.05 and 1.03).
3. **We lose where we disagree most.**
   - In the highest tercile of |p_model − p_dk|, LL(model) − LL(DK) is:
     - strikeouts +0.154 [+0.091, +0.214]
     - pooled +0.0215 [+0.0119, +0.0311]
     - NFL +0.147 [+0.071, +0.220]
   - In the lowest tercile we are level with DK or slightly better: pooled −0.0011 [−0.0025, +0.0004]; hits −0.0019 [−0.0031, −0.0002].
   - So our "edges" are mostly our own errors. This matches MA1's negative β and is the main reason a simple disagreement-betting rule loses.
4. **NFL (NP2) has the same pattern as strikeouts: an overconfidence and calibration deficit.**
   - ΔREL is +0.0147 [+0.0048, +0.0279]. ΔRES is −0.0030 [−0.0101, +0.0049], not significant.
   - Note: there are only 2 weeks, and calibration bias averages out (mean bias +0.001), so the problem is spread or shape, not level.
5. **Open versus close.** The pattern is the same. The gap against DK's open is a little smaller: pooled LL gap 0.0062 at open versus 0.0072 at close.

## What this implies for the next study (WD2; would need its own pre-registration)
- **Strikeouts and NFL:** widen the distributions (overdispersion), and remove the level bias with a walk-forward model on *pre-window* seasons. Neither should be fitted on this window.
- **Hits and total bases:** calibration will not close the gap. Only new information can: lineup slot, park, opposing starter handedness, weather. Without those inputs, expect no edge against DK.
- **Any betting rule** should **shrink toward DK** in proportion to disagreement, not bet on it.
- The pre-registered K1 component ablation (E) is still owed as WD2.
