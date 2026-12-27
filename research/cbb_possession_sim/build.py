"""Downloaded season files -> games, possessions, and point-in-time pregame rates. PAPER / 0u, research only.

python build.py --data DIR      (DIR holds the SportsDataverse season parquets named in SOURCES.md)

Ratings for a game use games on earlier dates only. RIDGE was chosen on seasons 2023-2025.
"""
from __future__ import annotations

import argparse
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

import extract as X
import matchup as MU
import players as P
import ratings as R
import sim as S

SEASONS = range(2022, 2028)
INF = float("inf")
RIDGE = {"ppp": (500, 500, 1., INF), "pace": (5, 5, .8, 60), "tov": (800, 400, .8, 60),
         "rim_share": (300, 300, .8, 60), "three_share": (200, 400, .8, 60), "ft_pct": (200, INF, .6, 60),
         "oreb": (200, 600, .8, 120), "dfoul": (1000, 500, .8, 120), "rim_pct": (300, 300, 1., 120),
         "three_pct": (750, 1000, .8, 60), "mid_pct": (500, 500, .8, 120)}


def pregame(design, start=None, finals=None):
    """Point-in-time prediction of every rate, one row per game x offense, in design order.

    A row without possessions (a game not played yet) carries no weight. start: {rate: state} from the
    season before. finals: a dict that receives {rate: {season: state after its last row}}."""
    r = design.copy()
    r["pace"], r["one"] = r.groupby("game_id").poss.transform("mean"), r.poss.notna().astype(float)
    out = r[["game_id", "season", "date", "is_home"]].copy()
    for k, c in RIDGE.items():
        if k == "pace":
            ridge = R.Ridge(*c, lam_level=20, lam_edge=1e9)
        else:
            ridge = R.Ridge(*c, lam_edge=20000. if k == "ppp" else 2000.)
        out[k], last = R.walk(r, k, "one" if k == "pace" else k + "_d", ridge, start=(start or {}).get(k))
        if finals is not None:
            finals[k] = last
    return out


def main(data):
    G, Q = [], []
    for y in SEASONS:
        pbp = pd.read_parquet(os.path.join(data, f"play_by_play_{y}.parquet"), columns=X.COLUMNS)
        path = os.path.join(data, f"poss_{y}.parquet")
        poss = pd.read_parquet(path) if os.path.exists(path) else X.possessions(pbp)
        if not os.path.exists(path):
            poss.to_parquet(path)
        g = R.games_table(pd.read_parquet(os.path.join(data, f"mbb_schedule_{y}.parquet")), poss, X.half_scores(pbp))
        G.append(g)
        Q.append(R.rate_rows(poss[poss.game_id.isin(g.game_id)]))
    games = pd.concat(G, ignore_index=True)
    design = R.design(games, pd.concat(Q, ignore_index=True))
    pre = pregame(design)
    ids = pre.game_id.to_numpy()
    if not ((ids[::2] == ids[1::2]).all() and pre.is_home.to_numpy()[1::2].all()):
        raise ValueError("ROWS_NOT_PAIRED")
    games = games.set_index("game_id").loc[ids[::2]].reset_index()
    games["poss"] = design.groupby("game_id").poss.mean().reindex(games.game_id).to_numpy()
    seen = pd.concat([games[["season", "date", "game_id", s]].rename(columns={s: "t"}).assign(s=s) for s in ("home", "away")])
    seen = seen.sort_values(["date", "game_id"])
    seen["k"] = seen.groupby(["season", "t"]).cumcount()
    for s in ("home", "away"):
        games["gp_" + s] = seen[seen.s == s].set_index("game_id").k.reindex(games.game_id).to_numpy()
    games.to_parquet(os.path.join(data, "g_aligned.parquet"))
    design.to_parquet(os.path.join(data, "design.parquet"))
    np.savez(os.path.join(data, "rates_pre.npz"), **MU.pregame_rates({k: pre[k] for k in RIDGE}, games))
    box = pd.concat([P.box_rows(pd.read_parquet(os.path.join(data, f"player_box_{y}.parquet")), games[games.season == y])
                     for y in SEASONS], ignore_index=True)
    box = box.sort_values(["date", "game_id", "team_id", "athlete_id"], kind="stable").reset_index(drop=True)
    box.to_parquet(os.path.join(data, "pbox.parquet"))
    print(json.dumps({"games": games.groupby("season").size().to_dict()}))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--data", required=True)
    main(a.parse_args().data)
