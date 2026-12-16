# NFL workspace challengers, frozen into the repo (Dec 12 2026). PAPER / 0u, not the card

These were in the owner's workspace only (#687, `docs/MODEL_STANDARD.md` order of work, item 3). They came from Rocky's handover bundle `handover_20261212.zip` (2,607,122 bytes, sha256 `ff14edbcfe55c46eceb0083a2351497073c59aed172e98bdc9645613a793f15a`). Every file matched the bundle MANIFEST hash before copying.

**Frozen as received.** `FREEZE.json` lists the sha256 of every file. `test_challenger_freeze.py` fails if any of them changes. A change is a new versioned challenger with its own test plan, never an edit. The frozen card of record (v5 / r5 lane, `runit_nfl.py`) is unchanged and does not import any of this.

| Folder | What it is | Can it run here? | Status / flags |
|---|---|---|---|
| `n2_ngs/` | N2 × NGS multiplier challenger: Receptions, Receiving Yds, Rushing Yds. Test plan, reconstruction gate, fit code, audit records. | No. Needs the 33 MB NGS working data and the N1/N2 params in the workspace (not bundled). `pull_ngs.py` re-pulls the public nflverse NGS parquets. | TRAIN fit is **construction only**. DEV 2025 suspended by test-plan amendment A1 (no point-in-time NGS, no 2025 DK lines). The judgment is forward-only. `test_pull_ngs.py` needs the local parquet, so `conftest.py` keeps it out of the suite. |
| `exp1_workload/` | Exp 1 workload / role-state challenger (carries, targets, attempts), v2 package, frozen params. | No. Needs the workspace player-week, depth, injury and PBP panels. | **Point-in-time flag:** fit and 2025 validation draw game margins from the **closing spread** (`data.closing_spread_margin`). That breaks the no-closing-lines rule for historical fits, so the reported +0.52 log-score gain is **not clean evidence**. A clean re-run needs a pre-game spread or a market-free margin. |
| `lane_a/` | Lane A free-models engine and card gates (recalibration + ≥6-pt disagreement guard). | No. `lane_a_card_gates.py` imports `sportsedge.lane_a_recalibration`, `sportsedge.devig` and `sportsedge.edge_floors`, which **do not exist in this repo**. It came from another codebase (its header cites "PR #2874"), not from this repo's `sportsedge/` package as the bundle note says. | Record only. |
| `d1_anchor_confirmation/` | Rocky's Dec 12 note that D1 anchor rows ride the N2 props window files. | n/a | D1's code and freeze record are **not** in the bundle or the workspace. |

**Not in the bundle** (bundle MANIFEST "NOT FOUND"): N3 code and test plan (cited commit `c5384120`), D1 code and freeze record, and the N2 finer-range code (cited `1df699aa`). Neither commit is in this repo either. Those stay `UNVERIFIED`.

**Kept out of the public repo on purpose** (hashes in `FREEZE.json` → `excluded_from_public_repo_sha256`; held privately in the session scratchpad):
- `n2_ngs/prop_history_20261206/`: its own admission terms say *PRIVATE INTERNAL BACKTEST USE*. The source repo has no license, and the odds came via The Odds API (FanDuel prices).
- `n2_enroll_2026-12-06_public.json`: DK prop lines, one row per enrolled player.
- `exp1_workload/output/fixture_sea_rb.json`: DK no-vig comparisons. `val_part_*.json`: 2.9 MB of row-level validation output. The summary `validation_2025.json` is kept.
- Bundle folder `03_graded_december_cbb/`: graded cards with DK prices. These belong in the encrypted evidence route, not git.
