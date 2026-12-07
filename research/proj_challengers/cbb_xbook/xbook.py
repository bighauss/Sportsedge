"""XB1: CBB cross-book consensus vs DraftKings (pre-registered in PREREGISTRATION.md). PAPER / 0u / NON_COUNTED.

Pure functions (unit-tested) + a local runner. Data are read from local, uncommitted files only.
CONSENSUS is the median of non-DraftKings books in the same snapshot and is never labelled DraftKings.
"""
import re
import statistics

from research.proj_challengers.common import evalkit as ek

T_PRIMARY = {("spread", "fg"): 1.0, ("total", "fg"): 1.0, ("spread", "h1"): 0.5, ("total", "h1"): 0.5}
SD = {("spread", "fg"): 11.0, ("total", "fg"): 16.0, ("spread", "h1"): 9.0, ("total", "h1"): 10.0}
MIN_BOOKS = 3


def consensus(lines, min_books=MIN_BOOKS):
    """Median of other books' lines; None if fewer than min_books finite lines."""
    vals = [float(x) for x in lines if x is not None and x == x]
    if len(vals) < min_books:
        return None
    return statistics.median(vals)


def signal(market, dk_line, cons, t):
    """Return the side to back at DK ('home'/'away'/'over'/'under') or None.
    spread lines are HOME spreads (home -5.5 == -5.5); totals are the total."""
    if dk_line is None or cons is None:
        return None
    dev = cons - dk_line
    if abs(dev) + 1e-9 < t:
        return None
    if market == "spread":
        return "home" if dev < 0 else "away"
    if market == "total":
        return "over" if dev > 0 else "under"
    raise ValueError("MARKET")


def signed_result(market, side, dk_line, home_pts, away_pts):
    """Result oriented to the backed side at DK's line (>0 win, 0 push, <0 loss)."""
    if market == "spread":
        r = (home_pts - away_pts) + dk_line
        return r if side == "home" else -r
    tot = home_pts + away_pts
    return tot - dk_line if side == "over" else dk_line - tot


def p_side(market, period, side, dk_line, cons):
    """Consensus-implied probability the backed side wins at DK's line (Normal, pre-registered sd)."""
    sd = SD[(market, period)]
    if market == "spread":
        mu = -cons  # expected home margin
        p_home = 1 - ek.norm_cdf((-dk_line - mu) / sd)
        return p_home if side == "home" else 1 - p_home
    p_over = 1 - ek.norm_cdf((dk_line - cons) / sd)
    return p_over if side == "over" else 1 - p_over


_VAL = re.compile(r"'value':\s*(-?[0-9]+(?:\.[0-9]+)?)")


def first_period(linescores):
    """First-period points from hoopR linescores (list of dicts OR its string repr). None if absent/invalid."""
    if linescores is None:
        return None
    if isinstance(linescores, str):
        m = _VAL.findall(linescores)
        return float(m[0]) if m else None
    try:
        v = linescores[0]["value"]
        return float(v) if v is not None and float(v) == float(v) else None
    except (IndexError, KeyError, TypeError, ValueError):
        return None
