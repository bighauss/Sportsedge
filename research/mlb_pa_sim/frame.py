"""Join the ETL rows into one integer-coded frame for the rate engine. PAPER / 0u, research only."""
from __future__ import annotations

import os
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .etl import NO_PA
from .rates import role_of

TWO_WAY = {660271}       # bats and pitches: never treated as a pitcher batting


class Coder:
    """Raw id -> row number in the rate arrays. Row 0 is an id never seen: it stays at the league average."""

    def __init__(self, vals):
        self.vals = np.unique(np.r_[0, np.asarray(vals, np.int64)])

    def of(self, x):
        x = np.asarray(x, np.int64)
        i = np.minimum(np.searchsorted(self.vals, x), len(self.vals) - 1)
        return np.where(self.vals[i] == x, i, 0)


def day_number(s):
    return (pd.to_datetime(s).to_numpy().astype("datetime64[D]").astype(int))


def load(data, seasons, through=None):
    """through: day number; games finished later are left out of every table and every id list."""
    d = lambda n, y: pd.read_parquet(os.path.join(data, "derived", f"{n}_{y}.parquet"))
    pa = pd.concat([d("pa", y) for y in seasons], ignore_index=True)
    games = pd.concat([d("games", y) for y in seasons], ignore_index=True)
    er = pd.concat([d("er", y) for y in seasons], ignore_index=True)
    scored = pd.concat([d("scored", y) for y in seasons], ignore_index=True)
    off = pd.concat([pd.read_parquet(os.path.join(data, f"mlb_officials_{y}.parquet")) for y in seasons])
    hp = off[off.official_position == "Home Plate"].drop_duplicates("game_pk").set_index("game_pk").official_id
    games["day"] = day_number(games.game_date)
    games["known"] = np.maximum(games.day, day_number(games.final_date))     # last day of play
    if through is not None:
        games = games[games.known <= through].copy()
        er, scored = er[er.game_pk.isin(games.game_pk)], scored[scored.game_pk.isin(games.game_pk)]
    games["ump"] = games.game_pk.map(hp).fillna(0).astype(int)
    games = games.sort_values(["day", "game_datetime", "game_pk"]).reset_index(drop=True)
    pa = pa.merge(games[["game_pk", "day", "known", "ump", "venue_id", "home_team_id", "away_team_id", "game_type"]],
                  on="game_pk")
    pa = pa.sort_values(["known", "game_pk", "idx"]).reset_index(drop=True)
    pa["stand"] = pa.stand.fillna("R")
    pa["p_throws"] = pa.p_throws.fillna("R")
    pa["bf_before"] = pa.groupby(["game_pk", "pitcher"]).cumcount()
    code = {}
    for name, cols in dict(player=["batter", "pitcher", "fielder_2"], park=["venue_id"], ump=["ump"],
                           team=["home_team_id", "away_team_id"]).items():
        vals = np.unique(np.concatenate([pa[c].fillna(0).to_numpy().astype(np.int64) for c in cols]))
        code[name] = Coder(vals)
    pitched = pa.groupby(["season", "pitcher"]).size()
    hits = pa.groupby(["season", "batter"]).size()
    # A pitcher batting (National League 2021): faced more batters than he batted himself.
    both = pd.concat([pitched.rename("p"), hits.rename("b")], axis=1).fillna(0)
    pb = both[(both.p > both.b) & ~both.index.get_level_values(1).isin(TWO_WAY)].index
    pa["pitcher_bats"] = pd.MultiIndex.from_frame(pa[["season", "batter"]]).isin(pb)
    return SimpleNamespace(pa=pa, games=games, er=er, scored=scored, code=code)


def ids_of(fr, pa):
    c = fr.code
    p = c["player"].of
    bl, tl = (pa.stand == "L").to_numpy().astype(int), (pa.p_throws == "L").to_numpy().astype(int)
    bat, pit = p(pa.batter), p(pa.pitcher)
    top = pa.top.to_numpy()
    ids = {"bat": bat, "pit": pit, "bat_split": 2 * bat + tl, "pit_split": 2 * pit + bl,
           "park": 2 * c["park"].of(pa.venue_id) + bl, "ump": c["ump"].of(pa.ump), "cat": p(pa.fielder_2.fillna(0)),
           "defence": c["team"].of(np.where(top, pa.home_team_id, pa.away_team_id)),
           "slot": np.where(pa.pitcher_bats, 9, pa.slot), "home": 1 - top.astype(int),
           "role": role_of(pa.is_sp.to_numpy(), pa.bf_before)}
    return 2 * bl + tl, ids


def sizes(fr):
    n = len(fr.code["player"].vals)
    return {"bat": n, "pit": n, "bat_split": 2 * n, "pit_split": 2 * n, "park": 2 * len(fr.code["park"].vals),
            "ump": len(fr.code["ump"].vals), "cat": n, "defence": len(fr.code["team"].vals), "slot": 10, "home": 2,
            "role": 4}


def real(pa):
    return pa[pa.cls != NO_PA]
