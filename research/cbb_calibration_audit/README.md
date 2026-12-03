# CBB calibration audit + challenger v2.1 (research only — PAPER / 0u / NON_COUNTED)

Branch `grok-cbb/calibration-audit-20261202`. Production CBB models are untouched; nothing here is wired into pricing, cards or staking.

## Data (free, public)
* ESPN public scoreboard (`site.api.espn.com/.../mens-college-basketball/scoreboard?dates=YYYYMMDD&groups=50&limit=500`): finals, neutral flag, per-half linescores.
* ESPN core odds (`sports.core.api.espn.com/v2/.../events/{id}/competitions/{id}/odds`): provider **DraftKings (id 100)** open/close spread, total, moneyline; **ESPN BET (id 58)** labelled separately as a non-DK benchmark. Providers "ESPN Bet - Live Odds" (59) and "DraftKings - Live Odds" (200) are **excluded** (possible in-game prices = future information).
* Coverage: 2024-25 ESPN BET only (5,638 games with close total+spread); 2025-26 DraftKings 4,624 + ESPN BET 1,238; 2026-27 (to 2026-12-01) DraftKings 1,352.
* Caveat: "close" is ESPN's recorded value; capture time is not attested. Market data is used only as a benchmark, never as a model input.

## Reproduce
```
python3 research/cbb_calibration_audit/fetch_espn.py          # raw -> $CBB_ESPN_RAW (default /workspace/cbb_audit_grok/espn_raw)
python3 research/cbb_calibration_audit/build_dataset.py       # -> /workspace/cbb_audit_grok/games_espn.jsonl
# audited file sha256: fd9b1f40ecff5d0b8be53c84b6d5ad2ae115c6caa0211f24ba16d2488269da3a (14,072 completed games)
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python3 research/cbb_calibration_audit/run_grid.py games_espn.jsonl grid_fg.json fg      # dev-only grid
python3 research/cbb_calibration_audit/evaluate_v2.py games_espn.jsonl --out dev.json    # dev seasons
python3 research/cbb_calibration_audit/evaluate_v2.py games_espn.jsonl --final-holdout --out holdout.json  # ONCE
python3 -m pytest research/cbb_calibration_audit -q
```
Results committed: `result_v2_dev_2024_25_2025_26.json`, `result_v2_HOLDOUT_2026_27_nov10_dec01_EVALUATED_ONCE.json`, `grid_*_dev.json`.

## Protocol
* Dev: 2024-25 (predicted from 2024-12-15; no prior season in data) and 2025-26 (from 2025-11-17). All config choices made on dev only.
  2025-26 had already been looked at by the v1 audit (commit c1168e4) — it is NOT untouched.
* Final config frozen in `evaluate_v2.py` (commits 2cc68e9 / 4154144) before the holdout was run.
* Untouched holdout: 2026-27 games 2026-11-10 .. 2026-12-01, evaluated exactly once (2026-12-02 21:06 CST). Not to be tuned against.
* Point-in-time: weekly refit on games strictly before the refit day; sigma, total and slope recalibration use only prior-day out-of-sample residuals. Leakage tests perturb future scores and assert earlier predictions are unchanged.

## Defects (each has a regression test)
* D1 HCA inflated by early-season buy games + over-shrinkage; lambda grid clipped (test_score_walkforward_audit.py).
* D2 neutral-site totals over-predicted (+3.2 / +4.6 pts dev) (test_challenger_v2.py::D2D3::test_d2...).
* D3 over-dispersed predicted totals/margins: lowest-quintile totals −4.4..−8.6, highest +3.9..+8.2 (test_d3...).
* D4 same lambda used with and without previous-season prior (test_d4...).
