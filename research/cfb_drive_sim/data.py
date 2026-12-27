"""Local SportsDataverse files -> game and drive tables for the CFB drive simulator. PAPER / 0u.

Reads only files already on disk (never the network). Every column used is known after the game it
belongs to, so the walk-forward code must only pass games that finished before the target's week.
Sources (SportsDataverse GitHub releases, CC BY 4.0): espn_cfb_drives, cfb_schedules,
espn_cfb_linescores. See SOURCES.json for urls and hashes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# drive outcome classes used by the outcome model; EOH = the half ended with the ball
CATS = ("TD", "FG", "MFG", "PUNT", "TO", "DOWNS", "EOH", "DEFTD", "SAFETY")
RESULT = {"TD": "TD", "FG": "FG", "PUNT": "PUNT", "DOWNS": "DOWNS", "INT": "TO", "FUMBLE": "TO",
          "MISSED FG": "MFG", "END OF HALF": "EOH", "END OF GAME": "EOH", "END OF 4TH QUARTER": "EOH",
          "INT TD": "DEFTD", "FUMBLE RETURN TD": "DEFTD", "PUNT TD": "DEFTD", "PUNT RETURN TD": "DEFTD",
          "FUMBLE TD": "DEFTD", "DOWNS TD": "DEFTD", "MISSED FG TD": "DEFTD", "SF": "SAFETY",
          "END OF GAME TD": "TD", "END OF HALF TD": "TD", "BLOCKED PUNT": "PUNT", "BLOCKED FG": "MFG",
          "BLOCKED PUNT TD": "DEFTD", "BLOCKED FG TD": "DEFTD", "RUSHING TD": "TD", "PASSING TD": "TD"}
OFF_PTS = {"TD": 7, "FG": 3}
DEF_PTS = {"DEFTD": 7, "SAFETY": 2}
REF_SEASON = 2019
FCS = -1  # every non-FBS opponent is one pooled team


def _clock(s):
    p = s.fillna("0:00").str.split(":", expand=True)
    return pd.to_numeric(p[0], errors="coerce").fillna(0) * 60 + pd.to_numeric(p[1], errors="coerce").fillna(0)


def load_games(root, seasons):
    out = []
    for y in seasons:
        s = pd.read_parquet(f"{root}/sched_{y}.parquet")
        s = s[((s.home_division == "fbs") | (s.away_division == "fbs")) & s.home_points.notna() & s.away_points.notna()]
        ls = pd.read_parquet(f"{root}/ls_{y}.parquet")
        ls["value"] = pd.to_numeric(ls.value, errors="coerce").fillna(0)
        ls["period"] = ls.period.clip(upper=5)
        q = ls.pivot_table(index=["game_id", "team_id"], columns="period", values="value", aggfunc="sum").fillna(0)
        q = q.reindex(columns=[1, 2, 3, 4, 5]).fillna(0)
        g = s[["game_id", "season", "week", "season_type", "start_date", "neutral_site", "home_id", "away_id",
               "home_team", "away_team", "home_points", "away_points"]].copy()
        g["fbs"] = ((s.home_division == "fbs") & (s.away_division == "fbs")).values
        for side in ("home", "away"):
            v = q.reindex(pd.MultiIndex.from_arrays([g.game_id, g[side + "_id"]])).to_numpy()
            for i in range(5):
                g[f"{side}_q{i + 1}"] = v[:, i]
            bad = np.abs(np.nansum(v, axis=1) - g[side + "_points"].to_numpy()) > 0
            g.loc[bad, [f"{side}_q{i + 1}" for i in range(5)]] = np.nan
        ot = ls[ls.period == 5].game_id.unique()
        g["ot"] = g.game_id.isin(ot)
        out.append(g)
    g = pd.concat(out, ignore_index=True)
    for side in ("home", "away"):
        fbs_ids = set(_fbs_ids(root, seasons))
        g[side[0] + "k"] = [t if (t, y) in fbs_ids else FCS for t, y in zip(g[side + "_id"], g.season)]
    g["t"] = pd.to_datetime(g.start_date, utc=True, format="ISO8601")
    g["day"] = (g.t - pd.Timestamp("2016-01-01", tz="UTC")).dt.total_seconds() / 86400
    return g.sort_values(["t", "game_id"]).reset_index(drop=True)


def _fbs_ids(root, seasons):
    for y in seasons:
        s = pd.read_parquet(f"{root}/sched_{y}.parquet", columns=["home_id", "away_id", "home_division", "away_division"])
        yield from ((t, y) for t in s.home_id[s.home_division == "fbs"].unique())
        yield from ((t, y) for t in s.away_id[s.away_division == "fbs"].unique())


def load_drives(root, seasons, games):
    gi = games.set_index("game_id")
    out = []
    for y in seasons:
        d = pd.read_parquet(f"{root}/drives_{y}.parquet")
        d = d[d.game_id.isin(gi.index) & d.team_id.notna()].drop_duplicates("drive_id").reset_index(drop=True)
        d["team_id"] = d.team_id.astype(int)
        d["home"] = d.team_id.to_numpy() == gi.home_id.reindex(d.game_id).to_numpy()
        res = d.result.fillna("").str.upper()
        d["cat"] = res.map(RESULT)
        clk = _clock(d.start_clock)
        p = d.start_period.clip(1, 9)
        d["ot"] = p > 4
        d["half"] = np.where(p <= 2, 0, np.where(p <= 4, 1, 2))
        d["left"] = np.where(p > 4, 0, clk + np.where(p % 2 == 1, 900, 0))
        # the ESPN yard line is measured from the home goal line
        yl = d.start_yard_line.astype(float).to_numpy()
        d["ytg"] = np.clip(np.where(d.home, 100 - yl, yl), 1, 99)
        # some games carry the line from the other goal: touchdown drives show which way round it is
        td = (d.cat == "TD").to_numpy()
        yds = d.yards.to_numpy()
        fit = pd.DataFrame({"g": d.game_id, "a": td & (d.ytg.to_numpy() == yds), "b": td & (100 - d.ytg.to_numpy() == yds)})
        fit = fit.groupby("g").sum().reindex(d.game_id)
        flip = (fit.b > fit.a).to_numpy()
        d["ytg"] = np.where(flip, 100 - d.ytg, d.ytg)
        ends = _clock(d.time_elapsed)
        d["order"] = np.arange(len(d))
        d = d.sort_values(["game_id", "order"], kind="stable")
        same = (d.game_id == d.game_id.shift(-1)) & (d.half == d.half.shift(-1))
        gap = d.left - d.left.shift(-1)
        d["el"] = np.where(same & gap.between(0, 1200), gap, np.where(same, ends.reindex(d.index), d.left))
        d["lastinhalf"] = ~same
        # a drive that ends the half without a scoring or change-of-ball result is EOH
        d.loc[d.cat.isna() & d.lastinhalf, "cat"] = "EOH"
        d.loc[(res.reindex(d.index).isin(["END OF QUARTER", "KICKOFF", "UNKNOWN", "2PT"])) & ~d.lastinhalf, "cat"] = None
        op = d.cat.map(OFF_PTS).fillna(0).to_numpy()
        dp = d.cat.map(DEF_PTS).fillna(0).to_numpy()
        hp = np.where(d.home, op, dp)
        ap = np.where(d.home, dp, op)
        gid = d.game_id.to_numpy()
        ch = pd.Series(hp).groupby(gid).cumsum().to_numpy() - hp
        ca = pd.Series(ap).groupby(gid).cumsum().to_numpy() - ap
        d["diff"] = np.where(d.home, ch - ca, ca - ch)
        d["op"], d["dp"] = op, dp
        d["plays"], d["yds"] = d.offensive_plays, d.yards
        out.append(d[["game_id", "season", "drive_id", "home", "cat", "ot", "half", "left", "ytg", "el", "lastinhalf",
                      "diff", "op", "dp", "plays", "yds"]])
    return pd.concat(out, ignore_index=True)


PBP_COLS = ["game_id", "pos_team", "home", "EPA", "success", "yards_gained", "rush", "pass", "period", "sack",
            "pos_score_diff_start", "play_type"]


def start_worth(c, games):
    ref = c[c.game_id.isin(games.game_id[games.season <= REF_SEASON])].groupby("ytg_b")[["k", "op"]].sum()
    return (ref.op / ref.k).reindex(range(10)).ffill().bfill()


def load_team_games(root, seasons, games, drives, worth=None):
    """One row per offence per game: the walk-forward rating targets.
    worth: saved start-spot table (adapter.py), for when the 2016-2019 drives it comes from are not loaded."""
    d = drives[~drives.ot & drives.cat.notna()].copy()
    d["ytg_b"] = (d.ytg // 10).clip(0, 9)
    d = d[d.cat != "EOH"]
    # garbage time: second half with a 25+ point gap (28+ in the third quarter)
    gap, late = d["diff"].abs(), (d.half == 1) & (d.left <= 900)
    d["garb"] = ((d.half == 1) & (gap >= 28)) | (late & (gap >= 22))
    a = d.groupby(["game_id", "home"]).agg(n=("op", "size"), el=("el", "sum"), plays=("plays", "sum"),
                                           give=("dp", "sum")).reset_index()
    c = d[~d.garb].groupby(["game_id", "home", "ytg_b"]).agg(k=("op", "size"), op=("op", "sum")).reset_index()
    out = []
    for y in seasons:
        p = pd.read_parquet(f"{root}/pbp_{y}.parquet", columns=PBP_COLS)
        p = p[p.game_id.isin(games.game_id) & ((p["rush"] == 1) | (p["pass"] == 1)) & p.EPA.notna() & (p.period <= 4)]
        gap, per = p.pos_score_diff_start.abs(), p.period
        p = p[~(((per == 3) & (gap >= 28)) | ((per == 4) & (gap >= 22)))]
        p["home"] = p.pos_team == p.home
        p["EPA"] = p.EPA.clip(-6, 6)
        r = p.groupby(["game_id", "home"]).agg(epa=("EPA", "mean"), succ=("success", "mean"), np_=("EPA", "size"),
                                               ypp=("yards_gained", "mean"), pr=("pass", "mean")).reset_index()
        for k in ("rush", "pass"):
            q = p[p[k] == 1].groupby(["game_id", "home"]).EPA.mean().rename("epa_" + k).reset_index()
            r = r.merge(q, on=["game_id", "home"], how="left")
        s = p[(p["pass"] == 1)].groupby(["game_id", "home"]).sack.mean().rename("sackr").reset_index()
        out.append(r.merge(s, on=["game_id", "home"], how="left"))
    e = pd.concat(out, ignore_index=True)
    e = e[e.np_ >= 25]
    base = games[["game_id", "season", "day", "neutral_site", "fbs", "hk", "ak", "home_points", "away_points"]]
    h = base.assign(home=True, o=base.hk, d=base.ak, pts=base.home_points)
    w = base.assign(home=False, o=base.ak, d=base.hk, pts=base.away_points)
    tg = pd.concat([h, w])[["game_id", "season", "day", "neutral_site", "fbs", "home", "o", "d", "pts"]]
    tg = tg.merge(a, on=["game_id", "home"], how="left").merge(e, on=["game_id", "home"], how="left")
    # points per drive above what the start spots were worth (fixed table from 2016-2019 drives)
    if worth is None:
        worth = start_worth(c, games)
    c = c.assign(exp=c.k * c.ytg_b.map(worth))
    m = c.groupby(["game_id", "home"])[["k", "op", "exp"]].sum()
    m = ((m.op - m.exp) / m.k).where(m.k >= 4).rename("ppd").reset_index()
    tg = tg.merge(m, on=["game_id", "home"], how="left")
    tg["spp"] = (tg.el / tg.plays).where(tg.plays >= 30).clip(12, 45)
    return tg.sort_values(["day", "game_id", "home"]).reset_index(drop=True)
