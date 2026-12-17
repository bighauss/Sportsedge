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
| Market pricing | Partial | Priced: ML, spread, total, both team totals, 1H total, 1H spread. Not priced: props (one-sided), alt lines, quarters. Team totals use independent normals (implied total-to-team correlation ≈ −0.07); not re-fit. |
| Calibration | Missing | No fitted calibration. C431-A (#793) is the preregistered totals bias repair; its forward test (n=300) has not started. |
| Historical backtesting | Partial | Totals bias backtest (+5.51 pts, n=484); bowl market-rule test (0/10 cells survive). No side/ML backtest of the model itself. |
| Screenshot intake | Partial | `tools/parse_dk_cfb_boards.py`, `models/cfb/cfb_dk_csv_intake.py`, bridge `normalize_cfb`. Canonical screenshot-to-card path runs through the Control Center (#780, CBB lane). |
| Canonical execution | Partial | `sportsedge/runit/dispatch.py` `_execute_cfb` on #780 (always PAPER_NOT_CERTIFIED). Bowl availability gaps vs #790 reported in #687; fix needs #790 merged first. |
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
| Availability / opt-outs | Manual file required for postseason; live-intake checks and the bowl review guard are on #790. |
| Totals bias | Bowl Over leans withheld as `BIAS_SUSPECT_431` until C431-A passes. |
| Same inputs, same card | Two runs on identical bowl inputs produce identical card, receipts and run JSON (except the per-run `run_id`). |
| Live fixture check | Blocked in agent sandboxes: no CFBD key here. |

## Shared-interface notes for the common contract

- Reusable as-is for other sports: per-run receipts (sha256 of original bytes), the frozen-model sha pin, `run_id` as the only non-deterministic output field, PAPER ledger hash chain.
- CFB-specific and should not be forced on others: opponent-adjusted CFBD advanced stats, week-faded talent prior, bowl opt-out file, postseason week remap.
