"""Point-in-time plate-appearance outcome rates. PAPER / 0u, research only.

p(outcome) is proportional to league(outcome | bat side, throwing hand) times one odds-ratio factor per
family: batter, pitcher, their platoon splits, park, catcher, umpire, fielding team, order slot, home side
and starter time-through-order / reliever role. Every factor is (observed + M L) / (expected + M L) over
earlier days only, where "expected" already holds every other factor of that plate appearance. M is a
prior size in plate appearances per outcome; old days fade with a time constant in days.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .etl import AO, BB, CLASSES, D2, GO, HBP, HR, K, NO_PA, S1, T3

C = len(CLASSES)
ALL = np.ones(C, bool)
OFF = 1e9


def _mask(*cls):
    m = np.zeros(C, bool)
    m[list(cls)] = True
    return m


# prior sizes in plate appearances, class order K BB HBP 1B 2B 3B HR GO AO
DEFAULT = {
    "bat": dict(M=[60, 110, 300, 500, 900, 1200, 170, 140, 170], tau=700),
    "pit": dict(M=[80, 180, 500, 2500, 4000, 9000, 900, 110, 150], tau=500),
    "bat_split": dict(M=[900, 1200, OFF, 3000, 4000, OFF, 1500, 1200, 1200], tau=1500),
    "pit_split": dict(M=[900, 1200, OFF, 5000, OFF, OFF, 3000, 900, 900], tau=1500),
    "park": dict(M=[4000, 9000, OFF, 6000, 3000, 2500, 2500, 9000, 9000], tau=900),
    "ump": dict(M=[3000, 3000, OFF, OFF, OFF, OFF, OFF, OFF, OFF], tau=900),
    "cat": dict(M=[4000, 4000, OFF, OFF, OFF, OFF, OFF, OFF, OFF], tau=600),
    "defence": dict(M=[OFF, OFF, OFF, 6000, 9000, OFF, OFF, 6000, 6000], tau=300),
    "slot": dict(M=[2000] * 9, tau=900),
    "home": dict(M=[3000] * 9, tau=2000),
    "role": dict(M=[2000] * 9, tau=900),
}
LEAGUE_TAU = 40.0            # days of play
ROLE_RP = 3


@dataclass
class Family:
    n: int
    M: np.ndarray
    tau: float
    O: np.ndarray = field(init=False)
    E: np.ndarray = field(init=False)

    def __post_init__(self):
        self.M = np.asarray(self.M, float)
        self.O = np.zeros((self.n, C))
        self.E = np.zeros((self.n, C))
        self.on = self.M < OFF

    def factor(self, ids, league):
        m = self.M * league
        f = (self.O[ids] + m) / (self.E[ids] + m)
        return np.where(self.on, f, 1.0)

    def fade(self, days):
        w = np.exp(-days / self.tau)
        self.O *= w
        self.E *= w


class Rates:
    """Sequential engine. `ids` maps family -> integer id array for a block of plate appearances."""

    def __init__(self, sizes, config=None, league0=None, league_tau=LEAGUE_TAU):
        cfg = {**DEFAULT, **(config or {})}
        self.fam = {k: Family(n, cfg[k]["M"], cfg[k]["tau"]) for k, n in sizes.items() if cfg.get(k)}
        self.league_tau = league_tau
        base = np.asarray(league0 if league0 is not None else
                          [.225, .083, .0117, .141, .043, .0037, .031, .221, .2406], float)
        self.LO = np.tile(base / base.sum(), (4, 1)) * 4000.0      # by hand = 2*(bat L) + (throws L)
        self.day = None

    def league(self):
        return self.LO / self.LO.sum(1, keepdims=True)

    def advance(self, day):
        """Fade to `day` (ordinal). League counts fade with days elapsed, at most 5 at a time (winter)."""
        if self.day is not None:
            d = day - self.day
            if d < 0:
                raise ValueError("DAYS_MUST_NOT_GO_BACK")
            for f in self.fam.values():
                f.fade(d)
            self.LO *= np.exp(-min(d, 5) / self.league_tau)
        self.day = day

    def predict(self, hand, ids, parts=False):
        L = self.league()[hand]
        fs = {k: f.factor(ids[k], L) for k, f in self.fam.items() if k in ids}
        p = L.copy()
        for v in fs.values():
            p = p * v
        out = p / p.sum(1, keepdims=True)
        return (out, p, fs) if parts else out

    def update(self, hand, ids, y):
        """y: (rows, 9) observed outcomes."""
        _, raw, fs = self.predict(hand, ids, parts=True)
        for k, v in fs.items():
            e = raw / v
            e /= e.sum(1, keepdims=True)
            _add(self.fam[k].O, ids[k], y)
            _add(self.fam[k].E, ids[k], e)
        _add(self.LO, hand, y)


def _add(a, ids, v):
    for c in range(v.shape[1]):
        a[:, c] += np.bincount(ids, weights=v[:, c], minlength=len(a))


def onehot(cls):
    y = np.zeros((len(cls), C))
    y[np.arange(len(cls)), cls] = 1
    return y


def role_of(is_sp, bf_before):
    """0-2: starter first, second, third-or-later time through; 3: reliever."""
    return np.where(is_sp, np.minimum(np.asarray(bf_before) // 9, 2), ROLE_RP)


def log_loss(p, cls):
    return -np.log(np.maximum(p[np.arange(len(cls)), cls], 1e-9))
