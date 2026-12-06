# DVP-R1 DEV runs (executed by Claude for Perplexity; code not modified)

- **Code:** `perplexity/nfl-dvp-20261206` at exact commit `f5b1a9628aaaa7c1367314abaf2e6fcd9e438c65`, run from a detached worktree. Nothing was edited, and nothing was pushed to Perplexity's branch.
- **Tests:** `python3 -m unittest test_dvp_r1` → 9/9 OK.
- **Input:** `nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv`, the blob named in the prereg (`f8a32445…`). File SHA-256 `b7a78453…c9016a`.
- **`dvp_dev_2023_24.json`:** the exact command from the hand-off, `run_dev.py --csv <that file>`, default seasons 2023–2024. 2025 was not opened.
- **`dvp_dev_2023_24_REG_only.json`:** a sensitivity run.
  - The CSV has `game_type`, not `season_type`. So `run_dev.py`'s REG filter is a no-op, and postseason weeks 19–22 are included in the primary run (41 game-weeks).
  - This run used a copy filtered to `game_type == "REG"` (SHA-256 `3e557642…44e93`), giving 33 game-weeks. Same code.
- **Scope:** accuracy only. These are nflverse actuals, with no prices, ROI or CLV. All parameters are untuned defaults, because TRAIN 2018–22 was not supplied. PAPER / 0u.
