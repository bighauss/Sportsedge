# CBB full-game team-total Overs — frozen prospective protocol

**PAPER / 0u / NON_COUNTED. No model, coefficient, staking, or gate change.**
Protocol dated Dec 4, 2026 CT. This commit is the preregistration of the design,
not the start of enrollment. Enrollment is blocked until the freeze receipt below
is complete and committed before any eligible game starts. No earlier row counts.

## Source and hypothesis (development only)

- Work order: https://github.com/bighauss/Sportsedge/issues/57#issuecomment-7431218320
- Rocky/Muse segmentation: https://github.com/bighauss/Sportsedge/issues/57#issuecomment-7431226715
- 1,205 graded development rows: overall team-total Overs +20.7% ROI,
  interval [+0.7%, +41.6%]; Unders -27.6%.
- H1 candidate: full-game team-total Over, **away underdog**, role stamped
  pregame from the closing spread, **no projection-minus-line threshold**.
  Development cell n=74, 52-22, +45.5% ROI, clustered CI [+17.5%, +74.0%].
  Away Overs n=103 +31.5%; underdog Overs n=86 +40.2%; home Overs n=55
  +0.4%; favourite Overs n=50 -4.4%. Projection-gap cells fade as gap grows;
  no such gap cell excludes zero. Gate D-era concentration and Dec 1 negative
  slice limit confidence; Dec 4 overall TT Overs went 5-7, -2.60u.
- The development pool, Dec 4 card, and Dec 1–3 failed first-half successor
  window are not eligible prospective observations. None of these findings
  is a release claim. Under and 1H rows are not enrollment or selection targets.

## Pre-enrollment freeze receipt (mandatory; no outcome access)

Record protocol commit SHA and UTC timestamp, unchanged current model/config
and card selection version hashes, exact frozen Platt slope AND intercept
and the mapping formula/source fit cutoff/hash, archive and grade schema hashes,
and the exact captured-close designation and settlement convention. Owner clarification (Dec 4 CT): the Dec 3 study already froze intercept
**a = -0.0066** and slope **b = 0.4914**, and posted them to #57. The specified
Platt convention is `sigmoid(a + b * logit(p_raw))`; confirm the original
study's convention, fit cutoff and source hash against its record before
activation. No new fit or rounding beyond the supplied frozen constants.
The owner identifies Rocky's existing daily DraftKings closing captures as
the designated source, beginning with the Dec 5 CT slate. These inputs are
reported available in Rocky's workspace; the remaining issue is access/wiring
and a complete immutable receipt, not a request for new data or parameters.
If any receipt item is unavailable, status is BLOCKED_PRE_ENROLLMENT.
Do not use prospective rows to estimate parameters.
Recalibration is a reported sidecar only; raw probabilities and card selection
remain unchanged.

## Prospective enrollment and immutable denominator

1. Use exclusively our archived original DraftKings pregame closing captures.
   Capture must be timestamped before tip, independently receipted/hash-bound,
   with exact event/team IDs, full-game period, exact team-total line, and
   both Over and Under prices on that same line. Preserve raw capture receipt
   and observation time; reject missing, ambiguous, mismatched or post-tip
   quotes. No ESPN untimestamped archive, market-implied team totals, estimated
   prices, or retrospective reconstruction qualifies. Use one receipt-designated
   close per event/line; no best-of-snapshots or post-settlement choice.
2. Run the existing frozen raw-only paper selection path at the captured close
   before tip. Enroll its full-game TT Over selections; do not add a confidence,
   gap, or probability cutoff, apply Platt to selection, alter card ranking, or
   enroll Under/1H/alternate duplicate rows. Preserve all attempted markets,
   including omissions/rejections, in a census. The retrospective pool concerns
   selected card rows, so selection-policy identity is required for comparability.
3. One immutable row per event/team/period/market/line/side at the designated
   close; reject ambiguous duplicate identities. Freeze enrollment order by
   kickoff UTC, canonical event ID, team ID, line, receipt hash; no outcome
   dependence. Record original raw model probability and prediction time, both
   prices, model/config hash, no-vig probability, Platt-reported probability,
   role and venue, signed projection-minus-line gap, game total and capture
   receipt ID before seeing the final. Projection itself must predate tip.
4. Role is derived from the same verified pregame closing spread: away
   underdog = selected team is the listed away team and its spread is positive
   (home spread negative). Pick'em, missing/ambiguous role and exact zero are
   not H1; log separately. No later ratings/closing correction may change
   frozen role. Home/away is fixture designation, not venue inference.
5. Finish the first 200 eligible graded TT Over rows in enrollment order,
   including pushes. Do not discard unresolved earlier rows to reach target.
   Grade W/L/P from official final team score with the frozen market settlement
   rules; keep void/ungraded rows and reasons in the attempted census. Definitive
   voids do not count as graded W/L/P. No retroactive counting or replacement
   of source rows; no repeated looking for a better stopping point.

## Endpoints and decision rules

- All 200: report hypothetical unit-return ROI (W = decimal price minus one,
  L = -1, P = 0), W/L/P counts and 95% whole-game cluster bootstrap on paired
  row profit (10,000 draws, seed 20261204, block unit canonical event ID;
  fewer than five nonempty blocks = no interval; fewer than 30 exploratory).
  Print seed, block count, unit, reps and refusal/state. This is simulation
  accounting, not stake advice or official count.
- Market no-vig = each exact paired implied probability divided by the
  sum of both implied probabilities. On identical decisive W/L observations,
  report raw, frozen-Platt, and market Brier and log loss side by side; omit
  pushes from binary Brier consistently. Report the paired Brier deltas and
  same-event cluster intervals; retain probabilities without adjusting to
  realized outcomes. Both reported probabilities must be frozen pregame.
- H1 away-dog subset: prespecified, no gap filter. In enrollment order,
  at the first 75 newly graded away-dog TT Over rows, falsify if ROI <= +5%
  OR decisive win rate <= 56%. If 75 such rows have not accrued inside the
  first 200 overall, label H1 insufficient at the 200-row evaluation; the
  standalone 75-row checkpoint may finish later without changing the overall
  cohort or restarting it. If falsified, no rescue or retuning; report the
  remaining 200-row results descriptively.
- Overall success requires **positive ROI with the lower 95% limit above zero
  AND Brier strictly below market** on matched rows. Evaluate raw and reported
  Platt separately on the same observations; Platt adoption additionally
  requires lower paired Brier than BOTH raw/current model and market, positive
  ROI evidence and a distinct authorized promotion review. A positive point
  estimate, missing CI or ambiguous data does not pass. H1 is not promoted
  merely by surviving its 75-row falsification check.
- Descriptive fixed controls: home vs away, favourite vs underdog (pick'em/
  unknown separate), signed projection-gap bands (1–2 and 3+ as reported
  development diagnostics), game-total levels reported as raw numeric
  distributions only until exact predeclared breakpoints are supplied.
  No post-hoc subgroup selection or new thresholds. No independent claims
  from overlapping cells, no introduction of the rejected 1H successor.

## State and reporting

Register this protocol before the next eligible row. Target start is the Dec 5
CT slate, subject to the pregame freeze receipt. Use Rocky's daily closing
capture rather than the morning card or the evening preview. The feed owner
must expose original capture bytes/receipt and paired prices to the unchanged
pricing path, with the raw pregame prediction and frozen Platt sidecar written
before tip. Record the input and output paths and hashes on #57. Do not claim
activation from this documentation commit: the separate capture workspace is
not mounted in this lane. If a game tips before wiring/receipt, it is ineligible;
no backfill. Current state: COMPLETED_BUT_UNVERIFIED (design); enrollment
BLOCKED_PRE_ENROLLMENT (wiring and provenance receipt). Report on #57: DONE / STATE / NEXT /
BLOCKED, exact immutable paths, hashes, complete attempted/eligible/settled
denominators, candidate checkpoint disposition, all three Briers, ROI interval
and block metadata. No certification or production promotion.
