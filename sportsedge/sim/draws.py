"""One joint-draw contract for every sport's Monte Carlo. PAPER / 0u, research only.

A sport engine simulates a game (or a golf event) once and stores every quantity as an aligned
integer column: row i of each column comes from the same simulated game. All markets, player props
and same-game combinations are then read from that one set of draws, so a price can never disagree
with another price from the same run and correlations are never multiplied as if independent.

Column key: (subject, stat, period)
- subject: "HOME", "AWAY", or a provider-native player id. Golf events have player subjects only.
- stat:    upper-case name, e.g. POINTS, REC_YDS, REBOUNDS, PITCHER_K, STROKES, FINISH.
- period:  FG (full game as DraftKings settles it: overtime / extra innings included), REG, 1H, 2H,
           1Q-4Q, F5, 1IN, R1-R4 (golf rounds). Golf full-event stats use FG.

Prices, odds and market lines never enter this module's inputs except as the line being asked about.
Nothing here certifies a model: every output carries STATUS and zero stake.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math

import numpy as np

STATUS = "PAPER_0U_UNVALIDATED"
SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
PERIODS = ("FG", "REG", "1H", "2H", "1Q", "2Q", "3Q", "4Q", "F5", "1IN", "R1", "R2", "R3", "R4")
TEAMS = ("HOME", "AWAY")


class NoModel(ValueError):
    """The engine does not simulate this quantity. Callers must show NO_MODEL, never a guess."""


def _finite(x, name):
    if isinstance(x, bool) or not isinstance(x, (int, float, np.integer, np.floating)) or not math.isfinite(x):
        raise ValueError("INVALID_" + name)
    return float(x)


@dataclass(frozen=True)
class Leg:
    """One selection. kind: ML, SPREAD, TOTAL, TEAM_TOTAL, OU (player or team stat), AT_LEAST, AT_MOST.

    side: HOME/AWAY for ML and SPREAD, OVER/UNDER for TOTAL, TEAM_TOTAL and OU, YES/NO for AT_*.
    line: the selection's own line. A HOME -3.5 spread is side=HOME, line=-3.5.
    stat may be a tuple; the columns are summed inside each draw (PRA, rush + rec yards).
    """
    kind: str
    side: str
    line: float | None = None
    period: str = "FG"
    subject: str | None = None
    stat: str | tuple = "POINTS"


_SIDES = {"ML": TEAMS, "SPREAD": TEAMS, "TOTAL": ("OVER", "UNDER"), "TEAM_TOTAL": ("OVER", "UNDER"),
          "OU": ("OVER", "UNDER"), "AT_LEAST": ("YES", "NO"), "AT_MOST": ("YES", "NO")}


class JointDraws:
    def __init__(self, *, sport, event_id, n, seed, model_version, asof_utc, inputs_sha256):
        if sport not in SPORTS or not str(event_id).strip():
            raise ValueError("INVALID_EVENT")
        if type(n) is not int or n < 1 or type(seed) is not int:
            raise ValueError("INVALID_SIM_CONTROL")
        if not str(model_version).strip() or not str(asof_utc).strip():
            raise ValueError("MODEL_PROVENANCE_REQUIRED")
        if len(str(inputs_sha256)) != 64 or any(c not in "0123456789abcdef" for c in str(inputs_sha256)):
            raise ValueError("INPUTS_SHA256_REQUIRED")
        self.sport, self.event_id, self.n, self.seed = sport, str(event_id), n, seed
        self.model_version, self.asof_utc, self.inputs_sha256 = model_version, str(asof_utc), inputs_sha256
        self._cols = {}

    # -- columns ---------------------------------------------------------------------------------
    def add(self, subject, stat, values, period="FG"):
        """Store one aligned integer column. Re-adding a key is refused: one source per quantity."""
        key = (str(subject), str(stat), period)
        if not key[0].strip() or key[1] != key[1].upper() or period not in PERIODS:
            raise ValueError("INVALID_COLUMN_KEY")
        if key in self._cols:
            raise ValueError("DUPLICATE_COLUMN:" + "|".join(key))
        a = np.asarray(values)
        if a.shape != (self.n,):
            raise ValueError("DRAW_ALIGNMENT")
        if a.dtype.kind not in "iub":
            if a.dtype.kind != "f" or not np.isfinite(a).all() or (a != np.rint(a)).any():
                raise ValueError("NON_INTEGER_DRAWS")
        a = a.astype(np.int64)
        a.setflags(write=False)
        self._cols[key] = a
        return self

    def has(self, subject, stat, period="FG"):
        return (str(subject), stat, period) in self._cols

    def keys(self):
        return sorted(self._cols)

    def col(self, subject, stat, period="FG"):
        stats = stat if isinstance(stat, tuple) else (stat,)
        out = 0
        for s in stats:
            key = (str(subject), s, period)
            if key not in self._cols:
                raise NoModel("NO_MODEL:" + "|".join(key))
            out = out + self._cols[key]
        return out

    def digest(self):
        """Hash of every column: two runs with the same inputs and seed must match exactly."""
        h = hashlib.sha256(json.dumps([self.sport, self.event_id, self.n, self.seed, self.model_version,
                                       self.inputs_sha256]).encode())
        for k in self.keys():
            h.update(json.dumps(k).encode())
            h.update(self._cols[k].astype("<i8").tobytes())
        return h.hexdigest()

    def reconcile(self, total_key, part_keys):
        """Fail unless parts sum to the total in every draw. Keys are (subject, stat[, period])."""
        total = self.col(*total_key)
        parts = sum(self.col(*k) for k in part_keys)
        bad = int((total != parts).sum())
        if bad:
            raise ValueError(f"DRAWS_DO_NOT_RECONCILE:{'|'.join(map(str, total_key))}:{bad}")
        return True

    # -- pricing ---------------------------------------------------------------------------------
    def grade(self, leg):
        """Per-draw result of one leg: +1 win, 0 push, -1 loss."""
        if not isinstance(leg, Leg) or leg.kind not in _SIDES or leg.side not in _SIDES[leg.kind]:
            raise ValueError("INVALID_LEG")
        if leg.period not in PERIODS:
            raise ValueError("INVALID_PERIOD")
        if leg.kind in ("ML", "SPREAD"):
            if leg.subject is not None or (leg.kind == "ML" and leg.line is not None):
                raise ValueError("INVALID_LEG")
            other = "AWAY" if leg.side == "HOME" else "HOME"
            d = self.col(leg.side, leg.stat, leg.period) - self.col(other, leg.stat, leg.period)
            return np.sign(d + (0.0 if leg.kind == "ML" else _finite(leg.line, "LINE"))).astype(np.int8)
        line = _finite(leg.line, "LINE")
        if leg.kind == "TOTAL":
            if leg.subject is not None:
                raise ValueError("INVALID_LEG")
            v = self.col("HOME", leg.stat, leg.period) + self.col("AWAY", leg.stat, leg.period)
        else:
            if leg.subject is None or (leg.kind == "TEAM_TOTAL" and leg.subject not in TEAMS):
                raise ValueError("LEG_SUBJECT_REQUIRED")
            v = self.col(leg.subject, leg.stat, leg.period)
        if leg.kind in ("AT_LEAST", "AT_MOST"):
            hit = v >= line if leg.kind == "AT_LEAST" else v <= line
            return np.where(hit == (leg.side == "YES"), 1, -1).astype(np.int8)
        return (np.sign(v - line) * (1 if leg.side == "OVER" else -1)).astype(np.int8)

    def price(self, leg):
        g = self.grade(leg)
        w, p = float((g > 0).mean()), float((g == 0).mean())
        cond = w / (1 - p) if p < 1 else None
        se = math.sqrt(cond * (1 - cond) / (self.n * (1 - p))) if cond is not None else None
        return {"status": STATUS, "stake_u": 0, "p_win": w, "p_push": p, "p_loss": 1 - w - p,
                "p_win_no_push": cond, "mc_se": se, "n": self.n,
                "fair_american": fair_american(cond), "draws_sha256": self.digest()}

    def joint(self, legs):
        """All-legs-win probability from the shared draws, beside the (wrong) independence product.

        A draw in which any leg pushes is reported as p_any_push and is not counted as a win:
        the book's push rule for the combination must be applied by the caller.
        """
        legs = tuple(legs)
        if len(legs) < 2 or len(set(legs)) != len(legs):
            raise ValueError("INVALID_LEGS")
        g = np.stack([self.grade(x) for x in legs])
        win = (g > 0).all(axis=0)
        p = float(win.mean())
        return {"status": STATUS, "stake_u": 0, "n": self.n, "p_all_win": p,
                "p_any_push": float((g == 0).any(axis=0).mean()),
                "p_independent": float(np.prod((g > 0).mean(axis=1))),
                "mc_se": math.sqrt(p * (1 - p) / self.n), "fair_american": fair_american(p)}

    def correlation(self, keys):
        """Pearson correlation matrix of columns; NaN where a column is constant."""
        m = np.stack([self.col(*k) for k in keys]).astype(float)
        s = m.std(axis=1)
        c = ((m - m.mean(axis=1, keepdims=True)) @ (m - m.mean(axis=1, keepdims=True)).T) / self.n
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(np.outer(s, s) > 0, c / np.outer(s, s), np.nan)


def fair_american(p):
    if p is None or not 0 < p < 1:
        return None
    return round(-100 * p / (1 - p) if p >= .5 else 100 * (1 - p) / p)
