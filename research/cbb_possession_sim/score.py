"""Slate runner and distribution scoring for the CBB possession simulator. PAPER / 0u, research only.

`run` simulates games in chunks and reduces each quantity's draws to the numbers scoring needs:
mean, sd, P(home win), CRPS, and the randomised-free PIT pair (P(X < y), P(X <= y)) at the final.
`normal_rows` gives the same numbers for the plain baseline's normal distribution.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

import matchup as MU

QUANTITIES = ("FG_margin", "FG_total", "FG_home", "FG_away", "1H_margin", "1H_total", "1H_home", "1H_away",
              "2H_margin", "2H_total")
SQRT2 = math.sqrt(2)


def quantities(res):
    """(games, draws) arrays. FG and 2H include overtime."""
    p = res["PTS"].astype(np.int32)
    fg, h1 = p.sum(3), p[..., 0]
    h2 = fg - h1
    out = {}
    for name, a in (("FG", fg), ("1H", h1), ("2H", h2)):
        out[name + "_margin"], out[name + "_total"] = a[..., 0] - a[..., 1], a[..., 0] + a[..., 1]
        if name != "2H":
            out[name + "_home"], out[name + "_away"] = a[..., 0], a[..., 1]
    return out


def actuals(games):
    fg = games[["home_score", "away_score"]].to_numpy(float)
    h1 = games[["home_1h", "away_1h"]].to_numpy(float)
    h2 = fg - h1
    out = {}
    for name, a in (("FG", fg), ("1H", h1), ("2H", h2)):
        out[name + "_margin"], out[name + "_total"] = a[:, 0] - a[:, 1], a[:, 0] + a[:, 1]
        if name != "2H":
            out[name + "_home"], out[name + "_away"] = a[:, 0], a[:, 1]
    return out


def crps_draws(x, y):
    """CRPS of an empirical distribution (sorted-sample form, fair n(n-1) correction)."""
    n = x.shape[1]
    xs = np.sort(x, axis=1).astype(float)
    w = 2 * np.arange(1, n + 1) - n - 1
    return np.abs(xs - y[:, None]).mean(1) - (xs * w).sum(1) / (n * (n - 1))


def run(inp, const, games, *, n=2000, seed=11, chunk=64):
    """inp: matchup.inputs(...) for the rows of `games`, in the same order."""
    y = actuals(games)
    rows = []
    for a in range(0, len(games), chunk):
        sl = slice(a, a + chunk)
        res = MU.run(inp, sl, const, n, seed + a)
        q = quantities(res)
        d = {}
        for k, x in q.items():
            t = y[k][sl]
            d[k + "_mean"], d[k + "_sd"] = x.mean(1), x.std(1)
            d[k + "_lt"], d[k + "_le"] = (x < t[:, None]).mean(1), (x <= t[:, None]).mean(1)
            d[k + "_crps"] = crps_draws(x, t)
        d["p_home"] = (q["FG_margin"] > 0).mean(1)
        d["p_ot"] = (res["N_OT"] > 0).mean(1)
        d["poss"] = res["POSS"].mean((1, 2))
        for k in ("FTA", "TOV", "OREB", "FG3M", "FG2M"):
            d[k] = res[k].mean((1, 2))
        rows.append(pd.DataFrame(d))
    return pd.concat(rows, ignore_index=True)


def phi(z):
    return .5 * (1 + np.vectorize(math.erf)(z / SQRT2))


def normal_rows(means, sds, games):
    """Baseline rows. means/sds: {quantity: array or scalar}; a half-point continuity cell is used."""
    y = actuals(games)
    d = {}
    for k in QUANTITIES:
        mu, sd = np.asarray(means[k], float), np.broadcast_to(np.asarray(sds[k], float), len(games))
        z = (y[k] - mu) / sd
        d[k + "_mean"], d[k + "_sd"] = mu, sd
        d[k + "_lt"], d[k + "_le"] = phi((y[k] - .5 - mu) / sd), phi((y[k] + .5 - mu) / sd)
        d[k + "_crps"] = sd * (z * (2 * phi(z) - 1) + 2 * np.exp(-z * z / 2) / math.sqrt(2 * math.pi) - 1 / math.sqrt(math.pi))
    d["p_home"] = phi(np.asarray(means["FG_margin"], float) / sds["FG_margin"])
    return pd.DataFrame(d)


def coverage(rows, k, level):
    """Share of finals inside the central interval, using the mid-PIT."""
    pit = (rows[k + "_lt"] + rows[k + "_le"]) / 2
    return float(((pit >= (1 - level) / 2) & (pit <= (1 + level) / 2)).mean())
