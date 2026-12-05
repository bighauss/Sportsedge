#!/usr/bin/env python3
"""Frozen empirical-ratio pricer for NFL player props (PAPER research only).

Follows #571: the right-skewed outcome Y around a pre-game forecast f is modelled with
the TRAIN-season distribution of R = Y / f, binned by forecast size. Compared with
``fit_nfl_prop_variance.p_over_ratio``, this pricer adds three things:

* a frozen, serialisable table (quantiles per stat x bin) so pricing does not need the
  raw training data, and so the table can be pinned by SHA-256;
* full coverage: a forecast outside every fitted bin is priced from the nearest fitted
  bin and flagged ``EXTRAPOLATED_BIN``. It is never silently dropped (the #571 scorer
  drops it, which biases coverage);
* push handling for whole-number lines: returns P(over), P(push), P(under), using a
  continuity correction on the ratio grid. Half-point lines have P(push) = 0.

NFL only. Never apply this table to CFB; CFB must be fitted on CFB player data.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import sys
from collections import defaultdict

SCHEMA = "sportsedge-nfl-prop-empirical-ratio-v2"
EDGES = (0, 10, 25, 50, 100, 200, 1e9)
# Per-stat forecast bins. Yardage edges are unchanged from v1. Receptions forecasts are
# counts (train 2018-22 range 0.35-13, median ~3.9): under the yardage edges they all fell
# in one bin [0, 10), so the ratio distribution ignored forecast size. These edges were
# fixed from TRAIN-season forecast quantiles only (octiles 2.6/3.05/3.45/3.85/4.31/4.91/5.88).
EDGES_BY_STAT = {"receptions": (0, 2.5, 3.5, 4.5, 6, 1e9)}


def edges_for(stat):
    return EDGES_BY_STAT.get(stat, EDGES)


def _ser(edges):
    return [e if e < 1e9 else "inf" for e in edges]


def _deser(edges):
    return [e if e != "inf" else 1e9 for e in edges]
MIN_BIN = 200
N_Q = 201  # quantile grid size stored per bin


def _bin_index(f, edges=EDGES):
    for i, (lo, hi) in enumerate(zip(edges, edges[1:])):
        if lo <= f < hi:
            return i
    return None


def fit_table(train_by_stat, edges=None, min_bin=MIN_BIN, n_q=N_Q, train_seasons=None):
    """train_by_stat: {stat: [(f, y), ...]} from TRAIN seasons only.

    Stores per bin: n and a quantile grid of R = Y/f. Push mass for whole-number lines
    is derived at pricing time by a continuity correction on that grid. Bins with fewer than ``min_bin`` rows are not stored.
    """
    table = {"schema": SCHEMA, "edges_by_stat": {},
             "min_bin": min_bin, "n_quantiles": n_q, "train_seasons": list(train_seasons or []),
             "status": "PAPER_RESEARCH_ONLY", "sport": "NFL", "stats": {}}
    for stat, rows in sorted(train_by_stat.items()):
        se = tuple(edges) if edges is not None else edges_for(stat)
        table["edges_by_stat"][stat] = _ser(se)
        bins = defaultdict(list)
        for f, y in rows:
            if f is None or y is None or not (f > 0) or not math.isfinite(y):
                continue
            i = _bin_index(f, se)
            if i is not None:
                bins[i].append((y / f, y))
        out = {}
        for i, v in sorted(bins.items()):
            if len(v) < min_bin:
                continue
            r = sorted(x for x, _ in v)
            q = [r[min(len(r) - 1, int(round(k * (len(r) - 1) / (n_q - 1))))] for k in range(n_q)]
            out[str(i)] = {"lo": se[i], "hi": se[i + 1] if se[i + 1] < 1e9 else "inf",
                           "n": len(r), "q": [round(x, 4) for x in q]}
        table["stats"][stat] = out
    return table


def table_sha256(table):
    return hashlib.sha256(json.dumps(table, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _cdf_from_q(q, t):
    """Empirical CDF P(R <= t) by linear interpolation on a quantile grid."""
    n = len(q)
    if t < q[0]:
        return 0.0
    if t >= q[-1]:
        return 1.0
    j = bisect.bisect_right(q, t)  # q[j-1] <= t < q[j]
    lo, hi = q[j - 1], q[j]
    frac = 0.0 if hi == lo else (t - lo) / (hi - lo)
    return (j - 1 + frac) / (n - 1)


def price(table, stat, f, line):
    """Return dict(p_over, p_push, p_under, bin, flag) for an O/U ``line`` given forecast f.

    Outcomes are integers. Over = Y > line, push = Y == line (whole-number lines only).
    """
    if stat not in table["stats"] or not table["stats"][stat]:
        return {"p_over": None, "p_push": None, "p_under": None, "bin": None, "flag": "NO_TABLE"}
    if f is None or not (f > 0) or line is None or not math.isfinite(line):
        return {"p_over": None, "p_push": None, "p_under": None, "bin": None, "flag": "BAD_INPUT"}
    if "edges_by_stat" in table:
        edges = _deser(table["edges_by_stat"][stat])
    else:  # v1 table: one shared edge list
        edges = _deser(table["edges"])
    bins = table["stats"][stat]
    i = _bin_index(f, edges)
    flag = "OK"
    if i is None or str(i) not in bins:
        keys = sorted(int(k) for k in bins)
        i = min(keys, key=lambda k: (abs(k - (i if i is not None else len(edges))), k))
        flag = "EXTRAPOLATED_BIN"
    q = bins[str(i)]["q"]
    whole = float(line).is_integer()
    # Integer outcomes, continuity-corrected on the ratio scale: Y <= k  <=>  R <= (k + 0.5)/f.
    # (A half-point line L is therefore priced at R <= L/f, the same threshold as #571.)
    if whole:
        le = _cdf_from_q(q, (line + 0.5) / f)
        le_prev = _cdf_from_q(q, (line - 0.5) / f)
        p_under, p_push, p_over = le_prev, max(0.0, le - le_prev), 1.0 - le
    else:
        le = _cdf_from_q(q, line / f)
        p_under, p_push, p_over = le, 0.0, 1.0 - le
    s = p_over + p_push + p_under
    return {"p_over": p_over / s, "p_push": p_push / s, "p_under": p_under / s,
            "bin": i, "flag": flag}


def main(argv=None):
    sys.path.insert(0, __import__("os").path.dirname(__file__))
    import fit_nfl_prop_variance as fv
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--train", default="2018-2022")
    ap.add_argument("--holdout", default="2023-2025")
    ap.add_argument("--table-out")
    ap.add_argument("--report-out")
    a = ap.parse_args(argv)
    tr = range(int(a.train.split("-")[0]), int(a.train.split("-")[1]) + 1)
    ho = range(int(a.holdout.split("-")[0]), int(a.holdout.split("-")[1]) + 1)
    fc = fv.forecasts(fv.load(a.files))
    train = {st: [(f, y) for s, x, f, y in fc if x == st and s in tr] for st in fv.STATS}
    table = fit_table(train, train_seasons=list(tr))
    rep = {"schema": SCHEMA + "-holdout", "table_sha256": table_sha256(table),
           "train_seasons": list(tr), "holdout_seasons": list(ho),
           "line_source": "PROXY_LINES_NOT_SPORTSBOOK", "status": "PAPER_RESEARCH_ONLY", "stats": {}}
    for st in fv.STATS:
        test = [(f, y) for s, x, f, y in fc if x == st and s in ho]
        pairs_new, pairs_old, flags, n_lines, push_rows = [], [], defaultdict(int), 0, []
        old_bins = fv.ratio_bins(train[st])
        for f, y in test:
            for d in fv.DELTAS:
                line = math.floor(f * (1 + d)) + 0.5
                if line <= 0:
                    continue
                n_lines += 1
                r = price(table, st, f, line)
                flags[r["flag"]] += 1
                p = min(max(r["p_over"], 1e-6), 1 - 1e-6)
                pairs_new.append((p, 1 if y > line else 0))
                po = fv.p_over_ratio(old_bins, f, line)
                if po is not None:
                    pairs_old.append((min(max(po, 1e-6), 1 - 1e-6), 1 if y > line else 0))
                # whole-number line one below, to test push mass
                wl = math.floor(f * (1 + d))
                if wl >= 1:
                    rw = price(table, st, f, wl)
                    push_rows.append((rw["p_push"], 1 if y == wl else 0))
        pp = sum(p for p, _ in push_rows) / len(push_rows)
        po_ = sum(o for _, o in push_rows) / len(push_rows)
        rep["stats"][st] = {
            "holdout_players_games": len(test), "proxy_lines": n_lines, "flags": dict(flags),
            "pricer": fv.score(pairs_new), "pr571_ratio_scored_subset": fv.score(pairs_old),
            "edges": table["edges_by_stat"][st],
            "pr571_dropped_lines": n_lines - len(pairs_old),
            "whole_line_push": {"n": len(push_rows), "pred": round(pp, 4), "obs": round(po_, 4)},
        }
    if a.table_out:
        open(a.table_out, "w").write(json.dumps(table, sort_keys=True, separators=(",", ":")))
    js = json.dumps(rep, separators=(",", ":"))
    if a.report_out:
        open(a.report_out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
