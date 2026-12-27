"""Vectorised NFL game simulator that replays whole historical drives. PAPER / 0u, research challenger.

Differences from D2 (`research/nfl_drive_sim/drive_sim.py`, unchanged):
- a drive is drawn from past drives that started with a similar clock AND score margin, and its clock use,
  plays and points stay together (D2 draws elapsed time separately from the yards);
- points land in the quarter in which they are scored, not the quarter in which the drive ends;
- the extra point or two-point try is re-drawn from the simulated margin;
- team strength is an exponential tilt of the drive weights that hits given expected points
  (`anchor`, by default the frozen R2 projection), so every market in one draw agrees with it.
Nothing here reads a price or a betting line.
"""
from __future__ import annotations

import math

import numpy as np

from . import drives as D

MARGINS = np.array([-16, -8, -3, 0, 1, 4, 9, 17])       # 9 margin groups: <=-17 ... 0 ... >=17
Q3_MAP = np.array([0, 1, 2, 2, 2, 2, 2, 3, 4])           # third quarter uses 5 wider groups
N_GROUPS = 1 + 5 + 9
DEFAULT = {"season_decay": 0.85, "window": 0.12, "window_s": 12.0, "min_rows": 80,
           "fg_decay": 0.5, "fg_add": 0.0, "rho_shock": 0.5}
MAX_DRIVES = 80


def group_of(half, left, margin):
    """State group of a drive start. First half: one group (margin barely matters); third quarter: 5
    margin groups; fourth quarter and overtime: 9."""
    half, left, margin = np.asarray(half), np.asarray(left, float), np.asarray(margin)
    m = np.digitize(margin, MARGINS)
    return np.where(half == 1, 0, np.where((half == 2) & (left > 900), 1 + Q3_MAP[m], 6 + m))


class Pool:
    """Past drives sorted by (group, clock left); one per date, shared by all games on that date."""

    def __init__(self, dr, season, params=None):
        self.p = p = dict(DEFAULT, **(params or {}))
        if not len(dr):
            raise D.NoData("NO_DATA:NO_PRIOR_DRIVES")
        dr = dr[dr.half <= 2]
        g = group_of(dr.half.to_numpy(), dr.left.to_numpy(), dr.margin.to_numpy())
        o = np.lexsort((dr.left.to_numpy(), g))
        dr, self.group = dr.iloc[o], g[o]
        c = lambda k: dr[k].to_numpy()  # noqa: E731
        self.left = c("left").astype(float)
        self.key = self.group * 1e4 + self.left
        self.start = np.searchsorted(self.group, np.arange(N_GROUPS + 1))
        self.lw = (season - c("season")) * math.log(p["season_decay"])
        self.idx, self.elapsed, self.score_t = c("idx"), c("elapsed").astype(float), c("score_t").astype(float)
        self.ends, self.keeps = c("ends_half"), c("keeps_ball")
        td = np.where(c("td_side") == "off", 1, np.where(c("td_side") == "def", -1, 0))
        # touchdown drives always carry points in the scoreboard columns; anything else is a data fault
        self.td = np.where((c("off_pts") >= 6) & (td == 1), 1, np.where((c("def_pts") >= 6) & (td == -1), -1, 0)).astype(np.int8)
        self.td_type = np.select([c("td_type") == "P", c("td_type") == "R"], [1, 2], 3) * (self.td != 0)
        self.fg = (c("fg_made") & (c("off_pts") == 3)).astype(np.int8)
        self.fga = (c("fg_dist") > 0).astype(np.int8)
        self.fg_dist = c("fg_dist")
        self.safety = ((c("cat") == "SAFETY") & (c("def_pts") == 2)).astype(np.int8)
        self.value = 7.0 * (self.td == 1) + 3.0 * self.fg - 7.0 * (self.td == -1) - 2.0 * self.safety
        # field goals have grown more common every season: follow the recent rate, not the pool's
        w, f = np.exp(self.lw), p["fg_decay"] ** (season - c("season")).astype(float)
        made = self.fg == 1
        if made.any():
            self.lw = self.lw + made * (math.log((f @ made / f.sum()) / (w @ made / w.sum())) + p["fg_add"])
        self._pat(dr)

    def _pat(self, dr):
        """P(two-point try | margin before the try, late or not) and conversion rates, all from past games."""
        t = dr[(dr.pat > 0) & (dr.td_side == "off")]
        m = np.clip(t.margin.to_numpy() + 6, -20, 20)
        late = ((t.half == 2) & (t.left - t.score_t < 900)).to_numpy()
        two = (t.pat >= 3).to_numpy()
        base = two[~late].mean() if (~late).any() else 0.05
        self.p_two = np.zeros((2, 41))
        for lt in (0, 1):
            for v in range(-20, 21):
                k = (m == v) & (late == lt)
                self.p_two[lt, v + 20] = (two[k].sum() + 4 * base) / (k.sum() + 4)
        k = ~two
        self.p_xp = ((t.pat == 1).sum() + 94) / (k.sum() + 100)
        self.p_2p = ((t.pat == 3).sum() + 48) / (two.sum() + 100)


def _cum(pool, tilt, theta):
    """Cumulative drive weights for one offense: recency x volume tilt x exp(theta * drive value)."""
    w = np.exp(pool.lw + tilt + theta * (pool.value - 2.0))
    return np.concatenate([[0.0], np.cumsum(w)])


class Matchup:
    """Weights of the two offenses in one game. tilt_home / tilt_away: per-drive log weights (volume.py), one
    array or a list of equally likely ones (game-to-game variation that a pregame mean cannot see)."""

    def __init__(self, pool, tilt_home=None, tilt_away=None):
        z = np.zeros(len(pool.left))
        self.pool = pool
        self.tilt = [[z] if t is None else t if isinstance(t, list) else [t] for t in (tilt_home, tilt_away)]
        if len(self.tilt[0]) != len(self.tilt[1]):
            raise ValueError("TILT_LEVELS")

    def cums(self, theta):
        return np.stack([_cum(self.pool, t, theta[k]) for k in (0, 1) for t in self.tilt[k]])


def simulate(match, theta, n, seed, *, season):
    """-> dict of arrays: drive ledger (sim, team, pool row, clock, cut time, points) and scores by period."""
    pool, p = match.pool, match.pool.p
    rng = np.random.default_rng(seed)
    J, cw = len(match.tilt[0]), match.cums(theta)
    lev = np.stack([rng.integers(J, size=n), rng.integers(J, size=n)])
    lev[1] = np.where(rng.random(n) < p["rho_shock"], lev[0], lev[1])      # both teams share part of the day
    pts = np.zeros((2, 5, n), int)
    score = np.zeros((2, n), int)
    receives = rng.integers(2, size=n)                       # who gets the opening kickoff
    led = {k: [] for k in ("sim", "team", "row", "half", "left", "cut", "off_pts", "def_pts", "xp", "two", "scale", "td")}
    ot = np.zeros(n, bool)

    def drive(act, half, t, off, sudden, ot_first_td_wins):
        """One drive for each active sim; returns new clock, next offense and whether overtime ended."""
        m = score[off, act] - score[1 - off, act]
        g = group_of(np.full(len(act), 2 if half == 3 else half), t, m)
        key = g * 1e4
        lo = np.searchsorted(pool.key, key + t * (1 - p["window"]) - p["window_s"], "left")
        hi = np.searchsorted(pool.key, key + t * (1 + p["window"]) + p["window_s"], "right")
        gs, ge = pool.start[g], pool.start[g + 1]
        lo, hi = np.maximum(lo, gs), np.minimum(hi, ge)
        short = np.maximum(p["min_rows"] - (hi - lo), 0)      # widen thin windows inside the group
        lo, hi = np.maximum(lo - (short + 1) // 2, gs), np.minimum(hi + (short + 1) // 2, ge)
        empty = hi <= lo
        if empty.any():                                       # group never seen before: any fourth-quarter drive
            lo[empty], hi[empty] = pool.start[0], pool.start[1]
        k = off * J + lev[off, act]
        a, b = cw[k, lo], cw[k, hi]
        target = a + rng.random(len(act)) * (b - a)
        row = _search_rows(cw, k, target, lo, hi)
        el, st = pool.elapsed[row], pool.score_t[row]
        done = pool.ends[row] | (el >= t)
        # A drive that ran out its own half is stretched to this clock; others keep real time.
        scale = np.where(pool.ends[row], t / np.maximum(pool.left[row], 1.0), 1.0)
        st, el = st * scale, np.where(done, t, np.maximum(el, 1.0))
        ok = st <= t
        td, fg, sf = pool.td[row] * ok, pool.fg[row] * ok, pool.safety[row] * ok
        op, dp = 3 * fg + 6 * (td == 1), 6 * (td == -1) + 2 * sf
        over = np.zeros(len(act), bool)
        if half == 3:
            over = (dp > 0) | ((td == 1) & ot_first_td_wins) | (sudden & (m + op > 0))
        late = (t - st < 900) & (half >= 2)
        # the scoring side's margin after its six points decides kick or two
        sm = np.where(td == 1, m + 6, np.where(td == -1, -m + 6, 0))
        go2 = rng.random(len(act)) < pool.p_two[late.astype(int), np.clip(sm, -20, 20) + 20]
        u = rng.random(len(act))
        has = (td != 0) & ~over
        two = has & go2 & (u < pool.p_2p)
        xp = has & ~go2 & (u < pool.p_xp)
        op = op + (2 * two + xp) * (td == 1)
        dp = dp + (2 * two + xp) * (td == -1)
        q = 4 if half == 3 else np.where(half == 1, 0, 2) + (t - st <= 900)
        np.add.at(pts, (off, q, act), op)
        np.add.at(pts, (1 - off, q, act), dp)
        score[off, act] += op
        score[1 - off, act] += dp
        for name, v in (("sim", act), ("team", off), ("row", row), ("half", np.full(len(act), half)), ("left", t),
                        ("cut", np.minimum(el, t) / np.where(pool.ends[row], scale, 1.0)), ("off_pts", op), ("def_pts", dp),
                        ("xp", xp * np.where(td == 1, 1, -1) * has), ("two", two * np.where(td == 1, 1, -1) * has), ("scale", scale), ("td", td)):
            led[name].append(v)
        nxt = np.where(pool.keeps[row] & ~done, off, 1 - off)
        return t - el, nxt, over

    for half, first in ((1, receives), (2, 1 - receives)):
        t, off, act = np.full(n, 1800.0), first.copy(), np.arange(n)
        for _ in range(MAX_DRIVES):
            t, off, _x = drive(act, half, t, off, None, None)
            keep = t > 0
            act, t, off = act[keep], t[keep], off[keep]
            if not len(act):
                break
    act = np.flatnonzero(score[0] == score[1])
    ot[act] = True
    if len(act):
        t, off = np.full(len(act), 600.0), rng.integers(2, size=len(act))
        poss = np.zeros(len(act), int)
        both = season >= 2025                                 # from 2025 both teams get the ball
        for _ in range(MAX_DRIVES):
            t, off, over = drive(act, 3, t, off, poss >= 1, (poss == 0) & (not both))
            settled = (poss >= 1) & (score[0, act] != score[1, act])
            keep = (t > 0) & ~over & ~settled
            poss = poss + 1
            act, t, off, poss = act[keep], t[keep], off[keep], poss[keep]
            if not len(act):
                break
    ledger = {k: np.concatenate(v) for k, v in led.items()}
    o = np.argsort(ledger["sim"], kind="stable")              # game order inside each sim is kept
    ledger = {k: v[o] for k, v in ledger.items()}
    ledger["global_row"] = pool.idx[ledger["row"]]
    ledger["fg"] = ((ledger["off_pts"] == 3) & (ledger["td"] == 0)).astype(int)
    return {"n": n, "pts": pts, "ot": ot, "ledger": ledger}


def _search_rows(cw, k, target, lo, hi):
    """searchsorted per row of cw: binary search bounded by [lo, hi)."""
    lo, hi = lo.copy(), hi.copy() - 1
    while True:
        open_ = lo < hi
        if not open_.any():
            return lo
        mid = (lo + hi) // 2
        right = cw[k, mid + 1] <= target
        lo = np.where(open_ & right, mid + 1, lo)
        hi = np.where(open_ & ~right, mid, hi)


def solve_theta(match, mu, seed, *, season, n=1500, steps=3):
    """Strength tilts whose simulated mean points match mu = (home, away)."""
    th, slope = np.zeros(2), 85.0
    mu = np.asarray(mu, float)
    for _ in range(steps):
        r = simulate(match, th, n, seed, season=season)
        err = mu - r["pts"].sum(axis=1).mean(axis=1)
        th = np.clip(th + err / slope, -0.6, 0.6)
    return th
