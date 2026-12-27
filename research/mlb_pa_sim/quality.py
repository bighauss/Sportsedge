"""Trailing Statcast features and the residual model that adds them to the outcome rates. PAPER / 0u.

p'(outcome) is proportional to p(outcome) x exp(B[outcome] . z): p comes from rates.py and already knows each
player's shrunk results, so a feature earns weight only for what the results do not yet show. z is built from
pitches thrown on earlier days, shrunk to the league, and faded. B is a ridge multinomial fitted on seasons
before the one predicted.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from .pitches import NG

FAST, SLOW = 20.0, 450.0
# name: (family, who, numerator, denominator, prior size, scale)
SPEC = {
    "p_xba": ("CONTACT", "pit", "xba", "bip", 200, .03), "p_xslg": ("CONTACT", "pit", "xslg", "bip", 200, .08),
    "p_hard": ("CONTACT", "pit", "hard", "bip", 150, .05), "p_barrel": ("CONTACT", "pit", "barrel", "bip", 300, .02),
    "p_fly": ("CONTACT", "pit", "fly", "bip", 80, .06),
    "p_velo": ("VELOCITY", "pit", "fb_velo", "fb", 60, 2.5),
    "p_stuff_whiff": ("PITCH_QUALITY", "pit", "stuff_whiff", "n", 150, .02),
    "p_stuff_rv": ("PITCH_QUALITY", "pit", "stuff_rv", "n", 150, .005),
    "p_loc_rv": ("LOCATION", "pit", "loc_rv", "n", 400, .005), "p_loc_ball": ("LOCATION", "pit", "loc_ball", "n", 400, .03),
    "p_loc_whiff": ("LOCATION", "pit", "loc_whiff", "n", 400, .005),
    "p_whiff": ("WHIFF", "pit", "whiff", "n", 250, .02), "p_called": ("WHIFF", "pit", "called", "n", 400, .02),
    "p_chase": ("WHIFF", "pit", "chase", "out_zone", 250, .03),
    "b_xba": ("CONTACT", "bat", "xba", "bip", 150, .03), "b_xslg": ("CONTACT", "bat", "xslg", "bip", 120, .1),
    "b_hard": ("CONTACT", "bat", "hard", "bip", 80, .08), "b_barrel": ("CONTACT", "bat", "barrel", "bip", 150, .03),
    "b_fly": ("CONTACT", "bat", "fly", "bip", 80, .07),
    "b_whiff": ("WHIFF", "bat", "whiff", "swing", 120, .05), "b_chase": ("WHIFF", "bat", "chase", "out_zone", 150, .05),
    "b_swing": ("WHIFF", "bat", "swing", "n", 250, .04),
}
EXTRA = {"p_velo_trend": "VELOCITY", "mix_whiff": "PITCH_MIX", "mix_xwoba": "PITCH_MIX"}
NAMES = tuple(SPEC) + tuple(EXTRA)
FAMILY = {**{k: v[0] for k, v in SPEC.items()}, **EXTRA}
# Left out: our own pitch-quality score added nothing once velocity, whiffs and contact were in (RESULTS.md).
DROPPED = ("PITCH_QUALITY",)
USED = [i for i, n in enumerate(NAMES) if FAMILY[n] not in DROPPED]


def load_daily(data, seasons, coder):
    """{'pit'|'bat': (day -> (player rows, sums), column index)} from pitches.py output."""
    out = {}
    for w in ("pit", "bat"):
        d = pd.concat([pd.read_parquet(os.path.join(data, "derived", f"pitch_{w}_{y}.parquet")) for y in seasons])
        cols = [c for c in d if c not in ("day", "player")]
        d = d.assign(player=coder.of(d.player)).sort_values("day", kind="stable")
        v, p, day = d[cols].to_numpy(float), d.player.to_numpy(), d.day.to_numpy().astype(int)
        u, at = np.unique(day, return_index=True)
        out[w] = ({int(k): (p[a:b], v[a:b]) for k, a, b in zip(u, at, np.r_[at[1:], len(day)])},
                  {c: i for i, c in enumerate(cols)})
    return out


class Quality:
    """Faded sums per player. update(day) adds one finished day; z() reads the state for later games."""

    def __init__(self, daily, n):
        self.daily, self.last = daily, None
        self.S = {(w, t): np.zeros((n, len(daily[w][1]))) for w in ("pit", "bat") for t in (FAST, SLOW)}
        self.days = sorted(set(daily["pit"][0]) | set(daily["bat"][0]))
        self.next = 0
        self._z = None

    def to(self, day):
        """Take in every day of play strictly before `day`."""
        while self.next < len(self.days) and self.days[self.next] < day:
            d = self.days[self.next]
            for (w, t), s in self.S.items():
                if self.last is not None:
                    s *= np.exp(-(d - self.last) / t)
                if d in self.daily[w][0]:
                    p, v = self.daily[w][0][d]
                    s[p] += v
            self.last, self._z = d, None
            self.next += 1
        return self

    def _rate(self, w, t, num, den, k, base=None):
        s, ix = self.S[w, t], self.daily[w][1]
        n, d = s[:, ix[num]], s[:, ix[den]]
        m = n.sum() / max(d.sum(), 1e-9) if base is None else base
        return (n + k * m) / (d + k), m

    def _build(self):
        cols = {}
        for name, (_, w, num, den, k, sc) in SPEC.items():
            r, m = self._rate(w, SLOW, num, den, k)
            cols[name] = (r - m) / sc
        long, _ = self._rate("pit", SLOW, "fb_velo", "fb", 60)
        cols["p_velo_trend"] = (self._rate("pit", FAST, "fb_velo", "fb", 60, long)[0] - long) / .8
        ix, s = self.daily["pit"][1], self.S["pit", SLOW]
        use = s[:, [ix[f"n{g}"] for g in range(NG)]]
        lg = use.sum(0) / max(use.sum(), 1)
        self.use = (use + 100 * lg) / (use.sum(1, keepdims=True) + 100)
        dev = {}
        for key, num, den, k, sc in (("mix_whiff", "whiff", "swing", 60, .02), ("mix_xwoba", "xwoba", "bip", 100, .01)):
            r = np.stack([self._rate("bat", SLOW, f"{num}{g}", f"{den}{g}", k) [0] - self._rate(
                "bat", SLOW, f"{num}{g}", f"{den}{g}", k)[1] for g in range(NG)], 1)
            dev[key] = (r - (r @ lg)[:, None]) / sc            # better or worse than usual against each pitch
        self._z = cols, dev

    def z(self, bat, pit):
        if self._z is None:
            self._build()
        cols, dev = self._z
        out = [cols[k][pit if SPEC.get(k, ("", "pit"))[1] == "pit" else bat] for k in tuple(SPEC) + ("p_velo_trend",)]
        out += [(self.use[pit] * dev[k][bat]).sum(-1) for k in ("mix_whiff", "mix_xwoba")]
        return np.clip(np.stack(out, -1), -5, 5)


def softmax(a):
    e = np.exp(a - a.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def fit(logp, Z, cls, ridge, iters=8):
    """Ridge multinomial with offset logp. Returns B (classes, features + 1); the last column is a constant."""
    X = np.c_[Z, np.ones(len(Z))].astype(np.float32)
    n, F = X.shape
    C = logp.shape[1]
    B = np.zeros((C, F))
    Y = np.zeros((n, C), np.float32)
    Y[np.arange(n), cls] = 1
    for _ in range(iters):
        p = softmax(logp + X @ B.T.astype(np.float32))
        g = ((Y - p).T @ X).astype(float) - ridge * B
        H = np.zeros((C, F, C, F))
        for a in range(C):
            for b in range(a, C):
                w = p[:, a] * ((a == b) - p[:, b])
                H[a, :, b] = H[b, :, a] = (X * w[:, None]).T @ X
        H = H.reshape(C * F, C * F) + ridge * np.eye(C * F)
        step = np.linalg.solve(H, g.ravel()).reshape(C, F)
        B += step
        if np.abs(step).max() < 1e-5:
            break
    return B


def apply(p, Z, B, cols=USED):
    """Probabilities after the residual model. cols: feature positions the coefficients were fitted on."""
    Z = Z[..., cols]
    return softmax(np.log(np.maximum(p, 1e-9)) + Z @ B[:, :-1].T + B[:, -1])
