"""NP2: prop-eligible over/under distribution on top of locked P1 means (pre-registered). PAPER / 0u / NON_COUNTED."""
import math

ELIG = {"receiving_yards": ("targets", 3.0), "receptions": ("targets", 3.0),
        "rushing_yards": ("carries", 5.0), "passing_yards": ("attempts", 20.0)}


def eligible(pos, proj, stat):
    """Pre-game eligibility from P1's projected usage only. proj: P1 projection dict."""
    if proj.get("n_games", 0) < 3:
        return False
    opp, thr = ELIG[stat]
    if stat == "passing_yards" and pos != "QB":
        return False
    return proj.get(opp, 0.0) >= thr


def pseudo_line(mean):
    if not math.isfinite(mean) or mean < 0:
        raise ValueError("MEAN")
    return math.floor(mean) + 0.5


def mean_p_gap(ps, ys):
    if not ps or len(ps) != len(ys):
        raise ValueError("EMPTY")
    return sum(ps) / len(ps) - sum(ys) / len(ys)
