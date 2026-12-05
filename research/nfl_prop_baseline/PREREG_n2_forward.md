# Preregistration — N2 FORWARD-ONLY test vs DraftKings. PAPER / 0u / NON_COUNTED.

Owner direction (#57): stop recycling exposed datasets as validation; we need fresh evidence. N2 is frozen in this
commit (code `n2_depth.py`, `n1_injury.py`, params `results/n2_params_fit_2025.json` and
`results/n1_params_fit_2018_2024.json`). The PropLine 801 rows and the earlier captures are NOT used as evidence for
N2. Nothing is promoted; P1R-B and all frozen models are unchanged.

## Model (frozen)
N2 = P1R-B projection x m1 (N1 injury report, fitted on 2018-2024 with correction C1) x m2 (depth-chart role).
- m2 is fitted on the 2025 regular season only, for offensive skill positions; the role is the best offensive rank
  in the last daily snapshot strictly before kickoff.
- Fitted m2 coefficients (multiplicative):

  | Stat | Rank 1 | Rank 3+ |
  |---|---|---|
  | Receptions | -0.019 | -0.177 |
  | Receiving yards | -0.023 | -0.175 |
  | Rushing yards | -0.009 | -0.433 |
  | Passing yards | +0.005 | 0 |

- "Not on the chart" (39 training rows): +0.003 / +0.067 / -0.329 / 0.
- Terms with fewer than 30 training rows are off.
- Priced with P1R-B's table, so P1R-B is the matched comparator on every row.

## Forward rows (fixed)
- Source: DraftKings two-sided player props from rendered DK pages (the owner's capture CSVs; never the DK API),
  markets Receptions, Receiving Yards, Rushing Yards, Passing Yards.
- Games: those kicking off AFTER this commit's push time (2026 week 14 onward).
- State: stats from prior weeks only; the depth snapshot strictly before the capture time; the injury report for
  that week if nflverse has published it. Otherwise m1 = 1, flagged `NO_INJURY_REPORT_FOR_WEEK_M1_EQUALS_1`. The
  2026 injury file is not timestamped, so its vintage is labelled.
- Exclusions are counted by reason: player ID not unique, fewer than 3 prior games, position/market mismatch, no
  snapshot, not two-sided.
- If a game has several captures, the latest capture before kickoff is used.

## Settlement
nflverse weekly player stats (independent of DK). The ESPN box score is a cross-check: disagreements over 0.5 are
excluded and counted. Pushes and voids are counted, not scored.

## Tests (k = 2, alpha = 0.025 each; game-clustered bootstrap, 2,000 reps, seed 20261205)
- F1: Brier(N2) - Brier(DK no-vig, POWER_V1 frozen v5) < 0.
- F2: Brier(N2) - Brier(P1R-B) < 0.

Stopping rule: the primary analysis runs once there are at least 300 graded rows from at least 20 games, or after
regular-season week 18, whichever comes first. Before then, only counts are reported (no Brier, no interval).
- Fewer than 30 games: labelled exploratory.
- Fewer than 5 games: withheld.

## Dependency
- Forward rows exist only if DK captures of NFL props continue (owner capture process).
- Without them this test cannot run, and it is reported as BLOCKED_NO_FORWARD_CAPTURES, not as a pass or a fail.

## Amendment E1 — enrollment gate (Dec 5 2026, owner audit #57 c7447142604; before any forward row exists)
`n2_price()` output alone is DIAGNOSTIC: its `kickoff_after_capture` field was a hard-coded label, not a check. Only
`n2_enroll.py` enrolls rows. N2's code, parameters and pricer are unchanged.

A row is ENROLLED only if all of these hold; otherwise it is kept with every failing reason:
- The capture file's SHA256 equals the receipt's; the receipt declares book DraftKings and source dk_rendered_page;
  any per-row book column says DraftKings.
- The market is one of N2's four. Both prices are valid American odds (integer, |x| >= 100). There is exactly one
  scheduled game.
- There is no conflicting duplicate identity (game, player, market, line); exact copies keep one.
- Time order is strict, with timezone-explicit times:
  freeze (2026-12-05T22:50:18Z) < capture < file receipt (Google Drive createdTime) < prediction < kickoff
  (nflverse gameday + gametime ET). A time equal to kickoff is rejected.
- Model inputs are hashed: capture, receipt, stats, injury file vintage, depth snapshot file, params, and the code.
- The public record (no prices) is pushed before kickoff; the push time is the prediction receipt. The
  price-bearing record stays local and its SHA256 is in the public record.
- If several captures exist, the latest ENROLLED capture before kickoff per identity is used. Nothing is added or
  priced after kickoff.
- Audit flags, not model changes:
  - a player with several teams or offensive positions in the depth snapshot;
  - snapshot team differs from the capture team;
  - conflicting duplicate injury statuses (N1 uses CSV order).
- Source authentication: the DK page bytes are not archived, so the book is DECLARED, not verified. Rows carry
  `UNVERIFIED_DECLARED_DK_RENDERED`, and results will be reported with that label.
Tests: `test_n2_enroll.py`, 12 synthetic gate cases including the owner's three counterexamples (pre-freeze capture,
post-kickoff capture, FanDuel), all rejected.

Correction (text only): "2026 week 14 onward" above is wrong. The binding rule is kickoff after the freeze, which
first applies to week 13's Sunday Dec 6 games (nflverse schedule; the Dec 3 KC @ LA game is before the freeze and
is excluded).
