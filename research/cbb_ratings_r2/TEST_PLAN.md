# CBB-R2 test plan: team ratings with a conference level (challenger). PAPER / 0u

**Status:** written and committed before the screen was run. The frozen engine is not changed and R2 makes no card pick.

## Problem
On the season-2026 hold-out (P1 screen, 2026-01-15 on), margin MAE on DK games is 9.87 for the ratings replica and
8.82 for DK. The replica shrinks every team toward the national average. Most games after December are inside a
conference, so the ratings link conferences only through a few early games, many of them buy games at the stronger
team's home. Weak-conference teams are then pulled up and strong-conference teams pulled down, and the home edge
absorbs part of the difference.

## Candidate
Points per 100 = mu + (conference offence + team offence) + (opponent's conference defence + team defence) +/- hca/2.
- Conference terms have ridge penalty `lam_conf`; team terms have `lam_team`. mu and hca are not penalised.
- Conference is the season's own membership label in the box score, which is known before the season.
- Possessions are P1's (14-day league pace). P1's tempo rescale and home-edge handling are reused unchanged.
- Grid: `lam_team` in {3, 6, 12, 25, 50}, `lam_conf` in {0.3, 1, 3, 10}. The pair is chosen on the **fit split only**
  (2025-11-24 to 2026-01-14) by lowest margin MAE over all games. No line is used to choose it.

## Screen
- Data, windows, minimum games and splits are those of `research/cbb_pace_p1/screen.py`. No new provider call.
- The hold-out (2026-01-15 on) has already been read by the P1 and H1 screens, though never for this model. It is a
  screen, not a validation.
- Every arm is read on the same games: replica with P1 pace (`p1`), and R2.

## Reads on the hold-out
1. Margin MAE and bias, all games and DK games, against `p1` and DK.
2. Total MAE and bias, same.
3. Slope of (result - DK) on (model - DK) for margin and total, 2,000-draw bootstrap, seed 20261221.
4. Paired R2 - `p1` margin MAE, bootstrap by day, 95% CI.

## Decision, fixed now
R2 goes to a forward window only if all hold on the hold-out: margin MAE at least 0.20 lower than `p1`; the paired
CI is entirely below 0; and total MAE is not more than 0.05 worse. Otherwise R2 is KILLED and recorded.
Passing is not evidence of an edge over DK. Read 3 decides that, and no card weight changes here.
