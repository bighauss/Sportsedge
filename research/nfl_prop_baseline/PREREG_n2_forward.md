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

## Amendment E2 — gate hardening (Dec 5 2026, owner audit #57 c7447216231; before any forward row exists)
N2's model, parameters and pricer are still unchanged. `results/n2_frozen_manifest.json` fingerprints the frozen code,
the v5 engine, the P1 projector and pricer, both parameter files and the 2018-2025 training stats; enroll refuses on
any mismatch.
- Capture time: `capture_time_ct` (the field the frozen pricer reads) is required. An ISO `capture_utc`, if present,
  must agree to the minute (else CONTRADICTORY_CAPTURE_TIMES), and the pricer's returned capture time must equal the
  gate's.
- Book: every non-empty book label must be DraftKings (a conflicting second label is rejected).
- Team: the row's team must be one side of the scheduled game.
- Identity: one main line per (game, team, normalized player name, market). A second line or price set, including
  2.5 vs 2.50, rejects all copies.
- Odds and lines must be finite: NaN and ±Inf are quarantined, never a crash.
- Receipts: the prediction time is taken AFTER pricing. `enroll` marks rows PASSED_GATE_PENDING_RECEIPT only;
  `verify` marks a row ENROLLED only if the exact public record (git blob match) was pushed, by the GitHub server
  push timestamp (repository activity API), strictly before that row's kickoff. Nothing else counts.
- Still not independently verified by the module: the Drive createdTime is retrieved by the operator through the
  Drive connector and written into the receipt, and the DK page bytes are not archived. Results stay labelled
  `UNVERIFIED_DECLARED_DK_RENDERED` and are reported separately from any authenticated source.
- Coverage note: the frozen pricer matches player names exactly, so a suffix mismatch (e.g. "Jr.") leaves a row
  unpriced. These rows are counted as N2_DID_NOT_PRICE with the pricer's census; this is not fixed, to keep N2 frozen.

Tests: 20 synthetic gate cases (8 of them fail on the E1 version). End-to-end checks: the Dec 3 capture gives 0 of
80 passing; a SYNTHETIC 3-row file (not a capture, never committed) gives 1 row passing to pending receipt, with the
pricer's capture time equal to the gate's.

## Amendment E3 (2026-12-05, audit only; owner go in #57): WalrusQuant point-in-time audit

`n2_wq_audit.py` adds a `wq_audit` block to each priced row when `enroll` is given `--wq-injuries/--wq-depth/--wq-manifest`
(WalrusQuant sportsleader-data `nfl/injuries/2026.parquet`, `nfl/depth_charts/2026.parquet`, `manifest.json`).
It NEVER changes N2's inputs, prices, gate reasons or enrollment status. It reports what WalrusQuant had seen at
the capture time and flags differences from what N2 read. Input SHA-256s are checked against the WQ manifest.
- Depth: WQ '3WR 1TE' chart as of capture (valid_from <= t < valid_to), WR rank flattened as nflverse does. On the
  Dec 3 capture's 36 diagnostic rows WQ agrees with N2's depth rank 36/36. Both files are ESPN-derived, so this
  checks timing, not source independence.
- Injuries: FAIL CLOSED. Since ~2026-11-04 the WQ ESPN injury feed holds only the 25 newest entries per scrape
  (2-4 teams/day); its week-13 statuses agree with nflverse for 31 of 151 players. When fewer than 28 teams have
  rows first seen in the 7 days before capture, the row gets WQ_INJURY_FEED_INCOMPLETE and no injury comparison.
Tests: 13 synthetic audit cases (`test_n2_wq_audit.py`); the 20 gate cases still pass.

### E3.1 correction (2026-12-05; owner reproduction #57 c7447635474): per-feed / per-team freshness

Defect: E3 judged freshness from the newest observation across BOTH WQ files, so a 1-hour-old injury row let a
10-day-old team depth chart be compared as if current. Fix (audit only; N2, gate and status untouched):
- Freshness is tracked separately: injury feed (`WQ_INJURY_FEED_STALE`) and each team's '3WR 1TE' chart
  (`WQ_DEPTH_STALE_AT_CAPTURE`). A row with valid_from <= t confirms its state up to min(last_seen, t);
  confirmation older than 36 h or unknown (no last_seen) = unavailable, and that comparison is skipped.
- Any audit failure (bad/missing file, schema error, WQ manifest SHA mismatch) gives `WQ_AUDIT_UNAVAILABLE` with the
  error in `input_sha256.wq.audit_unavailable`; it never gates, delays or alters enrollment.
- The runner is committed (`run_n2_enroll.sh`, using the committed frozen parameter files). A failed WQ download
  enrolls without the audit.
Effect on real data: WQ re-confirms only some teams' charts each day (13-20 of 32 teams within 36 h on typical days;
6 of 32 in the Dec 5 10:16Z file), so many rows will be depth-unavailable. Dec 3 capture: 19 rows compared (KC),
19/19 agree; 17 LA rows unavailable (chart last confirmed > 36 h before capture). The E3 "36/36" figure is
superseded. Tests: 4 new cases fail on 1723dc8a and pass here; 17 audit + 20 gate tests pass. End-to-end with
a SYNTHETIC capture (not committed): normal, corrupt/mismatched WQ file, and failed WQ download all give the same
enrollment census.
