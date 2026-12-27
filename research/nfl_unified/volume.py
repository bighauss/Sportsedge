"""How a team's pass/run mix, efficiency, sacks and pace shift the drives it draws. PAPER / 0u.

Each past drive gets eight residuals: what it did beyond the average drive with the same outcome from the
same score state. A team's decayed, shrunk average residual (its own offense plus the opponent's defense)
is the shift we want; an exponential tilt of the drive weights reaches it to first order. Touchdown, field
goal and punt probabilities do not move (weights are re-normalised inside each outcome), so these inputs
never act as team-score inputs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import drives as D
from .engine import N_GROUPS, group_of

FEATURES = ("dropbacks", "runs", "pass_yds_eff", "rush_yds_eff", "sack_eff", "comp_eff", "pace", "qb_runs")
RATES = {"ypd": 6.4, "ypr": 4.4, "sack": 0.062, "comp": 0.575, "sec": 27.0}   # fixed centring constants


def drive_features(dr, pl):
    """(n_drives, 8) raw features; row order = dr order, pl.drive = dr.idx."""
    k, y, i, n = pl.kind.to_numpy(), pl.yards.to_numpy(), pl.drive.to_numpy(), len(dr)
    if n and dr.idx.iat[0]:
        i = i - dr.idx.iat[0]
    s = lambda m, w=None: np.bincount(i[m], None if w is None else w[m], minlength=n).astype(float)  # noqa: E731
    db = s(np.isin(k, (D.INC, D.CMP, D.INT, D.SACK, D.SCRAM)))
    run = s(k == D.RUN)
    return np.column_stack([
        db, run, s(k == D.CMP, y) - RATES["ypd"] * db, s(k == D.RUN, y) - RATES["ypr"] * run,
        s(k == D.SACK) - RATES["sack"] * db, s(k == D.CMP) - RATES["comp"] * db,
        dr.elapsed.to_numpy() * (~dr.ends_half.to_numpy()) - RATES["sec"] * dr.n_plays.to_numpy() * (~dr.ends_half.to_numpy()),
        s(np.isin(k, (D.QBRUN, D.SCRAM)))])


def cells(dr):
    g = group_of(np.minimum(dr.half.to_numpy(), 2), dr.left.to_numpy(), dr.margin.to_numpy())
    cat = dr.cat.map({c: i for i, c in enumerate(D.CATS)}).to_numpy()
    return g * len(D.CATS) + cat


def residualise(x, cell, prior):
    """x minus the mean of the `prior` rows in the same cell; cells with no prior row use the overall mean."""
    m = N_GROUPS * len(D.CATS)
    cnt = np.bincount(cell[prior], minlength=m)
    base = x[prior].mean(axis=0)
    mean = np.stack([np.bincount(cell[prior], x[prior, j], minlength=m) for j in range(x.shape[1])], axis=1)
    mean = (mean + 5 * base) / (cnt + 5)[:, None]
    return x - mean[cell]


def decayed_sums(keys, season, values, now_season, half_life, gap):
    """{key: decayed sum of values} with age counted in that key's own games; rows must be in time order.
    Earlier seasons are aged by a further `gap` games per season."""
    codes, uniq = _codes(keys)
    m = len(uniq)
    cnt = np.bincount(codes, minlength=m)
    o = np.argsort(codes, kind="stable")
    rank = np.empty(len(codes), int)
    rank[o] = np.arange(len(codes)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    age = (cnt[codes] - 1 - rank) + gap * (now_season - np.asarray(season))
    w = 0.5 ** (age / half_life)
    out = np.stack([np.bincount(codes, w * values[:, j], minlength=m) for j in range(values.shape[1])], axis=1)
    return dict(zip(uniq, out))


def _codes(keys):
    uniq, codes = np.unique(np.asarray(keys, dtype=str), return_inverse=True)
    return codes, [str(u) for u in uniq]


def tilt(resid, cell, w, shift):
    """Per-drive log weights that move the weighted mean residual by `shift`, outcome shares unchanged."""
    if not np.any(shift):
        return np.zeros(len(resid))
    W = w / w.sum()
    r = resid - W @ resid
    cov = (r * W[:, None]).T @ r
    lam = np.linalg.solve(cov + 1e-6 * np.diag(np.diag(cov) + 1e-9), shift)
    lt = np.clip(resid @ lam, -2.5, 2.5)
    m = cell.max() + 1
    a, b = np.bincount(cell, w, minlength=m), np.bincount(cell, w * np.exp(lt), minlength=m)
    with np.errstate(divide="ignore", invalid="ignore"):
        fix = np.where(a > 0, np.log(a / b), 0.0)
    return lt + fix[cell]


def shocks(p):
    """Five equally likely per-game departures from the pregame mean: none, a passing day (more dropbacks, fewer
    runs, better yards per dropback) and its opposite, a good and a bad rushing day. Mean zero by construction."""
    a, b = np.zeros(len(FEATURES)), np.zeros(len(FEATURES))
    ix = {f: i for i, f in enumerate(FEATURES)}
    z = 2.5 ** 0.5                                         # 2 of 5 points at +-z give each shock unit variance
    a[ix["dropbacks"]], a[ix["runs"]], a[ix["pass_yds_eff"]] = z * p["dropbacks"], z * p["runs"], z * p["pass_yds_eff"]
    b[ix["rush_yds_eff"]] = z * p["rush_yds_eff"]
    return [0 * a] if not (a.any() or b.any()) else [0 * a, a, -a, b, -b]


# half life (games), offense / defense / starting-QB shrink (drives), coefficients. Chosen on 2019-2024.
SPEC = {
    "dropbacks": dict(hl=8, ko=40, kd=250, kq=100, b=(0.55, 1.2, 0.85)),
    "runs": dict(hl=8, ko=40, kd=250, kq=100, b=(0.7, 1.35, 0.6)),
    "pass_yds_eff": dict(hl=16, ko=100, kd=250, kq=100, b=(0.5, 0.85, 0.65)),
    "rush_yds_eff": dict(hl=16, ko=100, kd=250, kq=100, b=(0.4, 0.95, 0.35)),
    "sack_eff": dict(hl=16, ko=100, kd=250, kq=100, b=(0.15, 0.5, 1.05)),
    "comp_eff": dict(hl=16, ko=100, kd=250, kq=100, b=(0.1, 1.0, 1.15)),
    "pace": dict(hl=8, ko=40, kd=250, kq=100, b=(0.45, 0.4, 1.0)),
    "qb_runs": dict(hl=8, ko=100, kd=250, kq=40, b=(0.15, 0.3, 1.35)),
}
GAP = 8


def team_games(dr, pl, resid):
    """One row per team-game: summed drive residuals, drive count and the primary passer."""
    t = dr[["game_id", "season", "week", "date", "off", "dfn"]].copy()
    for j, f in enumerate(FEATURES):
        t[f] = resid[:, j]
    t["n"] = 1.0
    k = ["date", "game_id", "season", "week", "off", "dfn"]
    g = t.groupby(k, as_index=False)[[*FEATURES, "n"]].sum()
    p = pl[pl.passer.notna()]
    q = pd.DataFrame({"game_id": p.game_id.to_numpy(), "off": dr.off.to_numpy()[p.drive.to_numpy() - dr.idx.iat[0]],
                      "qb": p.passer.to_numpy()})
    q = q.groupby(["game_id", "off", "qb"], as_index=False).size().sort_values("size").drop_duplicates(["game_id", "off"], keep="last")
    return g.merge(q[["game_id", "off", "qb"]], on=["game_id", "off"], how="left").sort_values(["date", "game_id", "off"], ignore_index=True)


class Tendencies:
    """Point-in-time drive-residual shifts from team-games strictly before `date`."""

    def __init__(self, games, date, season):
        g = games[games.date < date]
        v = g[[*FEATURES, "n"]].to_numpy(float)
        self.t = {}
        for hl in {s["hl"] for s in SPEC.values()}:
            q = g.qb.notna().to_numpy()
            self.t[hl] = (decayed_sums(g.off, g.season, v, season, hl, GAP), decayed_sums(g.dfn, g.season, v, season, hl, GAP),
                          decayed_sums(g.qb[q], g.season[q], v[q], season, hl, GAP))

    def shift(self, off, dfn, qb):
        out = np.zeros(len(FEATURES))
        for j, f in enumerate(FEATURES):
            s = SPEC[f]
            for table, key, k, b in zip(self.t[s["hl"]], (off, dfn, qb), (s["ko"], s["kd"], s["kq"]), s["b"]):
                row = table.get(key)
                if b and row is not None:
                    out[j] += b * row[j] / (row[-1] + k)
        return out
