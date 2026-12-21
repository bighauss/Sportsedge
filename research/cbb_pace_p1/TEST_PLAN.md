# CBB-P1 test plan: pace rescale and fitted SDs (challenger). PAPER / 0u

**Status:** test plan, written before the 2025-26 (season 2026) design screen was run. The frozen
engine (`models/cbb/cbbd_native_score_model.py`, `models/cbb/cbb_run_it.py` card path) is not
changed. P1 never makes a card pick. The registration time is this file's commit time.

## Defect (found on season 2027 data, Dec 21 2026; #687 comments 7919988936 and 7920122206)
- League pace fell from 72.4 possessions per game (Nov 1–7) to about 69.2 (December).
- The frozen model projects possessions as `pace_home * pace_away / league_pace`. All three are
  season-to-date means, so the fast opening weeks are still in them, and the projection runs
  about 1.1 possessions high (about 2 points of total).
- Efficiency (points per possession) shows no bias. Overtime and the multiplicative form are not
  the cause.
- The 14-day window was chosen on that exploratory season-2027 data. It is fixed now and is
  not tuned on season 2026.

## Candidate CBB-P1 (fixed now; nothing is tuned after the screen except the SDs below)
- Possessions: `(pace_home / league_pace) * (pace_away / league_pace) * league_pace_recent`.
  `league_pace_recent` is the mean possessions of prior finals with tip-off in the 14 days
  before the freeze, and needs at least 30 games; otherwise P1 is `NO_MODEL:RECENT_PACE_THIN`.
  The other terms are the frozen model's own.
- Scoring scales with possessions; HCA is kept as the frozen model applies it:
  `home' = (home - hca/2) * s + hca/2`, `away' = (away + hca/2) * s - hca/2`, with
  `s = league_pace_recent / league_pace`.
- Predictive SDs (margin, total, team points) are estimated **once**, on the screen's fit split
  only. They are then written into `p1.py` as constants in a separate commit, before any forward
  row. The frozen fixed values (17 / 12.5) are reported alongside.
- Markets: FG spread, total, moneyline (normal margin, a tie pushes to OT so `P(margin > 0)`),
  team totals. Everything else is `NO_MODEL_P1_SCOPE`.

## Design screen (season 2026, point-in-time)
- **Data:** CBBD `games/teams` box scores (possessions, points) and CBBD `lines` (provider
  "Draft Kings" closing `spread` / `overUnder`), season 2026. Kept private (0600); only counts and
  metrics are published.
- **Ratings:** CBBD adjusted ratings are not available as of past dates, so both arms use the same
  **ridge replica** of the frozen structure: `points per 100 = mu + O_team + D_opp ± hca/2`,
  ridge λ = 3, refitted every 4 days on finals strictly before the window. The arms differ
  **only** in possessions. This tests the pace defect, not CBBD's own ratings.
- **Windows:** first test window starts 2025-11-24. Teams need ≥ 3 prior games.
- **Split:** fit = tip-off before 2026-01-15; hold-out = 2026-01-15 to the end of the season.
  The SDs come from the fit split. Every read below is on the hold-out.

### Preset reads (hold-out)
1. Possession bias (actual − projected) and MAE, baseline vs P1.
2. Total bias and MAE vs actual, baseline vs P1, and vs DK close.
3. Margin MAE vs DK close (identical between arms apart from scale).
4. Signal: slope of (actual − DK) on (model − DK) for totals and margins, with 2,000-draw
   bootstrap 95% CI (seed 20261221).
5. Fit-split SDs vs hold-out residual SDs.

### Survival rule for a forward window (decided now)
P1 survives only if, on the hold-out, **both** hold:
- |P1 possession bias| ≤ 0.5 and smaller than the baseline's;
- P1 total MAE ≤ baseline total MAE.

Otherwise P1 is KILLED and recorded. Surviving does **not** claim an edge over DK: read 4 decides
whether any model weight above 0 is defensible, and the card's blend weight is not changed here.

## Forward window (only if P1 survives)
- Every projected game on each RUN IT card from the commit that freezes the SDs; private sidecar
  `challenger_cbb_p1.json` next to the card. No card or ledger change.
- 150 graded games, two-source finals (CBBD + ESPN) as the card's grading uses.
- Reads: total and margin bias and MAE vs frozen and vs DK, log loss of P1 vs frozen vs DK no-vig
  on priced sides, and the slope of read 4.
- Harm stop at 75 games: P1 total MAE worse than frozen by more than 0.5 points.
- Verdict: VALIDATED (owner's word required to promote) or KILLED.
- **Amendment A1 (owner ruling, 2026-12-21, recorded before any forward game was graded: 0 / 150):**
  at 150 graded games P1 is VALIDATED if its total MAE is at least 0.3 points below the frozen
  model's (P1 − frozen ≤ −0.3), otherwise KILLED. The harm stop at 75 is unchanged. VALIDATED
  still does not promote P1 or change any card weight without the owner's word.
- **Amendment A2 (2026-12-21, recorded before any forward game was graded: 0 / 150):** a game belongs to
  the earliest eligible run that holds a P1 forecast for it, and that forecast is never replaced. A run
  writes a P1 forecast only for games with a DK quote on its board, so an earlier one-game board
  projected 47 games and would have made 46 of them permanently ungradable. Ownership depends only on
  which forecasts exist, never on a result. Both models are read from the same run.
