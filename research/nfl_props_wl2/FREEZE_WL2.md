# WL2 freeze record (PAPER / 0u)

This commit is the **freeze commit** named in `PREREG_WL2.md` (plan commit `6e6ca9a7`, 2026-12-26 00:50:14 UTC; the plan's "~00:55" header was approximate). It does not change the test definition.

## Frozen model
| File | sha256 |
|---|---|
| `params.json` | `d0b08843a57530b12d04acaab125d52677f3d38c13d0bb5bc909e9d7585bba91` |
| `model.py` | `74cd8a85169f6c8bfce7ca5978cf575658ed75736d061624e919766f6f82ba5b` |
| `evaluate.py` | see this commit's tree (the scorer is frozen together with the model) |

`params.json` reproduces byte-for-byte from `python -m research.nfl_props_wl2.fit <dir>` on these nflverse assets (downloaded 2026-12-26 00:49 UTC, User-Agent `sportsedge-research`):
- `stats_player_week_2023.csv` `fb8918df…`, `_2024.csv` `c5157f04…`, `_2025.csv` `a188e8e9…`, `games.csv` `9e62b37c…`.
- No DraftKings or other price data was read by the fit.

## Forward inputs (clarifies PREREG "Model inputs"; fixed before any forward file is opened)
- **Player history:** nflverse `stats_player_week_2026.csv` snapshot taken before the game's kickoff; weeks strictly before the target week. Tonight's snapshot: `179fb332…` (00:29 UTC).
- **Starter QB:** `--starters` JSON {team: GSIS id} recorded before kickoff from a point-in-time source; if absent, the `*_qb_id` of the pinned pregame nflverse `games.csv` snapshot.
- **Outs:** `--outs` JSON {team: [GSIS ids]} from a point-in-time inactive list recorded before kickoff (not news notes). If none exists for a game, outs are empty (`outs-none`); the count of games scored each way is reported.
- **Eligibility:** game kickoff after this commit's time; capture time known and before kickoff; one capture per (game, player, market), the last pregame one.
- The WL2 author has not opened `nfl1225/props_priced_LOCAL.json` or `nfl1225/dk_raw_LOCAL.json` at this commit.
