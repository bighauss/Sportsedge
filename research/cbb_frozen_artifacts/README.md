# Frozen CBB challenger artifacts (research only — PAPER / 0u / NON_COUNTED)

## v2.1 — tag `cbb-challenger-v2.1-frozen-20261202` (commit 9048847)
Commits on main cffba84: c1168e4, 2cc68e9, 4154144, 9048847 (also as `v2.1/*.patch`, `git am`-able).
* Config: `research/cbb_calibration_audit/evaluate_v2.py` (FG/H1 Cfg, TOT_W, SIG_W) at the tag.
* Evaluation: `research/cbb_calibration_audit/result_v2_dev_2024_25_2025_26.json`, `result_v2_HOLDOUT_2026_27_nov10_dec01_EVALUATED_ONCE.json`, `grid_*_dev.json`.
* Per-game predictions: `v2.1/predictions_dev.csv` (9,443), `v2.1/predictions_spent_holdout_2026_27.csv` (1,187; reproduces recorded holdout margin MAE 11.9447 / Brier 0.1564 exactly).
* Holdout 2026-11-10..2026-12-01 is SPENT. It must not be used for tuning.

## v2.2 — tag `cbb-challenger-v2.2-frozen-20261202` (commit 022c746)
* Config sha256 `2470fd1462a07c3eecef0084e0f71eb9b78d270d10da09cecca96911a9216ac6` (`evaluate_v22.config_hash()`; asserted by prospective.py).
* Dev results: `research/cbb_challenger_v22/results/`. Per-game dev predictions: `v2.2/predictions_dev.csv`.
* Prospective captures (forward-only, capture timestamp < tip): `research/cbb_challenger_v22/prospective_captures/`.

## Data
`games_espn.jsonl` sha256 fd9b1f40ecff5d0b8be53c84b6d5ad2ae115c6caa0211f24ba16d2488269da3a (14,072 games);
`games_v22.jsonl` = augment.py output (adds venue/rest/travel proxy/possessions/games-played). Rebuild with
`fetch_espn.py` -> `build_dataset.py` -> `augment.py` (see cbb_calibration_audit/README.md). Raw data not committed.

Regenerate predictions: `python3 research/cbb_frozen_artifacts/dump_predictions.py games_espn.jsonl games_v22.jsonl`
