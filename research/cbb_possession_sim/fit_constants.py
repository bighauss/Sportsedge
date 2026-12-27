"""League constants for sim.py from chance rows (extract.possessions(..., chances=True)). PAPER / 0u.

Only play-by-play of the seasons passed in is read; the committed constants use 2021-22 to 2024-25.
Tables are indexed by seconds left and the offense's margin, so late fouling, hurry-up and stalling
come from how teams behaved, not from a hand-written rule.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from sim import FRACTION_BELOW, LATE, N_M, N_T, T_EDGES, cell, logit

NQ = 64
MIN_CELL = 80


def add_ghosts(c):
    """Time left when a period ended without another possession: a chance that never happened."""
    key = c.game_id.astype(np.int64) * 10 + c.period
    last = c[key.ne(key.shift(-1))]
    g = last[last.end > 0]
    out = pd.DataFrame({"game_id": g.game_id, "period": g.period, "start": g.end, "sec": g.end * 1.05 + 1,
                        "margin": -(g.margin + g.pts), "def_fouls": 0, "oreb": 0})
    return out


def last_scored(c):
    """For the ghosts above: did the period's last possession score?"""
    key = c.game_id.astype(np.int64) * 10 + c.period
    last = c[key.ne(key.shift(-1))]
    last = last[last.end > 0]
    return (c.groupby("poss_id").pts.sum().reindex(last.poss_id) > 0).to_numpy()


def _quant(x):
    return np.quantile(x, (np.arange(NQ) + .5) / NQ)


def fit(c):
    """c: chance rows of whole seasons. Returns a JSON-ready dict."""
    c = c.copy()
    c["fga"] = c.rim_a + c.mid_a + c.three_a
    c["trip"] = (c.ft_a > c.andone).astype(float)
    c["cont"] = c.poss_id.eq(c.poss_id.shift(-1)) & c.game_id.eq(c.game_id.shift(-1))
    # did the other team score on the possession before? (period starts count as no)
    pp = c.groupby("poss_id").pts.sum()
    first = c.drop_duplicates("poss_id")
    key = first.game_id.astype(np.int64) * 10 + first.period
    prev = pd.Series(pp.reindex(first.poss_id).shift(1).where((key == key.shift(1)).to_numpy()).fillna(0).to_numpy() > 0,
                     index=first.poss_id)
    c["prev"] = prev.reindex(c.poss_id).to_numpy()
    c["cell"] = cell(c.start.to_numpy(float), c.margin.to_numpy(float), (c.period == 1).to_numpy())
    late_part = (c.period >= 2) & (c.start < 240)
    n, one, two = c[~late_part], c[~late_part & (c.oreb == 0)], c[~late_part & (c.oreb > 0)]
    k = {"mean": {"dfoul": float(n.dfoul.sum() / len(n))}}

    allrate = lambda z, a, b: float(z[a].sum() / z[b].sum()) if isinstance(b, str) else float(z[a].mean())
    base = {"tov": n.tov.mean(), "three": allrate(n, "three_a", "fga"), "rim": allrate(n, "rim_a", "fga")}
    for name, z in (("first", one), ("second", two)):
        pre = z[z.def_fouls < 5]
        k[name] = {"tov": float(logit(z.tov.mean()) - logit(base["tov"])),
                   "three": float(logit(allrate(z, "three_a", "fga")) - logit(base["three"])),
                   "rim": float(logit(allrate(z, "rim_a", "fga")) - logit(base["rim"])),
                   "trip": float(pre.trip.mean())}
    k["after"] = {"tov": {}, "rim": {}, "make": {}}
    for name, z in (("stop", one[~one.prev]), ("score", one[one.prev])):
        k["after"]["tov"][name] = float(logit(z.tov.mean()) - logit(one.tov.mean()))
        k["after"]["rim"][name] = float(logit(allrate(z, "rim_a", "fga")) - logit(allrate(one, "rim_a", "fga")))
        # make shift at this group's own shot mix, so the mix change is not counted twice
        want = sum(z[x + "_m"].sum() for x in ("rim", "mid", "three"))
        base_m = sum(z[x + "_a"].sum() * one[x + "_m"].sum() / one[x + "_a"].sum() for x in ("rim", "mid", "three"))
        k["after"]["make"][name] = float(logit(want / z.fga.sum()) - logit(base_m / z.fga.sum()))
    sh = k["first"]["trip"]
    pre, bon = one[one.def_fouls < 5], one[one.def_fouls >= 6]
    quiet = ((pre.dfoul - pre.andone - pre.trip).clip(lower=0)).mean()
    k["common_foul"] = {"none": float(quiet), "bonus": float((bon.trip.mean() - sh) / (1 - sh))}
    t = n[(n.fga == 0) & (n.ft_a >= 2) & (n.def_fouls < 5)]
    k["three_shot_foul"] = float((t.ft_a == 3).mean())
    k["and_one"], k["oreb_by_miss"] = {}, {}
    single = n[(n.fga == 1) & (n.trip == 0) & (n.tov == 0)]
    miss_all = single[(single.rim_m + single.mid_m + single.three_m) == 0]
    ft_miss = n[(n.fga == 0) & (n.ft_a == 2) & (n.ft_m < 2)]
    # last free throw missed: all double misses, half of the single misses
    ft_reb = ft_miss.cont.sum() / ((ft_miss.ft_m == 0).sum() + .5 * (ft_miss.ft_m == 1).sum())
    ref = logit(c.cont.sum() / (c.fga - c.rim_m - c.mid_m - c.three_m + .45 * (c.ft_a - c.ft_m)).sum())
    for a in ("rim", "mid", "three"):
        k["and_one"][a] = float((single[single[a + "_m"] == 1].andone > 0).mean())
        k["oreb_by_miss"][a] = float(logit(miss_all[miss_all[a + "_a"] == 1].cont.mean()) - ref)
    k["oreb_by_miss"]["ft"] = float(logit(ft_reb) - ref)

    # clock tables
    g = add_ghosts(c)
    g["prev"] = last_scored(c)
    g["cell"] = cell(g.start.to_numpy(float), g.margin.to_numpy(float), (g.period == 1).to_numpy())
    f = pd.concat([c[c.oreb == 0][["cell", "start", "sec", "prev"]], g[["cell", "start", "sec", "prev"]]],
                  ignore_index=True)
    f["x"] = np.where(f.start <= FRACTION_BELOW, f.sec / f.start.clip(lower=1), f.sec)
    second = c[c.oreb > 0]
    def table(z):
        """Quantiles per cell; a thin cell uses both kinds of previous possession, then its time row."""
        by = [{c: v for c, v in y.groupby("cell").x if len(v) >= MIN_CELL} for y in (z, f)]
        row = {t: v for t, v in z.groupby(z.cell // N_M).x}
        return [_quant(next(y[i] for y in (*by, {i: row[i // N_M]}) if i in y)).round(4).tolist() for i in range(N_T * N_M)]
    k["dur_first"] = [table(f[f.prev == p]) for p in (False, True)]
    x2 = np.where(second.start <= FRACTION_BELOW, second.sec / second.start.clip(lower=1), second.sec)
    k["dur_second"] = [_quant(x2[(second.cell // N_M == t).to_numpy()]).round(4).tolist() for t in range(N_T)]

    # behaviour by time and margin
    late1 = c[c.oreb == 0]
    tabs = {x: np.zeros(N_T * N_M) for x in ("foul", "tov", "three", "make2", "make3")}
    trips = late1[late1.def_fouls >= 6].groupby("cell").trip.agg(["mean", "size"])
    for i, r in trips.iterrows():
        if r["size"] >= 50 and T_EDGES[i // N_M] <= LATE and i % N_M != N_M - 1:
            tabs["foul"][i] = max((r["mean"] - sh) / (1 - sh), 0)
    s = late1.groupby("cell")[["tov", "fga", "rim_m", "mid_m", "three_m", "rim_a", "mid_a", "three_a", "trip"]].sum()
    s["n"] = late1.groupby("cell").size()
    p1 = {"tov": one.tov.sum() / (len(one) - one.trip.sum()), "three": one.three_a.sum() / one.fga.sum(),
          "m2": (one.rim_m + one.mid_m).sum() / (one.rim_a + one.mid_a).sum(), "m3": one.three_m.sum() / one.three_a.sum()}
    # Turnovers and makes vary by time, and in the last three minutes also by margin (a tied team holds for the last
    # shot, a team three down shoots threes). Before that they would mostly show that the better team leads,
    # which the matchup rates already hold; the margin's own effect is const["chase"] (calibrate.py).
    i = np.asarray(s.index)
    pool = s.groupby([i // N_M, i % N_M == N_M - 1]).transform("sum")
    m_bin = i % N_M
    close = (T_EDGES[i // N_M] <= LATE) & (m_bin >= 2) & (m_bin <= N_M - 4)         # -10 to +10
    shrink = 30.

    def shift(num, den, p):
        """Logit difference from p, by time, then toward the cell's own value where `close`."""
        by_time = (pool[num[0]] + (pool[num[1]] if len(num) > 1 else 0) + shrink * p) / (sum(pool[x] for x in den) + shrink)
        own = (sum(s[x] for x in num) + shrink * by_time) / (sum(s[x] for x in den) + shrink)
        return logit(np.where(close, own, by_time)) - logit(p)
    s["open"], pool["open"] = s.n - s.trip, pool.n - pool.trip
    tabs["tov"][i] = shift(["tov"], ["open"], p1["tov"])
    tabs["make2"][i] = shift(["rim_m", "mid_m"], ["rim_a", "mid_a"], p1["m2"])
    tabs["make3"][i] = shift(["three_m"], ["three_a"], p1["m3"])
    tabs["three"][i] = logit((s.three_a + shrink * p1["three"]) / (s.fga + shrink)) - logit(p1["three"])
    k["cell"] = {a: b.round(4).tolist() for a, b in tabs.items()}
    k["sd"] = {"tempo": 0., "foul": 0.}
    k["chase"] = 0.
    k["half_foul"], k["half_tov"], k["half_make"] = [1., 1.], [0., 0.], [0., 0.]
    return k


def fit_halves(const, c, rates, n=40000, seed=5):
    """Scale fouls and turnovers in each half until a league-average game has the real free throws,
    turnovers and points per half. `rates`: league-average inputs, {name: (1, 2)}; `c`: the chance rows used by fit."""
    from sim import simulate
    a = c[c.period <= 2].groupby("period")[["ft_a", "tov", "pts"]].sum() / (2 * c.game_id.nunique())
    for _ in range(4):
        o = simulate(rates, np.ones(1), const, n, seed)
        for h in (0, 1):
            got = {x: (o["HALF"][x] if h == 0 else o[x] - o["HALF"][x]).mean() for x in ("FTA", "TOV")}
            pts = o["PTS"][..., h].mean()
            const["half_make"][h] += float((a.pts[h + 1] - pts) / 15.)               # ~15 points per logit and half
            const["half_foul"][h] = float(const["half_foul"][h] * (a.ft_a[h + 1] / got["FTA"]) ** .8)
            const["half_tov"][h] = float(const["half_tov"][h] + np.log(a.tov[h + 1] / got["TOV"]))
    return const
