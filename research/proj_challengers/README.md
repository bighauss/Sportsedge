# proj_challengers — separate challenger projections (PAPER / 0u / NON_COUNTED)

Never edits frozen models. Each challenger: PREREGISTRATION.md committed and pushed before results, pure functions with
unit tests (`tests/`), a local runner reading uncommitted data, aggregate RESULTS.md + JSON.
Shared helpers in `common/evalkit.py` (spent-holdout guard, strict American odds, no-vig, push grading,
Brier/log loss/calibration, day-block bootstrap).

| ID | Sport / market | Verdict |
|---|---|---|
| XB1 | CBB FG/1H spread + total: cross-book consensus vs DK | REJECT (null) — `cbb_xbook/RESULTS.md` |
| K1 | MLB starter strikeouts projection | PASS vs naive baselines; NO market test possible yet — `mlb_pitcher_k/RESULTS.md` |

Run tests: `python -m pytest -q research/proj_challengers/tests`
