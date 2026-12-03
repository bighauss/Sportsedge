# PRE-REGISTRATION — TT1: CBB team-total projection from DK spread+total with walk-forward skew correction

Committed and pushed BEFORE any result was computed (Dec 3, 2026 CT). PAPER / 0u / NON_COUNTED.

## Why
No free source has DraftKings CBB team-total lines (JDSB has none), so team totals are priced from the implied split
of the full-game spread and total: home TT = (total - home spread)/2, away TT = (total + home spread)/2.
Prior work found DK FG totals have actual-minus-line mean +0.49 to +0.90 (right skew / overtime). Hypothesis: a
walk-forward bias correction improves the team-total MEAN projection.

## Model
- Raw: implied TT from the last pre-commence DraftKings snapshot (JDSB123, local research only; not a certified close).
- TT1: raw + c/2, where c = season-to-date mean of (actual total - DK total) over games on strictly earlier dates,
  shrunk toward 0 with 300 pseudo-games. Season 1 game days with no history use c = 0.
- Results: hoopR schedules (ESPN upstream), joined by ESPN team ids and date (UTC date, then -1, +1).
- Seasons: 2021-2023 reported only; TEST = 2024, 2025, 2026 (Nov 2025-Jan 6 2026). Spent holdout (Nov 10-Dec 1
  2026) absent and asserted by `guard_spent`.

## Pass criteria (all required)
1. Pooled TEST RMSE(TT1) < RMSE(raw) with day-block bootstrap (2,000 reps, seed 20261203) CI entirely below 0.
2. RMSE(TT1) < RMSE(raw) (point estimate) in at least 2 of 3 TEST seasons.
3. |bias(TT1)| < |bias(raw)| pooled.
MAE is reported too (the median-optimal metric; the correction is not expected to help it). A pass improves the
projection only; there are no DK team-total prices to test an edge against.
