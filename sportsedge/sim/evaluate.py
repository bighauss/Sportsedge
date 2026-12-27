"""Shared out-of-sample scoring for every sport and market. PAPER / 0u, research only.

Two things only, so each sport reports the same numbers the same way:
- `score_numeric`: MAE and bias of a projection, optionally beside DraftKings' line on the same rows.
- `score_binary`: Brier, log loss, calibration buckets and flat-stake return, optionally beside the
  DraftKings no-vig probability on the same rows.
Differences are model minus benchmark (negative = model better) with a whole-block bootstrap, so
several rows from one game (or one week) are never counted as independent evidence.
"""
from __future__ import annotations

import math

from research.shared_bootstrap import mean_difference

EPS = 1e-6


def _group(rows, block, values):
    out = {}
    for r, v in zip(rows, values):
        out.setdefault(r[block], []).append(v)
    return out


def _ll(p, y):
    p = min(max(p, EPS), 1 - EPS)
    return -math.log(p if y else 1 - p)


def score_numeric(rows, *, block, reps=2000, seed=7):
    """rows: dicts with pred, actual, optional dk (DraftKings line), and the block key."""
    rows = [r for r in rows if r.get("actual") is not None and r.get("pred") is not None]
    if not rows:
        return {"n": 0, "state": "NO_DATA"}
    out = {"n": len(rows), "mae": _mean(abs(r["pred"] - r["actual"]) for r in rows),
           "bias": _mean(r["pred"] - r["actual"] for r in rows)}
    dk = [r for r in rows if r.get("dk") is not None]
    if dk:
        d = [abs(r["pred"] - r["actual"]) - abs(r["dk"] - r["actual"]) for r in dk]
        out["vs_dk"] = {"n": len(dk), "mae_model": _mean(abs(r["pred"] - r["actual"]) for r in dk),
                        "mae_dk": _mean(abs(r["dk"] - r["actual"]) for r in dk),
                        "diff": mean_difference(_group(dk, block, d), reps=reps, seed=seed, block_unit=block)}
    return out


def score_binary(rows, *, block, reps=2000, seed=7, edges=tuple(i / 10 for i in range(11))):
    """rows: dicts with p (model P(win) given no push), won (bool), the block key, and optionally
    p_dk (no-vig) and dec (decimal price taken). Pushes and voids must already be excluded."""
    if not rows:
        return {"n": 0, "state": "NO_DATA"}
    if any(not (0 <= r["p"] <= 1) or r["won"] not in (True, False) for r in rows):
        raise ValueError("INVALID_ROW")
    out = {"n": len(rows), "brier": _mean((r["p"] - r["won"]) ** 2 for r in rows),
           "log_loss": _mean(_ll(r["p"], r["won"]) for r in rows), "calibration": []}
    for lo, hi in zip(edges, edges[1:]):
        b = [r for r in rows if lo <= r["p"] < hi or (hi == edges[-1] and r["p"] == hi)]
        if b:
            out["calibration"].append({"lo": lo, "hi": hi, "n": len(b), "pred": _mean(r["p"] for r in b),
                                       "obs": _mean(r["won"] for r in b)})
    dk = [r for r in rows if r.get("p_dk") is not None]
    if dk:
        out["vs_dk"] = {"n": len(dk), "log_loss_model": _mean(_ll(r["p"], r["won"]) for r in dk),
                        "log_loss_dk": _mean(_ll(r["p_dk"], r["won"]) for r in dk),
                        "brier_model": _mean((r["p"] - r["won"]) ** 2 for r in dk),
                        "brier_dk": _mean((r["p_dk"] - r["won"]) ** 2 for r in dk),
                        "log_loss_diff": mean_difference(_group(dk, block, [
                            _ll(r["p"], r["won"]) - _ll(r["p_dk"], r["won"]) for r in dk]),
                            reps=reps, seed=seed, block_unit=block)}
    bets = [r for r in rows if r.get("dec") and r["p"] * r["dec"] > 1]
    if bets:
        out["flat_stake"] = {"n": len(bets), "roi": mean_difference(_group(bets, block, [
            r["dec"] - 1 if r["won"] else -1.0 for r in bets]), reps=reps, seed=seed, block_unit=block)}
    return out


def holm(pvalues):
    """Holm step-down adjusted p-values, in the input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adj, run = [0.0] * len(pvalues), 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (len(pvalues) - k) * pvalues[i]))
        adj[i] = run
    return adj


def _mean(xs):
    xs = [float(x) for x in xs]
    return sum(xs) / len(xs)


def benjamini_hochberg(pvalues, *, dependent=False):
    """False-discovery-rate adjusted p-values, input order. dependent=True is Benjamini-Yekutieli,
    which holds under any dependence. Use holm for a decision; FDR is for screening many markets."""
    m = len(pvalues)
    c = sum(1 / i for i in range(1, m + 1)) if dependent else 1.0
    adj, run = [0.0] * m, 1.0
    for rank, i in sorted(enumerate(sorted(range(m), key=lambda i: pvalues[i]), 1), reverse=True):
        run = min(run, pvalues[i] * m * c / rank)
        adj[i] = run
    return adj


def ablate(rows, groups, predict, *, block, target="won", reps=2000, seed=7):
    """What each feature group is worth out of sample.

    groups: {name: [features]}. predict(rows, features) returns one out-of-sample prediction per row
    (the caller owns the walk-forward split) or None where it has none. target "won" scores log loss
    on a bool, any other name scores absolute error. change > 0 means removing the group hurts.
    """
    features = [f for g in groups.values() for f in g]
    if len(set(features)) != len(features):
        raise ValueError("FEATURE_IN_TWO_GROUPS")

    def loss(p, r):
        if p is None:
            return None
        return _ll(p, r["won"]) if target == "won" else abs(p - r[target])

    def run(cols):
        out = list(predict(rows, cols))
        if len(out) != len(rows):
            raise ValueError("PREDICTIONS_NOT_ALIGNED")
        return [loss(p, r) for p, r in zip(out, rows)]
    base, res = run(features), []
    for name, cols in groups.items():
        cut = run([f for f in features if f not in cols])
        both = [(r, c - b) for r, b, c in zip(rows, base, cut) if b is not None and c is not None]
        if not both:
            raise ValueError("NO_SCORED_ROWS")
        res.append({"group": name, "n": len(both), "change": mean_difference(
            _group([r for r, _ in both], block, [d for _, d in both]), reps=reps, seed=seed, block_unit=block)})
    scored = [b for b in base if b is not None]
    return {"metric": "log_loss" if target == "won" else "mae", "full": _mean(scored), "n": len(scored),
            "groups": sorted(res, key=lambda g: -g["change"]["mean"])}
