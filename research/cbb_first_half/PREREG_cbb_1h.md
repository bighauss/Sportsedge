# PREREG: C1H, the CBB first-half spread, total and team-total challenger (shadow, forward only)

Status: **PAPER / 0u / SHADOW, NOT ADOPTED.** This is research only. Nothing here is a validated play.

**Owner go (relayed Dec 12, 2026):** CBB is priced for full game and first half, for spread, total and team total. First half was a held item. This go covers building and backtesting only, **not adoption**.

**Freeze:** the commit that adds this file. Rows count only from the **Dec 13, 2026** slate onward.

## Model (frozen: `cbb_1h.py` plus `fit_2025_26.json`)

**Anchor:** DraftKings' own full-game main spread and total from the same morning capture. This is a derivative-market consistency model.

| Market | Mean |
|---|---|
| 1H margin (home) | μm1 = s_m × (−home FG spread) |
| 1H total | μt1 = s_t × FG total |
| 1H team total | (μt1 ± μm1) / 2 |

**Constants**, fitted on 2025–26 games before Jan 15, 2026 (n = 825), from Torvik pre-game projections joined to ESPN half linescores:

| Constant | Value | What it is |
|---|---:|---|
| s_t | 0.4706 | 1H share of the FG total; matches the pooled 0.474 audit figure |
| s_m | 0.5566 | 1H share of the expected FG margin |
| SD 1H margin | 9.95 | |
| SD 1H total | 10.24 | |
| SD 1H team total | 7.167 | |

Neither share is the 50% assumption.

These SDs are measured around a Torvik-based expectation, so they are conservative (too wide) around a DK anchor.

**Holdout** (n = 927, games from Jan 15, 2026): coverage at the TRAIN SD is 50.1% / 68.7% / 90.8% for the margin, against the normal's 50 / 68.3 / 90.

**Pricing:** normal with a continuity correction; whole lines push and are renormalised. Market = DK 1H two-sided price, multiplicative no-vig. 1H moneyline is out of the owner's scope and is not priced. Alts and props are out of scope.

## Exploratory evidence (not counted)

`exploratory_dk_20261205_11.json`: 438 rows from 157 games on DK Dec 5–11 morning captures, graded with ESPN halves. After A1 exclusions the regenerated file shows 416 rows from 149 games: log loss 0.6920 vs 0.6930, interval [−0.0060, +0.0037]. The reading is unchanged. After A2 (blank-team spread rows read as home), see below: 626 rows from 213 games.

| Metric | Model | DK |
|---|---:|---:|
| Log loss | 0.6929 | 0.6933 |
| Brier | 0.2499 | 0.2501 |

- 95% game-clustered interval for the log-loss difference: [−0.0056, +0.0045].
- Mean |model − DK| = 1.7 percentage points.

**Reading:** no edge is shown. DK's 1H lines are almost exactly what this derivation gives. The forward test asks whether any small, consistent gap survives.

## Primary test (k = 1)

**Population:** every DK morning capture `cbb_lines_YYYYMMDD_morning.csv` dated on or after Dec 13, 2026, whose hash comment receipt (meta-muse-ai, #687) was posted before the cutoff (`COMMENT_RECEIPT_BEFORE_CUTOFF`). That covers all two-sided 1H Spread, 1H Total and 1H Team Total rows with a main FG spread and total anchor, graded with ESPN half linescores. Pushes are excluded.

**Pricing exclusions:**
- Tennessee Volunteers;
- Hawai'i @ Northern Illinois;
- all Illinois college teams.

These rows are excluded from scoring.

**Metric:** mean log loss of C1H minus DK no-vig.

**Inference:** game-clustered bootstrap, 2,000 reps, seed 20261213, two-sided α = 0.05. C1H passes only if the upper 97.5% bound is below 0. There is no clean incumbent: the live-lane 1H pricer is defect-flagged (1H margin SD 7.77 vs 10.38 realized). So DK is the bar, and the incumbent comparison is reported as secondary wherever its rows exist.

**Stopping:** stop at 800 graded rows from at least 250 games, or on Mar 8, 2027, whichever comes first.

**Futility:** at 400 rows, if the point estimate is worse than DK by more than 0.01, record FAILED.

## Not allowed

- Refitting the constants after the freeze.
- Using any capture without a before-cutoff receipt.
- Backfilling.
- Using a closing line or any post-capture input.

A FAILED result retires C1H as frozen.

## Amendment A1 (Dec 12, 2026, before any counted row)

`cbb_1h.py` now enforces the pricing exclusions listed above as `OWNER_PRICING_EXCLUSION`. "All Illinois college teams" is implemented as:

- Illinois, Illinois State, Northern Illinois, Southern Illinois, SIUE;
- Eastern Illinois, Western Illinois, UIC, Loyola Chicago;
- Bradley, DePaul, Northwestern, Chicago State.

Only Tennessee Volunteers is excluded among Tennessee teams. No constants changed.

## Amendment A2 (Dec 12, 2026, before any counted row)

Some DK capture days leave the `team` column blank on Spread and 1H Spread rows. These days are Dec 9–11, part of Dec 5, and possibly later.

Before this amendment, those games failed as `NO_FG_ANCHOR` (full game) or `SPREAD_TEAM_UNMATCHED` (1H). As a result, forward counting on such days would have been empty.

`cbb_1h.py` now reads a blank team on these two markets as the home line, which is the DK capture convention. This was checked on all morning captures from Dec 4 to 11:
- the moneyline favourite agrees with the blank-team spread sign in 154 of 155 games (the exception is near a pick'em);
- the sign of each blank 1H spread matches the full-game spread in every game.

No constants or model logic changed. The new test `test_blank_team_spread_is_home_line` fails on the A1 code and passes on A2.

The exploratory file was regenerated, and it is still not counted:
- 626 rows from 213 games;
- log loss 0.6909 vs DK no-vig 0.6930;
- 95% interval [−0.0062, +0.0020];
- the interval includes zero, so there is still no edge.

## Amendment A3 (Dec 13, 2026, about 02:30Z, before any Dec 13 game has tipped)

Owner ruling, given in the session and recorded in #687: "Price 1H moneyline". "Need these on card."

**1H moneyline is added as a secondary family.**
- Model: under the frozen normal, the home team wins the half when the 1H margin is 1 or more. A tied half (|margin| < 0.5) is assumed to push (`TIE_PUSH_ASSUMED`). DK's two-way 1H ML settlement rule is not verified here.
- The owner's ML band of −179 to +199 applies.
- Scoring: the same metric, reported **separately**. It is not part of the primary k = 1 test.

**Primary test unchanged.** Its population, metric, stopping and futility rules all stay as written: 1H Spread, Total and Team Total from receipted morning captures. No constants changed.

**Card placement.** By owner ruling, C1H rows go on the delivered CBB run-it card. They are ranked with the full-game plays under the same lane caps and labeled `DK_FG_LINE_ANCHORED` / `UNVALIDATED`. This is a presentation ruling, not adoption: PAPER / 0u, with no stake or validation claim.

## Amendment R1 (Dec 19, 2026, owner go "Do what you recommend"; input-side only, prospective)
- Defect: on neutral-site games ESPN sometimes swaps the home/away labels between the pregame slate and the finals (Dec 5 event 401929280; Dec 12 event 401920897, Villanova–Wisconsin). The DK capture keeps the pregame orientation, so the frozen scorer finds no matching final and drops the game. The drop does not depend on the result.
- Repair: before scoring, `research/cbb_daily/frozen_inputs.py reorient-finals` restores the pregame labels on events that are neutral-site in both the slate and the finals and have the same two teams. Only `homeAway` moves; each team keeps its own score and linescores. A swap at a non-neutral venue is not repaired and stays dropped.
- The scorer code, constants, fit, window and decision rule are unchanged; the pinned sha256 still holds.
- Applies to slates from 2026-12-19 on. Slates already graded keep their original grade (no regrade after outcomes were seen).

## Amendment A4 (proposed Dec 27, 2026; input-side only, prospective; takes effect only with an owner go recorded on #687)
- Defect: a morning capture whose full-game Spread is signed against the Moneyline favourite (or whose sign cannot be checked) moves the anchor `mu_m1 = s_m * (-home spread)` to the wrong side, so every 1H Spread and Team Total in that capture is priced from a flipped margin. The 1H scorer had no sign check; `models/cbb/cbb_capture_sign_guard.py` already refuses such files on the full-game and BO1 paths.
- Repair: `cbb_1h.py` runs `require_spread_sign_convention` on each morning capture dated on or after `GUARD_FROM` (2026-12-27). A refused capture is held whole under its census code (`SPREAD_SIGN_CONVENTION_MISMATCH` or `SPREAD_SIGN_UNCHECKED`) and contributes no rows. The refusal depends only on the capture, never on results.
- Multiplicity (added after the #687 hostile denominator test, comment 8113924854 thread): from `GUARD_FROM`, a date listed twice, an identical repeated 1H quote (same market, team, line and both prices) and an identical repeated final for one ESPN event id (within a file or across dates) each count once (`REPEATED_DATE`, `DUPLICATE_QUOTE`, `DUPLICATE_EVENT`). Duplicates that conflict (different prices for one market/team/line, or different scores/teams for one event id) are held whole (`CONFLICTING_QUOTE`, `CONFLICTING_FINAL`), never first-wins. Without this, copies advance the 800-row / 250-game stopping rule with no new information.
- Cross-date identity (added after the #687 exact-head review): finals are checked for conflicts across the finals of every *admitted* listed date (a unique morning capture, and a receipt when a receipt log is given) before grading. Finals of a date that is not admitted are never read, and an unreadable finals file on a prospective admitted date is reported (`UNREADABLE_FINALS`, also for a path that is not a regular readable file) instead of stopping the run. Each prospective finals file is read once; that single parse serves both the conflict check and grading, and the sha256 of the exact bytes is written to the output (`finals_sha256`). So the order dates are listed in cannot pick a score. After grading, a prospective event already graded on a pre-`GUARD_FROM` date is dropped (`DUPLICATE_EVENT`; the original grade stands), and an event graded on two prospective dates is held on both (`EVENT_ON_MULTIPLE_DATES`: which capture was pregame is ambiguous). An event id that matched no capture game suppresses nothing. Quote identity: a 1H Total ignores the team field, and prices compare as numbers.
- Left for an owner ruling, not changed: a fixed, hash-pinned outcome-file universe independent of the caller-listed dates (the listed dates are not an authenticated complete census); whether both selections of one 1H Spread (home −x and away +x) count as two rows; same matchup/date under two different event ids; census units (rows, events and slates are mixed); prereg bootstrap seed 20261213 vs code default 20261212.
- Constants, fit, model math, window, metric and decision rule are unchanged. Slates before `GUARD_FROM` keep their original grade (no regrade after outcomes were seen). The file's sha256 changes; re-pin on adoption.
- Tests: `test_flipped_spread_sign_capture_is_refused_not_priced` and `test_unreadable_sign_capture_is_held` fail on the pre-A4 code and pass on A4; `test_convention_capture_still_grades_under_guard` and `test_sign_guard_is_prospective_only` pass on both.
