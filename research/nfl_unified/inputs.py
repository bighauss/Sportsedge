"""Pregame inputs for one fixture from local nflverse files. PAPER / 0u.

Expected-available rule, the same for every past game: on that week's club roster (active or game-day
inactive list), and not ruled Out or Doubtful on that week's injury report. Game-day inactives are NOT
used, because prop quotes are usually taken before that list is published. The designated starting
quarterback is the schedule's starter field; for a past game that is the man who did start.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import defense as DF
from . import players as PL
from .game import Game

AVAILABLE = ("ACT", "INA")


def _seasons(data, name, first, last, columns=None):
    return pd.concat([pd.read_parquet(Path(data) / f"{name}_{y}.parquet", columns=columns)
                      for y in range(first, last + 1)], ignore_index=True)


def tables(data, drives, plays, first, last):
    """-> (offense player-games, defense player-games) for the caches. Everything keyed by gsis id."""
    pl = pd.read_parquet(Path(data) / "players.parquet", columns=["gsis_id", "pfr_id"])
    games = drives.drop_duplicates("game_id")[["game_id", "date"]]
    snaps = DF.snap_rows(_seasons(data, "snaps", first, last), pl, games)
    stats = DF.stat_rows(_seasons(data, "spw", first, last))
    m = pl.dropna().drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    pr = _seasons(data, "pfrdef", first, last)
    pr = pd.DataFrame({"game_id": pr.game_id, "player_id": pr.pfr_player_id.map(m), "pressures": pr.def_pressures}).dropna(subset=["player_id"])
    off = PL.player_games(drives, plays, snaps[snaps.offense_snaps > 0])
    return off, DF.player_games(stats, snaps, pr)


def available(data, first, last):
    """Every skill and defensive player on a club's roster for a week and not ruled out, his injury tag, whether
    he then took a snap on his side of the ball, and `raw`: how often he did in earlier rostered weeks.

    `raw` for a row uses that player's earlier rows only (half life 2 weeks, 30% carried across seasons)."""
    r = _seasons(data, "rw", first, last, ["season", "week", "team", "position", "depth_chart_position", "status", "gsis_id", "game_type"])
    r = r[(r.game_type == "REG") & r.status.isin(AVAILABLE) & r.gsis_id.notna()].drop_duplicates(["season", "week", "gsis_id"])
    r["pos"] = r.depth_chart_position.where(r.depth_chart_position.isin(DF.GROUPS) & r.position.isin(DF.GROUPS), r.position)
    i = _seasons(data, "inj", first, last, ["season", "week", "gsis_id", "report_status", "game_type"])
    i = i[i.game_type == "REG"].drop_duplicates(["season", "week", "gsis_id"], keep="last")
    r = r.merge(i.drop(columns="game_type"), on=["season", "week", "gsis_id"], how="left")
    r = r[~r.report_status.isin(["Out", "Doubtful"])]
    pl = pd.read_parquet(Path(data) / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna().drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    s = _seasons(data, "snaps", first, last)
    s = s[s.game_type == "REG"].assign(gsis_id=lambda d: d.pfr_player_id.map(pl)).dropna(subset=["gsis_id"])
    s = s.groupby(["season", "week", "gsis_id"], as_index=False)[["offense_snaps", "defense_snaps"]].sum()
    r = r.merge(s, on=["season", "week", "gsis_id"], how="left").fillna({"offense_snaps": 0, "defense_snaps": 0})
    r["side"] = np.select([r.position.isin(["RB", "FB", "WR", "TE"]), r.pos.isin(list(DF.GROUPS)), r.position == "K"], ["O", "D", "K"], "")
    r = r[r.side != ""].sort_values(["gsis_id", "season", "week"], ignore_index=True)
    r["played"] = np.where(r.side == "D", r.defense_snaps > 0, r.offense_snaps > 0).astype(float)
    r["q"] = r.report_status.eq("Questionable")
    g, sn, y = r.gsis_id.to_numpy(), r.season.to_numpy(), r.played.to_numpy()
    prior = np.where(r.side == "D", 0.77, 0.86)
    raw, d, a, w = np.zeros(len(r)), 0.5 ** 0.5, 0.0, 0.0
    for k in range(len(r)):
        if k == 0 or g[k] != g[k - 1]:
            a = w = 0.0
        elif sn[k] != sn[k - 1]:
            a, w = 0.3 * a, 0.3 * w
        raw[k] = (a + 0.5 * prior[k]) / (w + 0.5)
        a, w = a * d + y[k], w * d + 1
    r["raw"] = raw
    return r[["season", "week", "team", "gsis_id", "side", "pos", "q", "raw", "played"]]


def play_chance(raw, q, c):
    """Chance of taking a snap; c = logistic coefficients (constant, logit raw, tag, tag x logit raw)."""
    x = np.log(np.clip(raw, 0.02, 0.985) / (1 - np.clip(raw, 0.02, 0.985)))
    return 1 / (1 + np.exp(-(c[0] + c[1] * x + np.asarray(q, float) * (c[2] + c[3] * x))))


class Rosters:
    """Expected-available players by (season, week, team), with their chance of playing."""

    def __init__(self, avail, coef):
        a = avail.assign(p=play_chance(avail.raw.to_numpy(), avail.q.to_numpy(), coef)).sort_values("gsis_id")
        self.t = {k: list(zip(x.gsis_id, x.side, x.pos, x.p)) for k, x in a.groupby(["season", "week", "team"])}

    def get(self, season, week, team):
        r = self.t.get((season, week, team), [])
        skill = tuple((p, PL.OFF_POS[q]) for p, s, q, _ in r if s == "O" and q in PL.OFF_POS)
        dfn = tuple((p, DF.GROUPS[q]) for p, s, q, _ in r if s == "D")
        kick = [p for p, s, _, _ in r if s == "K"]
        return skill, dfn, kick[0] if len(kick) == 1 else None, tuple((p, float(c)) for p, s, _, c in r if s != "K")


def game_of(row, rosters, mu):
    """row: an anchor.parquet record; mu = (home, away) expected points."""
    hs, hd, hk, hp = rosters.get(row.season, row.week, row.home)
    as_, ad, ak, ap = rosters.get(row.season, row.week, row.away)
    return Game(row.game_id, int(row.season), row.home, row.away, float(mu[0]), float(mu[1]), row.home_qb, row.away_qb,
                hs, as_, hd, ad, hk, ak, hp + ap)
