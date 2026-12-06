"""W2: weather multipliers for player-prop means (successor layer; frozen N2/L1 models are NOT modified).

Expected value e = player's mean over his previous up to 8 regular-season games (any season), needing >= 3,
excluding the game itself (point in time). Positions: QB for passing stats; RB/WR/TE for receiving; RB/QB for rushing.
Weather features as W1 (indoor = 0; outdoor missing temp/wind -> excluded and counted).
Fit on TRAIN 2018-22: (y - e) = e*(a0 + bw*wind_x + bc*cold_x + bp*precip), OLS (no constant beyond e*a0).
Multiplier m = 1 + bw*wind_x + bc*cold_x + bp*precip (a0 is the generic regression-to-mean term and is reported,
not used as weather). DEV 2023-25: RMSE of e*(1+a0) vs e*(1+a0)*m on outdoor bad-weather games and on all games.
Historical weather = kickoff observations (leakage upper bound). PAPER / 0u.
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from w1_totals import feats, wx_hist

FAM = {"passing_yards": ("QB",), "completions": ("QB",), "attempts": ("QB",), "passing_tds": ("QB",),
       "receiving_yards": ("WR", "TE", "RB"), "receptions": ("WR", "TE", "RB"), "rushing_yards": ("RB", "QB")}
LAG, MIN_G = 8, 3


def load(stats_paths, games_path, pbp_paths):
    s = pd.concat([pd.read_csv(p, low_memory=False) for p in stats_paths], ignore_index=True)
    s = s[s.season_type == "REG"].copy()
    g = pd.read_csv(games_path); g = g[g.game_type == "REG"]
    wt = wx_hist(pbp_paths)
    rows = []
    for r in g.itertuples():
        wx = feats(r.roof, r.temp, r.wind, wt.get(r.game_id, ""))
        for t in (r.home_team, r.away_team):
            rows.append(dict(season=r.season, week=r.week, team=t, game_id=r.game_id, wind_x=wx[0], cold_x=wx[1],
                             precip=wx[2], wx_status=wx[3]))
    G = pd.DataFrame(rows)
    s = s.merge(G, on=["season", "week", "team"], how="inner")
    return s.sort_values(["player_id", "season", "week"])


def expected(s, col):
    s = s.copy()
    grp = s.groupby("player_id")[col]
    s["e"] = grp.transform(lambda x: x.shift(1).rolling(LAG, min_periods=MIN_G).mean())
    return s[s.e.notna() & (s.e > 0)]


def main(stats, games, pbp, out):
    s = load(stats, games, pbp)
    res = {}
    for col, pos in FAM.items():
        d = expected(s[s.position.isin(pos)], col)
        d = d[d.wx_status != "WEATHER_MISSING"]
        tr, dv = d[d.season.between(2018, 2022)], d[d.season.between(2023, 2025)]
        A = lambda x: np.c_[x.e, x.e * x.wind_x, x.e * x.cold_x, x.e * x.precip]
        b, *_ = np.linalg.lstsq(A(tr), tr[col] - tr.e, rcond=None)
        base = dv.e * (1 + b[0])
        full = dv.e * (1 + b[0]) * (1 + b[1] * dv.wind_x + b[2] * dv.cold_x + b[3] * dv.precip)
        bad = (dv.wind_x > 0) | (dv.cold_x > 0) | (dv.precip > 0)
        rm = lambda y, p: round(float(np.sqrt(np.mean((y - p) ** 2))), 3)
        res[col] = dict(n_train=len(tr), n_dev=len(dv), n_dev_bad_weather=int(bad.sum()),
                        a0=round(float(b[0]), 4), b_wind=round(float(b[1]), 4), b_cold=round(float(b[2]), 4),
                        b_precip=round(float(b[3]), 4),
                        dev_rmse_all=[rm(dv[col], base), rm(dv[col], full)],
                        dev_rmse_bad_weather=[rm(dv[col][bad], base[bad]), rm(dv[col][bad], full[bad])])
        print(col, res[col], file=sys.stderr)
    doc = dict(status="W2_DEV_DESCRIPTIVE_NO_PRICES", rmse_pairs="[no weather, with weather]", families=res,
               leakage_note="historical weather = kickoff observations; forward = pre-kickoff NWS forecasts")
    json.dump(doc, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1].split(","), sys.argv[2], sys.argv[3].split(","), sys.argv[4])
