"""Actual results per game and player, for scoring only (never a model input). PAPER / 0u.

Player totals come from nflverse weekly player stats; half splits, longest plays and touchdown order come
from the same season's play-by-play. A player with no snap of any kind is absent (DraftKings voids him).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import defense as DF

SPW = {"attempts": "PASS_ATT", "completions": "COMPLETIONS", "passing_yards": "PASS_YDS", "passing_tds": "PASS_TDS",
       "passing_interceptions": "INTERCEPTIONS", "carries": "RUSH_ATT", "rushing_yards": "RUSH_YDS",
       "rushing_tds": "RUSH_TDS", "targets": "TARGETS", "receptions": "RECEPTIONS", "receiving_yards": "REC_YDS",
       "receiving_tds": "REC_TDS", "fg_made": "FG_MADE", "pat_made": "XP_MADE", "fg_long": "LONGEST_FG",
       "def_sacks": "SACKS", "def_interceptions": "DEF_INTERCEPTIONS"}
PBP = ["game_id", "play_id", "season_type", "home_team", "away_team", "qtr", "total_home_score", "total_away_score",
       "touchdown", "td_team", "td_player_id", "passer_player_id", "receiver_player_id", "rusher_player_id",
       "passing_yards", "receiving_yards", "rushing_yards", "two_point_attempt"]


def quarter_points(p):
    """game_id -> home/away points in Q1-Q4 and overtime, from the running score."""
    t = p.groupby(["game_id", "qtr"])[["total_home_score", "total_away_score"]].max().unstack("qtr")
    out = {}
    for side, c in (("HOME", "total_home_score"), ("AWAY", "total_away_score")):
        v = t[c].reindex(columns=[1, 2, 3, 4, 5]).ffill(axis=1).fillna(0.0)
        out[side] = v.diff(axis=1).fillna(v[[1]]).astype(int)
    return out


def season_truth(pbp, stats, snaps, pfr):
    """-> (games DataFrame, players DataFrame keyed game_id + player_id)."""
    p = pbp[pbp.season_type == "REG"].sort_values(["game_id", "play_id"], kind="stable")
    q = quarter_points(p)
    g = pd.DataFrame(index=q["HOME"].index)
    for s in ("HOME", "AWAY"):
        for i in range(1, 6):
            g[f"{s}_{i}Q" if i < 5 else f"{s}_OT"] = q[s][i]
    g["ot"] = p.groupby("game_id").qtr.max() > 4
    st = stats[stats.season_type == "REG"].set_index(["game_id", "player_id"])
    pl = st[list(SPW)].rename(columns=SPW).fillna(0.0)
    pl["team"] = st.team
    pl["TACKLES_ASSISTS"] = (st.def_tackles_solo + st.def_tackles_with_assist + st.def_tackle_assists).fillna(0.0)
    pl["KICKING_POINTS"] = 3 * pl.FG_MADE + pl.XP_MADE
    pl = pl[~pl.index.duplicated()]
    s = snaps[(snaps.offense_snaps + snaps.defense_snaps + snaps.st_snaps) > 0].copy()
    s["player_id"] = s.pfr_player_id.map(pfr)
    s = s.dropna(subset=["player_id"]).drop_duplicates(["game_id", "player_id"]).set_index(["game_id", "player_id"])
    pl = pl.reindex(pl.index.union(s.index))
    pl["team"] = pl.team.fillna(s.team)
    for c in ("offense_pct", "defense_pct"):
        pl[c] = s[c]
    x = p[p.two_point_attempt != 1]
    long = {"LONGEST_COMPLETION": ("passer_player_id", "passing_yards"), "LONGEST_RECEPTION": ("receiver_player_id", "receiving_yards"),
            "LONGEST_RUSH": ("rusher_player_id", "rushing_yards")}
    for k, (who, y) in long.items():
        pl[k] = x[x[y].notna()].groupby(["game_id", who])[y].max().clip(lower=0)
    for k, (who, y) in {"PASS_YDS_1H": long["LONGEST_COMPLETION"], "REC_YDS_1H": long["LONGEST_RECEPTION"],
                        "RUSH_YDS_1H": long["LONGEST_RUSH"]}.items():
        pl[k] = x[(x.qtr <= 2) & x[y].notna()].groupby(["game_id", who])[y].sum()
    td = x[(x.touchdown == 1) & x.td_player_id.notna()]
    key = ["game_id", "td_player_id"]
    pl["TDS"] = td.groupby(key).size()
    pl["TDS_1H"] = td[td.qtr <= 2].groupby(key).size()
    pl["TDS_2H"] = td[td.qtr > 2].groupby(key).size()
    pl["FIRST_TD"] = td.drop_duplicates("game_id").groupby(key).size()
    pl["LAST_TD"] = td.drop_duplicates("game_id", keep="last").groupby(key).size()
    pl["TEAM_FIRST_TD"] = td.drop_duplicates(["game_id", "td_team"]).groupby(key).size()
    num = [c for c in pl.columns if c not in ("team", "offense_pct", "defense_pct")]
    pl[num] = pl[num].fillna(0.0)
    return g.reset_index(), pl.reset_index(names=["game_id", "player_id"])


def build(data, first, last):
    data, gs, ps = Path(data), [], []
    m = pd.read_parquet(data / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna().drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    for y in range(first, last + 1):
        g, p = season_truth(pd.read_parquet(data / f"pbp_{y}.parquet", columns=PBP), pd.read_parquet(data / f"spw_{y}.parquet"),
                            pd.read_parquet(data / f"snaps_{y}.parquet"), m)
        g["season"], p["season"] = y, y
        gs.append(g)
        ps.append(p)
    return pd.concat(gs, ignore_index=True), pd.concat(ps, ignore_index=True)
