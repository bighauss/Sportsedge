"""Shared, dependency-light evaluation helpers for proj_challengers (PAPER / 0u / NON_COUNTED).

Spent-holdout guard, American odds, no-vig, grading with pushes, Brier/log loss, calibration, day-block bootstrap.
"""
import math
import json
import sys
from research.shared_bootstrap import block_bootstrap, MIN_BLOCKS
from datetime import date

SPENT_HOLDOUTS = {"CBB": (date(2026, 11, 10), date(2026, 12, 1))}


class SpentHoldoutError(RuntimeError):
    pass


def guard_spent(sport, days):
    """Raise if any date falls in the sport's spent holdout window (inclusive)."""
    win = SPENT_HOLDOUTS.get(sport)
    if not win:
        return 0
    bad = [d for d in days if win[0] <= d <= win[1]]
    if bad:
        raise SpentHoldoutError(f"{sport}: {len(bad)} rows inside spent holdout {win[0]}..{win[1]}")
    return 0


def american_to_decimal(a):
    if a is None or isinstance(a, bool):
        raise ValueError("PRICE_MISSING")
    a = float(a)
    if not math.isfinite(a) or -100 < a < 100:
        raise ValueError("PRICE_INVALID")
    return 1 + (a / 100.0 if a > 0 else 100.0 / -a)


def novig_pair(a1, a2):
    """Multiplicative no-vig probabilities for a two-way market."""
    q1, q2 = 1 / american_to_decimal(a1), 1 / american_to_decimal(a2)
    s = q1 + q2
    return q1 / s, q2 / s


def grade_cover(signed_result):
    """signed_result > 0 win, == 0 push, < 0 loss (already oriented to the bet side)."""
    if signed_result > 0:
        return "W"
    if signed_result < 0:
        return "L"
    return "P"


def profit(res, american):
    if res == "W":
        return american_to_decimal(american) - 1
    if res == "L":
        return -1.0
    if res == "P":
        return 0.0
    raise ValueError("RESULT_UNKNOWN")


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def clip(p, eps=1e-6):
    return min(1 - eps, max(eps, p))


def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def logloss(ps, ys):
    return -sum(y * math.log(clip(p)) + (1 - y) * math.log(clip(1 - p)) for p, y in zip(ps, ys)) / len(ps)


def calibration(ps, ys, bins=10):
    """Equal-count bins -> list of (mean_p, mean_y, n) plus OLS slope/intercept of y on p."""
    pairs = sorted(zip(ps, ys))
    n = len(pairs)
    out = []
    for b in range(bins):
        chunk = pairs[b * n // bins:(b + 1) * n // bins]
        if chunk:
            out.append((sum(p for p, _ in chunk) / len(chunk), sum(y for _, y in chunk) / len(chunk), len(chunk)))
    mp = sum(ps) / n
    my = sum(ys) / n
    vp = sum((p - mp) ** 2 for p in ps)
    slope = sum((p - mp) * (y - my) for p, y in zip(ps, ys)) / vp if vp > 0 else float("nan")
    return {"bins": out, "slope": slope, "intercept": my - slope * mp if vp > 0 else float("nan")}


def day_block_bootstrap(by_day, stat, reps=2000, seed=20261203, min_blocks=5,
                        *, block_unit="day", report=None):
    """Legacy tuple API, delegated to the canonical block-resampling engine.

    Never permit fewer than five blocks, even with a caller override.
    Always print provenance; optionally attach it to the caller's report.
    """
    if type(min_blocks) is not int or min_blocks < MIN_BLOCKS:
        raise ValueError("TOO_FEW_BLOCKS_MINIMUM_FIVE")
    result = block_bootstrap(by_day, lambda sample: stat([x for block in sample for x in block]),
                             reps=reps, seed=seed, block_unit=block_unit)
    if result["blocks"] < min_blocks:
        result["ci95"] = None
        result["state"] = "INSUFFICIENT_BLOCKS"
    if report is not None:
        report.update(result)
    print(json.dumps({"bootstrap": result}), file=sys.stderr)
    if result["ci95"] is None:
        raise ValueError("TOO_FEW_BLOCKS")
    return result["mean"], *result["ci95"]
