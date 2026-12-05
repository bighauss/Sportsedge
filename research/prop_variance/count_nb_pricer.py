#!/usr/bin/env python3
"""Negative-binomial count pricer for NFL receptions props (PAPER research only).

Why: the frozen v2 empirical-ratio table (#670) prices integer stats by smoothing a pooled
ratio grid R = Y/f, which spreads the atoms of a small count. On the 2023-25 holdout it
under-predicts receptions push mass on whole-number lines (0.198 vs 0.205 observed).

Model: per forecast bin (the v2 receptions edges), Y | f ~ NegBin(mean = a_b * f, size = r_b).
a_b and r_b are fitted on TRAIN seasons only by method of moments:
    a_b = sum(y) / sum(f)
    r_b = sum(mu^2) / sum((y - mu)^2 - mu),   mu = a_b * f
If the residual variance is not above the Poisson variance, the bin falls back to Poisson
(size stored as null) and is flagged. Forecasts outside every bin use the nearest bin and
are flagged EXTRAPOLATED_BIN; nothing is dropped.

NFL only. Never apply this table to CFB.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import empirical_ratio_pricer as erp  # noqa: E402

SCHEMA = "sportsedge-nfl-prop-negbin-count-v1"
COUNT_STATS = ("receptions",)
MIN_BIN = 200


def fit_nb_table(train_by_stat, min_bin=MIN_BIN, train_seasons=None):
    table = {"schema": SCHEMA, "sport": "NFL", "status": "PAPER_RESEARCH_ONLY",
             "train_seasons": list(train_seasons or []), "min_bin": min_bin,
             "edges_by_stat": {}, "stats": {}}
    for stat, rows in sorted(train_by_stat.items()):
        edges = erp.edges_for(stat)
        table["edges_by_stat"][stat] = erp._ser(edges)
        bins = defaultdict(list)
        for f, y in rows:
            if f is None or y is None or not (f > 0) or not math.isfinite(y) or y < 0:
                continue
            i = erp._bin_index(f, edges)
            if i is not None:
                bins[i].append((f, y))
        out = {}
        for i, v in sorted(bins.items()):
            if len(v) < min_bin:
                continue
            a = sum(y for _, y in v) / sum(f for f, _ in v)
            num = sum((a * f) ** 2 for f, _ in v)
            den = sum((y - a * f) ** 2 - a * f for f, y in v)
            size = round(num / den, 6) if den > 0 else None
            out[str(i)] = {"lo": edges[i], "hi": edges[i + 1] if edges[i + 1] < 1e9 else "inf",
                           "n": len(v), "a": round(a, 6), "size": size}
        table["stats"][stat] = out
    return table


def table_sha256(table):
    return hashlib.sha256(json.dumps(table, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def nb_cdf_pmf(mu, size, k):
    """Return (P(Y <= k-1), P(Y == k)) for integer k >= 0. size None => Poisson."""
    if size is None:
        p = math.exp(-mu)
        step = lambda j: mu / (j + 1)  # noqa: E731
    else:
        q = mu / (mu + size)
        p = (size / (size + mu)) ** size
        step = lambda j: (j + size) / (j + 1) * q  # noqa: E731
    below = 0.0
    for j in range(k):
        below += p
        p *= step(j)
    return below, p


def price(table, stat, f, line):
    """dict(p_over, p_push, p_under, bin, flag). Over = Y > line; push only on whole lines."""
    if stat not in table["stats"] or not table["stats"][stat]:
        return {"p_over": None, "p_push": None, "p_under": None, "bin": None, "flag": "NO_TABLE"}
    if f is None or not (f > 0) or line is None or not math.isfinite(line) or line < 0:
        return {"p_over": None, "p_push": None, "p_under": None, "bin": None, "flag": "BAD_INPUT"}
    edges = erp._deser(table["edges_by_stat"][stat])
    bins = table["stats"][stat]
    i = erp._bin_index(f, edges)
    flag = "OK"
    if i is None or str(i) not in bins:
        keys = sorted(int(k) for k in bins)
        i = min(keys, key=lambda k: (abs(k - (i if i is not None else len(edges))), k))
        flag = "EXTRAPOLATED_BIN"
    b = bins[str(i)]
    if b["size"] is None and flag == "OK":
        flag = "POISSON_FALLBACK"
    mu = b["a"] * f
    if float(line).is_integer():
        under, push = nb_cdf_pmf(mu, b["size"], int(line))
    else:
        k = math.floor(line) + 1  # Y > line <=> Y >= k
        under, push = nb_cdf_pmf(mu, b["size"], k)
        under, push = under, 0.0
    over = max(0.0, 1.0 - under - push)
    return {"p_over": over, "p_push": push, "p_under": under, "bin": i, "flag": flag}


def main(argv=None):
    import fit_nfl_prop_variance as fv
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--train", default="2018-2022")
    ap.add_argument("--holdout", default="2023-2025")
    ap.add_argument("--report-out")
    a = ap.parse_args(argv)
    tr = range(int(a.train.split("-")[0]), int(a.train.split("-")[1]) + 1)
    ho = range(int(a.holdout.split("-")[0]), int(a.holdout.split("-")[1]) + 1)
    fc = fv.forecasts(fv.load(a.files))
    train = {st: [(f, y) for s, x, f, y in fc if x == st and s in tr] for st in COUNT_STATS}
    nb = fit_nb_table(train, train_seasons=list(tr))
    emp = erp.fit_table({st: [(f, y) for s, x, f, y in fc if x == st and s in tr] for st in fv.STATS},
                        train_seasons=list(tr))
    rep = {"schema": SCHEMA + "-holdout", "nb_table": nb, "nb_table_sha256": table_sha256(nb),
           "empirical_v2_table_sha256": erp.table_sha256(emp),
           "train_seasons": list(tr), "holdout_seasons": list(ho),
           "line_source": "PROXY_LINES_NOT_SPORTSBOOK", "status": "PAPER_RESEARCH_ONLY", "stats": {}}
    for st in COUNT_STATS:
        test = [(f, y) for s, x, f, y in fc if x == st and s in ho]
        half = {"nb": [], "emp": []}
        whole_over = {"nb": [], "emp": []}
        push = {"nb": [], "emp": []}
        flags = defaultdict(int)
        for f, y in test:
            for d in fv.DELTAS:
                base = math.floor(f * (1 + d))
                hl = base + 0.5
                for name, fn in (("nb", lambda L: price(nb, st, f, L)), ("emp", lambda L: erp.price(emp, st, f, L))):
                    r = fn(hl)
                    if name == "nb":
                        flags[r["flag"]] += 1
                    half[name].append((min(max(r["p_over"], 1e-6), 1 - 1e-6), 1 if y > hl else 0))
                    if base >= 1:
                        w = fn(base)
                        push[name].append((min(max(w["p_push"], 1e-6), 1 - 1e-6), 1 if y == base else 0))
                        # over on a whole line, conditional on no push (how a graded bet resolves)
                        if y != base:
                            po = w["p_over"] / max(w["p_over"] + w["p_under"], 1e-12)
                            whole_over[name].append((min(max(po, 1e-6), 1 - 1e-6), 1 if y > base else 0))
        rep["stats"][st] = {
            "holdout_players_games": len(test), "nb_flags": dict(flags),
            "half_lines": {k: fv.score(v) for k, v in half.items()},
            "whole_lines_push": {k: {**fv.score(v), "mean_pred": round(sum(p for p, _ in v) / len(v), 4),
                                     "mean_obs": round(sum(o for _, o in v) / len(v), 4)} for k, v in push.items()},
            "whole_lines_over_given_no_push": {k: fv.score(v) for k, v in whole_over.items()},
        }
    js = json.dumps(rep, separators=(",", ":"), sort_keys=True)
    if a.report_out:
        open(a.report_out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
