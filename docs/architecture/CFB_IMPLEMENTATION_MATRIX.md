# CFB implementation matrix (SportsEdge unified architecture)

Status as of 2026-12-17, from `main` at the time of writing plus the open CFB PRs named below.
The common architecture matrix is kept by the CBB lane; this is the CFB sport matrix it links to.
"Present" means code exists on `main` with tests. It does not mean validated: every CFB output is
still PAPER / 0u (`MODEL_UNVALIDATED_PAPER_0U`). Statuses are from reading the repo, not from a live run.

| Component | Status | Where it lives / what is missing |
|---|---|---|
| Historical database | Partial | `research/cfb_bias/cfb_bias_backtest.py` (CFBD, 2026 wks 4–12 on demand); `research/cfb_bowls/bowl_hunt.py` (bowl closing lines 2006–2025, cfbfastR-data + ESPN finals). No retained warehouse: each run re-fetches. |
| Current data feeds | Present | `models/cfb/cfb_run_it.py` `capture_cfbd` (CFBD, opt-in postseason), Open-Meteo with NWS fallback, receipts + encrypted private archive. Needs `CFBD_API_KEY`; unavailable in agent sandboxes. |
| Advanced analytics | Present | CFBD season advanced stats (PPA, success rate, explosiveness, havoc, field position) shaped per team with vintage gates. |
| Feature engineering | Present | Frozen model: opponent-adjusted matchup points, talent/returning prior faded by week 6, rest/travel time zones, weather, injuries/opt-outs via manual file. |
| Mathematical models | Present (frozen) | `models/cfb/sportsedge_cfb_model.py`, sha-pinned; normal margin/total distributions (SD 15.5 / 15.0 / TT 11 / 1H 11). |
| Machine learning | Missing | No fitted ML model. `cfb_push_challenger.py` is a rules challenger. |
| Simulations | Missing | No drive or game simulation; pricing is closed-form normal. CFB-specific drive simulation is open work. |
| Player projections | Partial | `project_prop` usage projections for rush/rec/pass yds and receptions; props are one-sided on DK, so never priced (no no-vig pair). |
| Market pricing | Partial | Priced: ML, spread, total, both team totals, 1H total, 1H spread. Alt spreads and alt totals are priced since #799 (owner-approved for development Dec 17 2026, merged Dec 21 2026). Not priced: 1H ML, props (one-sided), alt team totals, quarters (see audit below). Team totals use independent normals (implied total-to-team correlation ≈ −0.07); not re-fit. |
| Calibration | Missing | No fitted calibration. C431-A (#793) is the preregistered totals bias repair; its forward test (n=300) has not started. |
| Historical backtesting | Partial | Totals bias backtest (+5.51 pts, n=484); bowl market-rule test (0/10 cells survive). No side/ML backtest of the model itself. |
| Screenshot intake | Partial | `tools/parse_dk_cfb_boards.py`, `models/cfb/cfb_dk_csv_intake.py`, bridge `normalize_cfb`. Canonical screenshot-to-card path runs through the Control Center (#780, CBB lane). |
| Canonical execution | Partial | `sportsedge/runit/dispatch.py` `_execute_cfb` on #780 (always PAPER_NOT_CERTIFIED). Bowl availability gaps vs #790 (merged Dec 21 2026) reported in #687; #780 still needs that fix. |
| Ranking and sizing | Present (PAPER) | `finalize`, lane caps, owner price scope, `BIAS_SUSPECT_431` bowl-Over hold; 0u. |
| Grading and settlement | Present | `cfb_run_it_grade.py`, `cfb_grading.py`, `cfb-grade.yml`; hash-chained PAPER ledger. |
| Challenger models | Partial | `cfb_push_challenger.py`; C431-A (#793) and its shadow log (#795), both drafts. |
| Sentinel | Missing | No CFB sentinel hooks found. |
| Dashboard | Missing | No CFB dashboard integration found. |

## Bowl-season readiness (CFB-specific)

| Need | Status |
|---|---|
| Postseason fixtures | Opt-in `--include-postseason`; bowls passed as last regular week + 1. |
| Neutral site | CFBD `neutralSite` required; neutral bowls get HFA 0 (end-to-end check in `research/cfb_bowls/test_bowl_readiness.py`). |
| Kickoff time | CFBD `startTimeTBD` games are withheld (`KICKOFF_TIME_TBD`) by the runner and the DK intake (#800, merged Dec 21 2026), so a placeholder start never drives the vintage, kicked-off or weather checks. When a line record carries `kickoff_ct` (58/58 in the Nov 21 capture), the runner withholds a game whose DK and CFBD kickoffs differ by more than 20 minutes. The DK CSV intake writes no `kickoff_ct`, so games from that route get no such cross-check. |
| Neutral-site travel | Known model limit, not changed: the frozen model skips the time-zone travel penalty at neutral sites, so neither bowl team's travel is modelled. A change would be a formula change and needs the owner's word. |
| Availability / opt-outs | Manual file required for postseason; live-intake checks and the bowl review guard are on main (#790, merged Dec 21 2026). |
| Totals bias | Bowl Over leans withheld as `BIAS_SUSPECT_431` until C431-A passes. |
| Same inputs, same card | Two runs on identical bowl inputs produce identical card, receipts and run JSON (except the per-run `run_id`). |
| Live fixture check | Blocked in agent sandboxes: no CFBD key here. |

## Market pricing gap audit (DK CFB)

Evidence: the only retained DK CFB capture, `models/cfb/lines/2026-11-21_dk.json` (58 games, 339 prop
rows), the intake parsers (`tools/parse_dk_cfb_boards.py`, `models/cfb/cfb_dk_csv_intake.py`) and
`price_game` in the frozen model. No live board was read for this audit.

| DK market | Captured | Priced | Gap |
|---|---|---|---|
| Moneyline | 55/58 | Yes | 3 games had no moneyline in the capture |
| Spread | 58/58 | Yes | none |
| Total | 58/58 | Yes (bowl Overs held, #431) | bias repair pending (C431-A) |
| 1H spread | 58/58 | Yes | none |
| 1H total | 58/58 | Yes | uses 0.5 × full-game total, SD 11; not calibrated |
| Team totals | home 27/58, away 25/58 | Yes | capture only where DK posts them |
| 1H moneyline | No | No | not captured; DK's 1H tie rule must be read before pricing |
| Alternate spreads / totals | #799: intake keeps each rung, oriented to CFBD | #799 (merged Dec 21 2026) | owner-approved Dec 17 2026; priced from the frozen normal through the shared ladder pricer (`models/common/alt_line_pricing.py`), with whole-point pushes, ladder-order and main-line checks and the +250 cap per rung; the tails are not calibrated on real alt results (no history yet) |
| Alternate team totals | No | No | next to evaluate; the shared pricer applies, but team totals use independent normals that are not re-fit |
| Quarters, 2H | No | No | not captured; 2H posts at halftime |
| Player props (pass/rush/rec yds) | 339 one-sided milestone rows | No | no under price, so no no-vig pair; two-sided O/U capture needed before any pricing |

Any new priced market changes the production pricing path (`models/` is protected), so it needs
owner authorization and a manifest. Alt ladders priced from one distribution must not be treated as
independent plays when ranked (they share the same outcome). On #799 every rung shares its main
market's correlation signal, but that cap alone lets opposite sides through; `STACK_CAP_ALT` in
`lane_caps` (#799) keeps at most one play per alt group.

## Next markets: evaluation (Dec 17 2026)

| Market | DK posts it (Dec 12 captures, coverage inventory) | Can it be priced now? | Recommendation |
|---|---|---|---|
| Alternate team totals | 40 rows | Yes: the #799 ladder pricer on each team's projected points with SD_TT 11.0 (an audit measured 10.99 for main team totals); the shared-signal cap alone lets opposite sides through, so the new market must be added to `STACK_CAP_ALT` in `lane_caps` | Small increment on #799 (intake `Alt Team Total` rows keyed by team and line); needs the owner's OK because it is a new priced market |
| 1H moneyline | 15 rows | No | The price depends on the chance of a halftime tie and on DK's tie rule. The frozen normal (SD_1H 11) puts at most about 3.6% on an exact 1H tie, a figure never checked against real half scores. Leave unpriced until a 1H tie rate is fit on CFBD line scores and DK's rule is read |
| 1H team totals | 0 rows | No | DK posted none |
| Quarter spreads / totals | not captured | No | `sportsedge/markets/period_share_fit.py` already knows CFB quarters, but no CFB quarter shares have been fit; capture and a fit come first |
| 2H markets | posted at halftime | No | Live-only, outside the pregame card |

## Shared-interface notes for the common contract

- Reusable as-is for other sports: the alternate-line ladder pricer (`models/common/alt_line_pricing.py`, #799; same math as CBB's native score model), per-run receipts (sha256 of original bytes), the frozen-model sha pin, `run_id` as the only non-deterministic output field, PAPER ledger hash chain.
- CFB-specific and should not be forced on others: opponent-adjusted CFBD advanced stats, week-faded talent prior, bowl opt-out file, postseason week remap.

## Challenger status, Dec 26 2026 (local branch, not merged, PAPER / 0u)

`research/cfb_drive_sim/` holds a separate challenger. It is built and scored, not wired into a runner or a
card, and the frozen model above is unchanged. Numbers and failures: `RESULT.md` in that folder.

| Component | Status now | What is still missing |
|---|---|---|
| Drive simulation: possessions, clock, field position, score state, garbage time, halves, quarters | Built; six of six prereg rules passed on 1,537 games of 2025-2026 | DraftKings' close is still more accurate |
| Overtime by season's rules (2018 and before, 2019-2020, 2021 on) | Built | Rate simulated 4.2%, seen 5.0% |
| Player workloads (pass, rush, receive, INT, anytime / 2+ / first TD) reconciled to the team | Built; four of four prereg rules passed against a trailing mean | Inactive list, longest plays, kicker by name, defensive players |
| Correlated markets and full board through `JointDraws` and `price_board` | Built | Book rules for voids stay with the caller |
| 1H moneyline, quarters, 2H, alternate team totals | Priced by the challenger's draws | DraftKings' tie rule for the 1H moneyline; no captured quarter lines to compare |
| Signed talent in the ratings (v2) | Confirmed on held-out seasons as an input | 2027 forward test (`PREREG_v2.md`) |
| Line and sack efficiency | Tested, no gain, not kept | |
| Transfers, coaching changes, bowl motivation, opt-outs | Not in the challenger | No source with a dated, pre-game record was found |
