"""What another book's price would be at DraftKings' line. Full-game NFL and FBS spreads and totals only. PAPER / 0u.

A half point is worth more at 3 or 7 than at 5. research/line_move/line_move.json holds how often real games land on each margin and total, so a
price at +7 can be read at +6.5. Tested on later seasons, lines moved up to 3 points: within about 2 standard errors of what happened.
"""
import json, math, os
from functools import lru_cache

import numpy as np

MAX_MOVE = 3.0
_P = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", "line_move", "line_move.json"), encoding="utf-8"))


@lru_cache(maxsize=None)
def _grid(sport, market):
    t = _P[sport][market]; k = np.arange(t["first"], t["first"] + len(t["weight"])); sd = t["spread_of_results"]
    mu = np.arange(-45, 45.01, .05) if market == "spread" else np.arange(25, 85.01, .05)
    cdf = np.vectorize(lambda z: .5 * math.erfc(-z / math.sqrt(2)))
    edge = cdf((np.append(k, k[-1] + 1)[None] - .5 - mu[:, None]) / sd); p = np.clip(np.diff(edge, axis=1), 1e-12, 1) * np.array(t["weight"])
    return k, p / p.sum(1, keepdims=True)


def known(sport, market):
    return sport in _P and market in ("spread", "total")


def moved(sport, market, side, line, chance, new):
    """The chance, ties left out, that `side` wins at `new`, given its chance at `line`. `side`: "over", "under", or a team (spread)."""
    k, p = _grid(sport, market)
    if market == "spread":                              # a team at -3 wins when its margin is above 3
        line, new = -line, -new
    up = side != "under"; above = lambda x: p[:, k > x].sum(1) if up else p[:, k < x].sum(1)  # noqa: E731
    below = lambda x: p[:, k < x].sum(1) if up else p[:, k > x].sum(1)  # noqa: E731
    w = above(line); i = int(np.argmin(abs(w / (w + below(line)) - chance)))
    a, b = above(new)[i], below(new)[i]
    return float(a / (a + b))
