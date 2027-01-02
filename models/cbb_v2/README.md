# SportsEdge CBB v2 Candidate (`models/cbb_v2/`)

**Status:** `UNVALIDATED_CANDIDATE_PAPER_0U` — Built for independent review by the Integration Auditor and Claude. No activation, no card use, PAPER/0u only. Frozen files (`models/cbb/sportsedge_cbb_model.py`, `cbbd_native`, `engine/sportsedge_v5.py`) are untouched.

## Architecture
- `data_layer.py`: Loads free/public hoopR schedules & team boxes (2018–2027), player boxes (2022–2027), 1H/2H/OT linescores, historical ESPN closing odds on disk (2019–2026), and strictly prior-season (`t-1`) Torvik CSVs. Includes hard `validate_external_ratings_no_leakage()` guard.
- `efficiency.py`: Strictly chronological daily Ridge opponent-adjusted `AdjO`, `AdjD`, `AdjEM`, `AdjT`, MOV-damped Elo, and rolling season scoring-level tracker. Only D1-vs-D1 games prior to date `D` enter the solve for date `D`.
- `features.py`: Point-in-time feature pipeline covering all blueprint families (efficiency/tempo, prior-season Torvik prior, four factors, shooting & 3P regression, player/roster/transfer availability from `player_box`, venue/HCA/altitude, rest/travel, matchup/style interactions, consistency/momentum & 1H splits), plus an exact point-in-time replica of the frozen CBB model and `apply_injury_scratch()` for live/late-scratch adjustments.
- `simulator.py`: Vectorized correlated 1H/2H + 5-minute OT Student-t Monte Carlo game simulator with convergence verification across 10k–250k simulations.
- `backtest.py`: Strict chronological expanding walk-forward backtest (2023–2026 OOS; 2026–27 final holdout), greedy forward feature-family ablation, paired bootstrap 95% CIs, ML calibration by decile, ATS/totals vs closing line, and break-it checks.
- `test_cbb_v2.py`: Unit, leakage, late-scratch, simulator, and frozen-file SHA-256 tests.

## Quick Run
```bash
PYTHONPATH=. python3 -m unittest models.cbb_v2.test_cbb_v2 -v
PYTHONPATH=. python3 -m models.cbb_v2.backtest
```

See `REVIEW_PACKET_CBB_V2_20270102.md` for full out-of-sample tables, CIs, kept/rejected feature families, external ratings audit, holdout results, and honest caveats.
