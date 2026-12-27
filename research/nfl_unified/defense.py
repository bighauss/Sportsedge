"""Defensive player shares: sacks, tackles + assists, interceptions. PAPER / 0u.

Team sacks, tackle credits and interceptions come from the same simulated snaps as the opponent's passing
and rushing, then each is split among the defenders expected to play. Definitions (nflverse weekly stats):
- tackles + assists = def_tackles_solo + def_tackles_with_assist + def_tackle_assists. It equals
  Pro-Football-Reference's combined tackles in 98.2% of 2025 player-games. It includes special-teams stops.
- sacks: half sacks count 0.5. Draws are integers, so the column is HALF_SACKS (2 = one sack).
DraftKings settles tackles from the official box score, whose scorer can differ from the later nflverse
revision by a tackle; prices here carry that extra uncertainty and do not model it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .volume import _codes

GROUPS = {"DE": "DE", "OLB": "LB", "ILB": "LB", "MLB": "LB", "LB": "LB", "DT": "DT", "NT": "DT", "DL": "DT",
          "CB": "CB", "DB": "CB", "FS": "S", "SS": "S", "S": "S"}
# Poisson fits on 2020-2024: own share history, and expected snaps times the pressure rate (sacks) or the
# position's interception rate (picks). Pressure rate says more about the next sack than past sacks do.
W_SACK = (0.126, 0.726)
W_INT = (0.49, 1.36)
HALF_SACK = 0.11
COVER = (0.97, 0.93, 0.97)      # most of the team total that rostered defenders can take: sacks, tackles, picks


def player_games(stats, snaps, pressures):
    """One row per defender game played, with shares of the team's sacks, pressures, picks and tackles."""
    k = ["game_id", "player_id"]
    g = snaps[snaps.defense_snaps > 0][[*k, "team", "position", "defense_pct", "season", "date"]]
    s = stats[[*k, "sacks", "tackles", "ints"]]
    g = g.merge(s, on=k, how="left").merge(pressures[[*k, "pressures"]].drop_duplicates(k), on=k, how="left")
    c = ["sacks", "tackles", "ints", "pressures"]
    g[c] = g[c].fillna(0.0)
    t = g.groupby(["game_id", "team"])[c].transform("sum").clip(lower=1)
    g["ss"], g["ps"], g["its"], g["ts"] = (g[a] / t[a] for a in ("sacks", "pressures", "ints", "tackles"))
    g["tps_n"] = g.ts
    g["snap"] = g.defense_pct.clip(lower=0.0)
    g["snap_l"] = g.snap
    g["one"] = 1.0
    g["pos"] = g.position.map(GROUPS).fillna("OTH")
    return g.sort_values(["date", "game_id", "team", "player_id"], ignore_index=True)


class DefUsage:
    def __init__(self, dg, date, season, gap=5.0):
        g = dg[(dg.date < date) & (dg.season >= season - 3)]
        codes, self.ids = _codes(g.player_id)
        self.at = {k: i for i, k in enumerate(self.ids)}
        n = np.bincount(codes)
        o = np.argsort(codes, kind="stable")
        rank = np.empty(len(codes), int)
        rank[o] = np.arange(len(codes)) - np.repeat(np.cumsum(n) - n, n)
        age = (n[codes] - 1 - rank) + gap * (season - g.season.to_numpy())
        f = lambda hl, x: np.bincount(codes, 0.5 ** (age / hl) * g[x].to_numpy(), minlength=len(n))  # noqa: E731
        self.v = np.stack([f(16, "ss"), f(16, "ps"), f(16, "its"), f(16, "one"), f(12, "tps_n"), f(12, "snap"),
                           f(3, "snap_l"), f(3, "one")], axis=1)
        m = g.groupby("pos")[["ss", "ps", "its", "ts", "snap"]].mean()
        self.pos = {p: m.loc[p].to_numpy() if p in m.index else g[["ss", "ps", "its", "ts", "snap"]].mean().to_numpy()
                    for p in ("DE", "LB", "DT", "CB", "S", "OTH")}

    def shares(self, roster, play=None):
        """roster: [(player_id, pos)] -> ids + [None], (sack, tackle, int) shares per game played (3, players + 1)."""
        a = np.ones(len(roster)) if play is None else np.asarray(play, float)
        out = np.zeros((3, len(roster) + 1))
        for i, (pid, pos) in enumerate(roster):
            j = self.at.get(pid)
            v = self.v[j] if j is not None else np.zeros(8)
            p = self.pos[pos]
            snap = (v[6] + 0.5 * p[4] * (0.4 if j is None else 1.0)) / (v[7] + 0.5)
            out[0, i] = W_SACK[0] * (v[0] + 4 * p[0]) / (v[3] + 4) + W_SACK[1] * snap * (v[1] + 2 * p[1]) / (v[5] + 2 * p[4])
            out[1, i] = snap * (v[4] + 2 * p[3]) / (v[5] + 2 * p[4])
            out[2, i] = W_INT[0] * (v[2] + 10 * p[2]) / (v[3] + 10) + W_INT[1] * snap * p[2] / p[4]
        for r, cover in zip(out, COVER):
            t = (r[:-1] * a).sum()
            r[:-1] *= cover / t if t > cover else (cover / t) ** 0.5 if t > 0 else 1.0
            r[-1] = max(1.0 - (r[:-1] * a).sum(), 0.01)
        return [x[0] for x in roster] + [None], out


def split(totals, share, mult, rng):
    """Multinomial split of per-draw team totals by share x per-game multiplier. -> (n, players + 1)"""
    w = share * mult
    return rng.multinomial(totals, w / w.sum(axis=1, keepdims=True))


def snap_rows(snaps, players, games):
    """nflverse snap counts -> gsis ids, regular-season dates."""
    m = players.dropna(subset=["pfr_id", "gsis_id"]).drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    s = snaps[snaps.game_type == "REG"].copy()
    s["player_id"] = s.pfr_player_id.map(m)
    s = s[s.player_id.notna()].merge(games[["game_id", "date"]], on="game_id")
    return s.drop_duplicates(["game_id", "player_id"])


def stat_rows(stats):
    s = stats[stats.season_type == "REG"]
    return pd.DataFrame({"game_id": s.game_id, "player_id": s.player_id, "sacks": s.def_sacks,
                         "tackles": s.def_tackles_solo + s.def_tackles_with_assist + s.def_tackle_assists,
                         "ints": s.def_interceptions})
