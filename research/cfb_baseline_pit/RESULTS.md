# CFB-B1 hold-out (baseline component only). PAPER / 0u

`PREREG.md` was committed at 2026-12-26T01:16:01Z (`849d9e7c`). The 2026 hold-out was scored once,
at 2026-12-26T01:16:02Z (`cfb_b1_holdout.json`). No CFBD call was made. C431-A is untouched.

| 2026 weeks 4–12, FBS vs FBS (n = 538, 9 week clusters) | mean | 95% CI |
|---|---:|---|
| fixed 28: `2·28 − actual` | +4.35 | [+3.01, +5.63] |
| B1 (season-to-date FBS PPG): `2·LG − actual` | +0.71 | [−0.68, +2.05] |
| paired B1 − fixed | −3.64 | [−3.81, −3.45] |
| DK total − actual (same games, reference) | −0.30 | [−1.57, +1.02] |

**Verdict (component): PASS** under the preset rule. The B1 bias CI contains 0, and |B1| < |fixed|
with the fixed CI excluding 0. Scope: this shows the point-in-time baseline term is roughly unbiased
and the fixed 28 is about 3.6 points too high on totals. It says nothing about the full model.
For reference only (different game set, n = 484 in CI run 44938348354), the full model's +5.51 bias
minus 3.64 leaves about +1.9 that would have to come from the matchup terms. That number is not
tested here.

**Full-model status: BLOCKED — MISSING DATA.** Point-in-time CFBD `/stats/season/advanced`
(endWeek = W − 1) for each scored week is needed (≈ 11 calls for 2026 weeks 4–14). CFBD calls are
barred until 2027-01-01 and then limited by the owner's budget. B1 is not wired into any runner or
card. C431-A remains the registered CFB totals replacement.
