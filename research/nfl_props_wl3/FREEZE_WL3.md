# WL3 freeze record (PAPER / 0u)

This commit is the **freeze commit** named in `PREREG_WL3.md` (plan commit `8b07dc59`, 2026-12-26 01:17:39 UTC). It does not change the test definition. Forward-eligible games kick off after this commit's time; the first is CIN@IND, 2026-12-26 21:30 UTC.

## Frozen model
| File | sha256 |
|---|---|
| `params.json` | `bda427233978eddc574b4d2328f2b61797700132b226653288a959ea65bf1630` |
| `model.py` | `8edc2f5597d2279fd88d1c24769375d7ace854ae446cc9fddedd8af8481b1874` |
| `fit.py` | `a6fe9228b09ddbd4e08dec48a1606a480bcebc42de3e0e82f7ece67e251cd34a` |
| `evaluate.py` | `2ac9cff38010989385fd7c3d503d1b2d58c019b6f2b113ace245b5cbd2e14e5b` |
| `holdout.py` | `0a640a83c152ecd1c55328d39bf70ac264bf827a9329cbe5b91949fc7abf061d` |

Read-only imports, frozen with this tree: `research/nfl_props_wl2/model.py` (`81435105…`, loader and NB/ratio CDFs), `research/nfl_props_wl2/evaluate.py` (`19466fcf…`, capture parsing, eligibility, no-vig, report), `research/nfl_props_wl1/score.py` (`eaab3806…`, name match, summary), `research/nfl_usage_props/opportunity_pool.py` (`30a55330…`, GSIS id check).

`params.json` reproduces byte-for-byte from `python -m research.nfl_props_wl3.fit <dir>` (checked twice) on the same nflverse assets as WL2 (downloaded 2026-12-26 00:49 UTC, User-Agent `sportsedge-research`):
- `stats_player_week_2023.csv` `fb8918df…`, `_2024.csv` `c5157f04…`, `_2025.csv` `a188e8e9…`, `games.csv` `9e62b37c…`. No price data was read by the fit.

## Fitted values (from `params.json`)
- Team volume: attempts decay 0.85, shrink m 4 games, opponent beta 0.6, winsor [19, 50]; non-QB carries decay 0.8, m 6, beta 1.1, winsor [11, 37]. Fit MSE vs WL2's 8-game mean: attempts 53.5 vs 58.6, carries 41.4 vs 47.2 on the 2023–2024 development fit (2023–2025 values in `params.json` meta).
- Shares: targets decay 0.8, m 0.5, gamma 0.5, C 0.95; non-QB carries decay 0.6, m 0.25, gamma 0.75, C 1.0.
- Rate shrinkage K: catch 80, ypt 160, ypc 160, comp 640, ypa 320, TD rate 640 (WL2: 20 for all).
- QB rushing per start: decay 1.0, m 2 starts toward the league starter mean.
- Calibration slopes: Receptions 0.99, Rec Yds 1.05, Rush Yds 1.01, Rush + Rec 1.02, QB rushing 1.01; Pass Attempts 3.5 + 0.85·raw.

## Forward inputs
As `FREEZE_WL2.md` "Forward inputs": nflverse `stats_player_week_2026.csv` snapshot taken before kickoff (weeks before the target); starters from `--starters` or the pinned pregame `games.csv`; outs only from a pregame inactive list (`--outs`), else none; opponent from `games.csv`. The WL3 author has not opened any Week 16+ DraftKings capture at this commit.
