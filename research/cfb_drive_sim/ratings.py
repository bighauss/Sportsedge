"""Walk-forward opponent-adjusted team ratings. PAPER / 0u.

For every weekly block (cut at Tuesday 08:00 UTC) each statistic is fitted by weighted ridge on
team-game rows of games that kicked off at least 12 hours before the cut: value = mean + offence +
defence + home. Older games fade with a half-life and one extra factor per season boundary. Non-FBS
opponents share one team. A game is only ever rated from earlier blocks.
"""
from __future__ import annotations

import numpy as np

EPOCH_SHIFT = 4 + 8 / 24  # 2016-01-05 08:00 UTC is a Tuesday


def block_of(day):
    return np.floor((np.asarray(day, float) - EPOCH_SHIFT) / 7).astype(int)


def block_start(block):
    return block * 7 + EPOCH_SHIFT


class Ridge:
    """One solve per block for several statistics that share rows, weights and penalty."""

    def __init__(self, tg, stats, *, half_life, season_keep, ridge, max_age=900):
        self.stats, self.hl, self.keep, self.lam, self.max_age = stats, half_life, float(season_keep), ridge, max_age
        teams = np.unique(np.concatenate([tg.o.to_numpy(), tg.d.to_numpy()]))
        self.ix = {int(k): i for i, k in enumerate(teams)}
        self.T = len(teams)
        self.o = np.array([self.ix[int(k)] for k in tg.o])
        self.d = np.array([self.ix[int(k)] for k in tg.d])
        self.h = np.where(tg.neutral_site, 0.0, np.where(tg.home, 0.5, -0.5))
        self.day, self.season = tg.day.to_numpy(float), tg.season.to_numpy(int)
        self.y = tg[list(stats)].to_numpy(float)

    def fit(self, t0, season):
        """-> dict stat -> (mean, off[T], def[T], home) from games that ended before t0."""
        use = (self.day < t0 - 0.5) & (self.day > t0 - self.max_age)
        w = np.where(use, 0.5 ** ((t0 - self.day) / self.hl) * self.keep ** (season - self.season), 0.0)
        out = {}
        T = self.T
        for j, s in enumerate(self.stats):
            y = self.y[:, j]
            ok = np.flatnonzero(use & np.isfinite(y))
            if len(ok) < 200:
                out[s] = None
                continue
            ww, o, d, h, yy = w[ok], self.o[ok], self.d[ok] + T, self.h[ok], y[ok]
            mu = float(ww @ yy / ww.sum())
            r = yy - mu
            A = np.zeros((2 * T + 1, 2 * T + 1))
            A[np.arange(2 * T), np.arange(2 * T)] = np.bincount(o, ww, 2 * T) + np.bincount(d, ww, 2 * T) + self.lam
            od = np.bincount(o * T + d - T, ww, T * T).reshape(T, T)
            A[:T, T:2 * T] = od
            A[T:2 * T, :T] = od.T
            ho = np.bincount(o, ww * h, 2 * T) + np.bincount(d, ww * h, 2 * T)
            A[2 * T, :2 * T] = A[:2 * T, 2 * T] = ho
            A[2 * T, 2 * T] = ww @ (h * h) + 1e-6
            b = np.append(np.bincount(o, ww * r, 2 * T) + np.bincount(d, ww * r, 2 * T), ww @ (h * r))
            x = np.linalg.solve(A, b)
            out[s] = (mu, x[:T], x[T:2 * T], float(x[2 * T]))
        return out


def walk_forward(tg, stats, seasons, only=None, **kw):
    """Point-in-time predictions for every row of `seasons`: array (rows, stats), NaN before burn-in,
    as mean + offence + defence (home term kept apart), plus the fitted home term per row.
    only: row mask, to fit just the blocks a few rows need."""
    m = Ridge(tg, stats, **kw)
    blk = block_of(m.day)
    pred = np.full((len(tg), len(stats)), np.nan)
    home = np.full((len(tg), len(stats)), np.nan)
    want = np.isin(m.season, list(seasons)) & (True if only is None else only)
    for b in np.unique(blk[want]):
        rows = np.flatnonzero(blk == b)
        f = m.fit(block_start(b), int(m.season[rows].max()))
        for j, s in enumerate(stats):
            if f[s] is None:
                continue
            mu, off, dfn, hm = f[s]
            pred[rows, j] = mu + off[m.o[rows]] + dfn[m.d[rows]]
            home[rows, j] = hm
    return pred, home
