"""Inputs never tested before in this repo: CPOE, pressure on both lines, fourth-down and tempo tendencies.
PAPER / 0u. One row per offensive team-game, used only by games played later (see `Context`).

- cpoe: completion percentage over expected of the primary passer (nflverse column), summed with its attempts.
- pressure: Pro-Football-Reference pressures faced by the offense per dropback (hurries, hits and sacks).
- fourth: fourth-down go decisions above the league rate for the same distance and field zone, win probability 10-90%.
- tempo: seconds per snap above the league in neutral score states of quarters 1-3; no-huddle rate.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .volume import decayed_sums

COLS = ["game_id", "play_id", "season", "season_type", "week", "game_date", "posteam", "defteam", "qtr", "down", "ydstogo", "yardline_100", "wp",
        "play_type", "cpoe", "passer_player_id", "qb_dropback", "game_seconds_remaining", "score_differential", "no_huddle", "fixed_drive"]
PAIRS = {"cpoe": ("cpoe_sum", "cpoe_n"), "pressure": ("press", "db"), "fourth": ("go_oe", "go_n"), "tempo": ("sec_oe", "sec_n"),
         "nohuddle": ("nh", "nh_n")}


def table(data, first, last):
    out, data = [], Path(data)
    for y in range(first, last + 1):
        p = pd.read_parquet(data / f"pbp_{y}.parquet", columns=COLS)
        p = p[(p.season_type == "REG") & p.posteam.notna() & (p.posteam != "")].sort_values(["game_id", "play_id"], kind="stable")
        k = ["game_id", "posteam"]
        o = p.groupby(k).agg(season=("season", "first"), week=("week", "first"), date=("game_date", "first"), dfn=("defteam", "first"),
                             db=("qb_dropback", "sum"), cpoe_sum=("cpoe", "sum"), cpoe_n=("cpoe", "count"))
        f = p[(p.down == 4) & p.wp.between(.1, .9) & p.play_type.isin(["pass", "run", "punt", "field_goal"])].copy()
        f["go"] = f.play_type.isin(["pass", "run"]).astype(float)
        f["cell"] = np.digitize(f.ydstogo, [2, 4, 7]) * 10 + np.digitize(f.yardline_100, [5, 35, 50, 65])
        f["season_"] = y
        o = o.join(f.groupby(k).agg(go_n=("go", "size")))
        s = p[(p.qtr <= 3) & (p.score_differential.abs() <= 8) & p.play_type.isin(["pass", "run"])].copy()
        g = s.groupby(["game_id", "fixed_drive"]).game_seconds_remaining
        s["sec"] = s.game_seconds_remaining - g.shift(-1)
        s = s[s.sec.between(1, 60)]
        o = o.join(s.groupby(k).agg(sec=("sec", "sum"), sec_n=("sec", "size"), nh=("no_huddle", "sum"), nh_n=("no_huddle", "size")))
        pr = pd.read_parquet(data / f"pfrpass_{y}.parquet")
        o = o.join(pr[pr.game_type == "REG"].groupby(["game_id", "team"]).times_pressured.sum().rename_axis(k).rename("press"))
        o["_f"] = [None] * len(o)
        cells = f.groupby([*k, "cell"]).agg(go=("go", "sum"), n=("go", "size")).reset_index()
        o = o.reset_index()
        o["y"] = y
        out.append((o.drop(columns="_f"), cells.assign(season=y)))
    t, c = pd.concat([a for a, _ in out], ignore_index=True), pd.concat([b for _, b in out], ignore_index=True)
    # expected go rate from the previous season's cells (the first season uses its own)
    parts = []
    for y in range(first, last + 1):
        ref = c[c.season == max(y - 1, first)].groupby("cell")[["go", "n"]].sum()
        x = c[c.season == y].copy()
        x["exp"] = x.cell.map(ref.go / ref.n).fillna(ref.go.sum() / ref.n.sum()) * x.n
        parts.append(x.groupby(["game_id", "posteam"]).agg(go=("go", "sum"), exp=("exp", "sum")).reset_index())
    t = t.merge(pd.concat(parts), on=["game_id", "posteam"], how="left").fillna({"go": 0, "exp": 0, "go_n": 0, "press": 0, "sec": 0, "sec_n": 0, "nh": 0, "nh_n": 0})
    t["go_oe"] = t.go - t.exp
    mean = t.groupby("season")[["sec", "sec_n"]].sum()
    prev = (mean.sec / mean.sec_n).shift(1).bfill()
    t["sec_oe"] = t.sec - t.sec_n * t.season.map(prev)
    return t.drop(columns=["y", "go", "exp", "sec"]).sort_values(["date", "game_id", "posteam"], ignore_index=True)


class Context:
    """Decayed, shrunk rates from team-games strictly before `date`, as differences from the league's."""

    def __init__(self, t, qb_of, date, season, hl=16.0, gap=8.0):
        g = t[(t.date < date) & (t.season >= season - 3)]
        qb = qb_of.reindex(pd.MultiIndex.from_frame(g[["game_id", "posteam"]])).to_numpy()
        self.r = {}
        for name, (a, n) in PAIRS.items():
            v = np.array(g[[a, n]], float)
            lg = v[:, 0].sum() / max(v[:, 1].sum(), 1.0)
            v[:, 0] -= lg * v[:, 1]
            keys = {"off": g.posteam.to_numpy(), "def": g.dfn.to_numpy(), "qb": qb}
            for side, k in keys.items():
                ok = pd.notna(k)
                self.r[name, side] = decayed_sums(k[ok], g.season.to_numpy()[ok], v[ok], season, hl, gap)

    def get(self, name, side, key, shrink):
        a = self.r[name, side].get(key)
        return 0.0 if a is None else a[0] / (a[1] + shrink)
