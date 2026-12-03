"""Paired day-block bootstrap. Days are resampled with replacement (all rows of a drawn day enter together), so rows sharing a
game day are treated as one cluster. The draw sequence (np.random.default_rng(seed).integers(0, nd, nd) per rep over sorted
unique days) is identical to the one used by every CBB experiment since v2.1, so CIs reproduce exactly."""
import numpy as np
from .guard import _as_date

REPS, SEED = 2000, 20261202
MIN_DAYS = 10  # fewer independent day clusters than this -> no CI (a day-block bootstrap over 3-4 days is meaningless)


class DayBlock:
    def __init__(self, days, reps=REPS, seed=SEED):
        D = [_as_date(d) for d in days]
        self.days = sorted(set(D)); ix = {d: i for i, d in enumerate(self.days)}
        self.idx = np.array([ix[d] for d in D], dtype=int); nd = len(self.days)
        rng = np.random.default_rng(seed)
        self.W = np.stack([np.bincount(rng.integers(0, nd, nd), minlength=nd) for _ in range(reps)]).astype(float) if nd else np.zeros((reps, 0))
        self.cnt = np.bincount(self.idx, minlength=nd).astype(float)
        self.N = self.W @ self.cnt

    def daysum(self, v):
        return np.bincount(self.idx, weights=np.asarray(v, float), minlength=len(self.days))

    def mean(self, v, mask=None):
        """bootstrap distribution (reps,) of the row mean of v (optionally over a boolean row mask)."""
        v = np.asarray(v, float)
        if mask is None: return (self.W @ self.daysum(v)) / self.N
        m = np.asarray(mask, float)
        return (self.W @ self.daysum(v * m)) / (self.W @ self.daysum(m))

    def ratio(self, num, den):
        return (self.W @ self.daysum(num)) / (self.W @ self.daysum(den))


def enough_days(days):
    return len({_as_date(d) for d in days}) >= MIN_DAYS


def ci(dist, nd=4):
    return [round(float(np.percentile(dist, 2.5)), nd), round(float(np.percentile(dist, 97.5)), nd)]


def ci_list_based(rows_by_day, f, reps=REPS, seed=SEED, nd=4):
    """General (slow) fallback: f(list_of_rows) on each resample; same draw sequence as DayBlock."""
    days = sorted(rows_by_day); rng = np.random.default_rng(seed); out = []
    for _ in range(reps):
        out.append(f([z for j in rng.integers(0, len(days), len(days)) for z in rows_by_day[days[j]]]))
    return ci(out, nd)
