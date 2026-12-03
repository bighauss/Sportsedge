# research/eval_harness: reusable research evaluation harness

**PAPER / 0u / NON_COUNTED. Research only. Production never imports it, and it changes no production or frozen model.**

## What it does
| module | role |
|---|---|
| `guard.py` | Spent-holdout guard. CBB 2026-11-10..2026-12-01 is **refused at load time**: `SpentHoldoutError` is raised rather than the rows being silently filtered. Both adapters and `evaluate.check` call it. |
| `splits.py` | Chronological walk-forward splits (weekly, monthly or daily refits). Training rows are always strictly before the refit day. `check_chronological` asserts there is no lookahead. |
| `bootstrap.py` | Paired day-block bootstrap: 2,000 reps, seed 20261202, the same draw sequence as every CBB experiment since v2.1, so CIs reproduce exactly. **No CI is reported with fewer than 10 day clusters.** |
| `metrics.py` | No-vig probability, payout and EV; Brier, log loss, ECE (10 bins), tail calibration (PIT tail cells → TCE), MAE, bet return, and CLV (EV of the bet price under the closing no-vig probability). |
| `buckets.py` | Breakdown keys: EV bucket, odds range, model-probability bucket, favourite/underdog, CBB season phase, month. |
| `records.py` | Standard record plus provenance validation. A consensus line can never be labelled DraftKings. Each line carries a `close_trust` class. Only `verified_pregame_timestamp` and `snapshot_pre_commence` count as development-grade. |
| `evaluate.py` | `evaluate_market(records, point_arms, prob_arms, bet_arms)`: point accuracy against the market line, probability quality against market no-vig, and betting ROI/CLV broken down by EV, fav/dog, odds, phase and probability. |
| `report.py` | Markdown + JSON report with config sha256, harness code sha256, git head, Chicago timestamp, provenance table and the PAPER label. |
| `adapters/base.py` | The adapter contract. A new sport implements only `games()`, `lines()` and `predictions()`. |

## Adapters
| sport | games | lines (provenance) | model | development-grade? |
|---|---|---|---|---|
| CBB | frozen v2.2 dev table (2024-25, 2025-26) | ESPN core-odds close, DK / ESPN BET (`asserted_close_untimed`); cross-checked against the JDSB DK pre-tip snapshot (89.0% exact) | v2.2 frozen; v2.3 checkpoint full_lam200 | untimed but cross-checked; reproduces all published numbers |
| MLB | archangel0x01 Kaggle games (MIT, uploader-asserted) | `consensus:teamrankings` last snapshot before first pitch (`snapshot_pre_commence`); DK `last_listed` (`archived_final_untimed`, ESPN-derived) reported separately | naive Elo + EWMA runs (fixed constants, not tuned) | **yes for consensus (2018-2023)**; DK is not |
| NFL (audit only) | archangel0x01 NFL games | `consensus:teamrankings` pre-kickoff snapshot 2017-2023 | naive Elo (fixed constants) | yes (consensus); frozen NFL code untouched |
| NBA / NHL | SBRO archive (finned-tech mirror, scraper MIT) 2011-2022 | `unattributed:sbro` close ML (`asserted_close_untimed`) | naive Elo (fixed constants) | **no**: unattributed, untimed |
| CFB | ESPN FBS scoreboards 2023-2026 (results only, cached outside the repo) | registry ESPN close sample: 52 DK games (2026-10-22..25) and ~50 ESPN BET games (2025-10-23..25), `asserted_close_untimed` | naive Elo | **no**: about 100 untimed games, and no free DK CFB history exists |

## Verified against known results
`tests/test_cbb_regression.py` re-scores every CBB experiment from its row-level predictions, using the harness's own metrics and bootstrap. It reproduces **374 committed numbers** (MAE, log loss, Brier, TCE, ROI, CIs, verdicts):
* breakdown v2.2/v2.3 vs DK and ESPN BET;
* T1/T1b/T2 totals, T3 first-half variance, T4 ML suppression;
* E1-E5 ablations.

The experiment modules gained `build_rows` / `build` / `experiments` functions. Their own outputs were re-run and are byte-identical to the committed JSON. Headline examples: DK 2025-26 spread MAE 8.8456 (DK) / 9.1773 (v2.2) / 8.8625 (v2.3); T1 S1 V23_SKEW − DK log-loss CI [−0.00161, +0.00068]; E1 S1 MAE 8.7564.

## Run
```sh
python3 research/eval_harness/run_cbb.py research/eval_harness/reports              # CBB v2.2 / v2.3 standard report
python3 research/eval_harness/run_cbb_experiments.py research/eval_harness/reports  # E1-E5, T1-T4 re-scored
python3 research/eval_harness/run_baselines.py mlb|nfl|cfb|nba_nhl research/eval_harness/reports
python3 -m pytest -q research/eval_harness/tests     # data-dependent tests skip when local data is absent
```
Data stays out of git. That covers the JDSB DK snapshots (no licence), the player data, the archangel Kaggle files and ESPN raw. Reports hold aggregates only.

## Known harness defects (fixed, with regression tests)
* **H1**: records once shared one prediction dict per game, so a per-book arm written for book B overwrote book A's value. v2.3 MAE came out as 8.8634 instead of 8.8625. Fixed by copying the dict per record; covered by `test_records_never_share_prediction_dicts`.
* **H2**: a day-block CI over 3-4 game days produced nonsense, e.g. ROI 0.20 with CI [0.10, 1.15]. CIs are now suppressed below 10 day clusters; covered by `test_no_confidence_interval_with_too_few_day_clusters`.
