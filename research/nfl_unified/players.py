"""Point-in-time player usage weights and the per-play allocation of a simulated drive ledger. PAPER / 0u.

Every simulated snap is given to one player (or to the named residual, never dropped), so player columns
always add up to the team column in every draw. The designated starting quarterback gets every pass and
quarterback run until a drawn exit time; after that they go to the backup residual.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import drives as D
from .volume import _codes

OFF_POS = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE"}
CMP_EDGES = (4, 9, 16, 25)            # yards classes 0-4 of a completion
RUN_EDGES = (1, 4, 9, 15)             # yards classes 0-4 of a run
N_CMP, N_INC, N_RUN = 7, 4, 7         # class 5 = short touchdown, class 6 = longer touchdown
STATS = (["tgt", "cmp"] + [f"cy{i}" for i in range(5)] + ["tz"] + [f"ia{i}" for i in range(4)]
         + ["run"] + [f"ry{i}" for i in range(5)] + ["rz"])
IX = {k: i for i, k in enumerate(STATS)}
P = {"hl_tgt": 4.0, "hl_run": 3.0, "hl_prof": 16.0, "gap": 5.0, "m_share": 0.5, "k_catch": 80.0, "k_prof": 40.0,
     "k_z": 30.0, "cover_tgt": 0.97, "cover_run": 0.98, "gamma": 0.6, "kappa_tgt": 0.0, "kappa_run": 0.0,
     "p_exit": 0.095}


def play_class(pl):
    """Allocation class code of each play: completions 0-6, incomplete targets 7-10, runs 11-17, else -1."""
    k, y, td, z, a = (pl[c].to_numpy() for c in ("kind", "yards", "td", "zone", "air"))
    out = np.full(len(pl), -1, int)
    c, r = k == D.CMP, k == D.RUN
    out[c] = np.where(td[c] == 1, np.where(z[c] <= 1, 5, 6), np.digitize(y[c], CMP_EDGES))
    i = np.isin(k, (D.INC, D.INT)) & pl.targeted.to_numpy()
    out[i] = N_CMP + a[i]
    out[r] = N_CMP + N_INC + np.where(td[r] == 1, np.where(z[r] == 0, 5, 6), np.digitize(y[r], RUN_EDGES))
    return out


def player_games(dr, pl, snaps):
    """One row per offensive player-game played (snap counts), with usage counts and team denominators.

    snaps: DataFrame game_id, player_id, team, position (played at least one offensive snap)."""
    k, y, z = pl.kind.to_numpy(), pl.yards.to_numpy(), pl.zone.to_numpy()
    tg = pl.receiver.notna().to_numpy() & np.isin(k, (D.CMP, D.INC, D.INT))
    v = np.zeros((len(pl), len(STATS)))
    c, inc, run = (k == D.CMP) & tg, tg & (k != D.CMP), k == D.RUN
    v[tg, IX["tgt"]] = 1
    v[c, IX["cmp"]] = 1
    v[np.flatnonzero(c), IX["cy0"] + np.digitize(y[c], CMP_EDGES)] = 1
    v[tg & (z <= 1), IX["tz"]] = 1
    v[np.flatnonzero(inc), IX["ia0"] + pl.air.to_numpy()[inc]] = 1
    v[run, IX["run"]] = 1
    v[np.flatnonzero(run), IX["ry0"] + np.digitize(y[run], RUN_EDGES)] = 1
    v[run & (z == 0), IX["rz"]] = 1
    who = np.where(run, pl.rusher.to_numpy(), pl.receiver.to_numpy())
    off = dr.off.to_numpy()[pl.drive.to_numpy() - dr.idx.iat[0]]
    use = (tg | run) & pd.notna(who)
    t = pd.DataFrame(v[use], columns=STATS)
    t.insert(0, "player_id", who[use])
    t.insert(0, "team", off[use])
    t.insert(0, "game_id", pl.game_id.to_numpy()[use])
    g = t.groupby(["game_id", "team", "player_id"], as_index=False).sum()
    g = snaps[["game_id", "team", "player_id", "position"]].merge(g, on=["game_id", "team", "player_id"], how="outer")
    g[STATS] = g[STATS].fillna(0.0)
    tot = g.groupby(["game_id", "team"])[["tgt", "run"]].transform("sum")
    g["T_tgt"], g["T_run"] = tot.tgt, tot.run
    m = dr.drop_duplicates("game_id")[["game_id", "season", "date"]]
    g = g.merge(m, on="game_id")
    g["pos"] = g.position.map(OFF_POS).fillna("OTH")
    return g.sort_values(["date", "game_id", "team", "player_id"], ignore_index=True)


class Usage:
    """Usage state from player-games strictly before `date`."""

    def __init__(self, pg, date, season, params=None):
        self.p = p = dict(P, **(params or {}))
        g = pg[(pg.date < date) & (pg.season >= season - 3)]
        if not len(g):
            raise D.NoData("NO_DATA:NO_PRIOR_PLAYER_GAMES")
        codes, self.ids = _codes(g.player_id)
        self.at = {k: i for i, k in enumerate(self.ids)}
        n = np.bincount(codes)
        o = np.argsort(codes, kind="stable")
        rank = np.empty(len(codes), int)
        rank[o] = np.arange(len(codes)) - np.repeat(np.cumsum(n) - n, n)
        age = (n[codes] - 1 - rank) + p["gap"] * (season - g.season.to_numpy())
        w = {h: 0.5 ** (age / p[h]) for h in ("hl_tgt", "hl_run", "hl_prof")}
        b = lambda ww, x: np.bincount(codes, ww * x, minlength=len(n))  # noqa: E731
        ts, rs = (g[a].to_numpy() / np.maximum(g[c].to_numpy(), 1) for a, c in (("tgt", "T_tgt"), ("run", "T_run")))
        self.share = np.stack([b(w["hl_tgt"], ts), b(w["hl_tgt"], 1.0), b(w["hl_run"], rs), b(w["hl_run"], 1.0)], axis=1)
        s = g[STATS].to_numpy()
        self.prof = np.stack([b(w["hl_prof"], s[:, j]) for j in range(len(STATS))], axis=1)
        # position means; shares per game played, profiles pooled
        self.pos_share, self.pos_prof = {}, {}
        for q in ("QB", "RB", "WR", "TE", "OTH"):
            k = (g.pos == q).to_numpy()
            if not k.any():
                k = np.ones(len(g), bool)
            self.pos_share[q] = (float(ts[k].mean()), float(rs[k].mean()))
            self.pos_prof[q] = s[k].sum(axis=0) + 1e-3

    def weights(self, roster, play=None):
        """roster: list of (player_id, pos) skill players; play: their chances of taking a snap (default 1).

        -> (ids + [None], class weights (N_CMP + N_INC + N_RUN, players + 1), target shares, run shares).
        The last column is the residual. Shares are per game played."""
        p, n = self.p, len(roster)
        nc = N_CMP + N_INC + N_RUN
        W = np.zeros((nc, n + 1))
        st, sr = np.zeros(n), np.zeros(n)
        rows = []
        for i, (pid, pos) in enumerate(roster):
            j = self.at.get(pid)
            a = self.share[j] if j is not None else np.zeros(4)
            f = self.prof[j] if j is not None else np.zeros(len(STATS))
            ps, pp = self.pos_share[pos], self.pos_prof[pos]
            new = 0.35 if j is None else 1.0             # no NFL snap yet: a fraction of the position mean
            st[i] = (a[0] + p["m_share"] * ps[0] * new) / (a[1] + p["m_share"])
            sr[i] = (a[2] + p["m_share"] * ps[1] * new) / (a[3] + p["m_share"])
            rows.append((f, pp))
        a = np.ones(n) if play is None else np.asarray(play, float)
        st, rt = _cover(st, p["cover_tgt"], p["gamma"], a)
        sr, rr = _cover(sr, p["cover_run"], p["gamma"], a)
        rows.append((np.zeros(len(STATS)), self.pos_prof["WR"]))
        st, sr = np.append(st, rt), np.append(sr, rr)
        for i, (f, pp) in enumerate(rows):
            g = lambda a, b, k: (f[IX[a]] + k * pp[IX[a]] / pp[IX[b]]) / (f[IX[b]] + k)  # noqa: E731,B023
            c = g("cmp", "tgt", p["k_catch"])
            for q in range(5):
                W[q, i] = st[i] * c * g(f"cy{q}", "cmp", p["k_prof"])
                W[N_CMP + N_INC + q, i] = sr[i] * g(f"ry{q}", "run", p["k_prof"])
            W[5, i] = st[i] * g("tz", "tgt", p["k_z"])
            W[6, i] = W[3, i] + W[4, i]
            misses = f[IX["tgt"]] - f[IX["cmp"]]
            pm = pp[IX["tgt"]] - pp[IX["cmp"]]
            for q in range(4):
                W[N_CMP + q, i] = st[i] * (1 - c) * (f[IX[f"ia{q}"]] + p["k_prof"] * pp[IX[f"ia{q}"]] / pm) / (misses + p["k_prof"])
            W[N_CMP + N_INC + 5, i] = sr[i] * g("rz", "run", p["k_z"])
            W[N_CMP + N_INC + 6, i] = W[N_CMP + N_INC + 3, i] + W[N_CMP + N_INC + 4, i]
        return [r[0] for r in roster] + [None], W, st, sr


def _cover(s, cover, gamma, play):
    """Rescale shares partway toward `cover` on average over who plays; what is left is the residual share."""
    t = (s * play).sum()
    if t <= 0:
        return s, 1.0
    s = s * (cover / t) ** gamma
    t = (s * play).sum()
    if t > 0.99:
        s, t = s * 0.99 / t, 0.99
    return s, 1.0 - t


def game_shares(share, playing, kappa, rng):
    """(n, players) multipliers of the class weights: 0 for a player who sits out, otherwise a gamma draw whose
    spread falls with his share (concentration kappa), the same for every play of that simulated game."""
    m = np.concatenate([playing, np.ones((len(playing), 1), bool)], axis=1).astype(float)
    if kappa > 0:
        a = np.maximum(kappa * share, 0.02)
        m *= rng.gamma(a, size=m.shape) / a
        m[:, -1] = np.maximum(m[:, -1], 1e-6)              # the residual can always take a play
    return m


class QbRuns:
    """Yards per quarterback run relative to the league, from earlier plays, shrunk by `k` runs."""

    def __init__(self, dr, pl, season, k=60.0):
        m = np.isin(pl.kind.to_numpy(), (D.QBRUN, D.SCRAM)) & pl.rusher.notna().to_numpy()
        q = pd.DataFrame({"qb": pl.rusher.to_numpy()[m], "y": pl.yards.to_numpy()[m].astype(float),
                          "s": dr.season.to_numpy()[pl.drive.to_numpy()[m] - dr.idx.iat[0]]})
        q = q[q.s >= season - 3]
        self.mean, self.k = float(q.y.mean()), k
        self.t = q.groupby("qb").y.agg(["sum", "size"]).to_dict("index")

    def ratio(self, qb):
        a = self.t.get(qb, {"sum": 0.0, "size": 0})
        return (a["sum"] + self.k * self.mean) / (a["size"] + self.k) / self.mean


def expand(ledger, pl):
    """Simulated snaps of a drive ledger, cut at the end of the half: (ledger row, play row) index arrays."""
    row = ledger["global_row"]
    n = pl["n_plays"][row]
    lr = np.repeat(np.arange(len(row)), n)
    pr = np.repeat(pl["p0"][row], n) + np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    ok = pl["t"][pr] <= ledger["cut"][lr] + 1e-6
    return lr[ok], pr[ok]


def allocate(cls, W, sim, mult, rng):
    """Player column index for each play from class weights W and the per-game multipliers of `game_shares`."""
    c = np.cumsum(W[cls] * mult[sim], axis=1)
    out = (c <= (rng.random(len(cls)) * c[:, -1])[:, None]).sum(axis=1)
    return np.minimum(out, W.shape[1] - 1)
