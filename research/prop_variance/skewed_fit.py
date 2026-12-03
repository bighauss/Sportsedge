#!/usr/bin/env python3
"""Parametric skewed prop distributions, fitted on TRAIN seasons only (stdlib only).

Extends fit_nfl_prop_variance (PR #571). Two families per forecast-size bin:
  * yards (pass/rush/rec): zero-inflated gamma on the ratio R = Y/f.
      p0 = P(Y <= 0) on train; R | Y>0 ~ Gamma(k, theta) by method of moments.
      Negative yardage is folded into the zero mass (lines are >= 0.5).
  * receptions (count): negative binomial with mean c*f and dispersion r by
      method of moments (falls back to Poisson when var <= mean).
P(over line) is analytic. Fit uses train pairs only, scored on untouched holdout seasons.
NFL only. CFB must be fitted separately on CFB player data. PAPER / research only.
"""
from __future__ import annotations
import json, math, sys
from collections import defaultdict

import fit_nfl_prop_variance as V

EDGES = (0, 10, 25, 50, 100, 200, 1e9)
MIN_BIN = 200


def _gser(a, x):
    s = term = 1.0 / a; ap = a
    for _ in range(1000):
        ap += 1; term *= x / ap; s += term
        if abs(term) < abs(s) * 1e-14:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    tiny = 1e-300; b = x + 1 - a; c = 1 / tiny; d = 1 / b; h = d
    for i in range(1, 1000):
        an = -i * (i - a); b += 2
        d = an * d + b; d = tiny if abs(d) < tiny else d
        c = b + an / c; c = tiny if abs(c) < tiny else c
        d = 1 / d; de = d * c; h *= de
        if abs(de - 1) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_cdf(x, k, theta):
    """Regularized lower incomplete gamma P(k, x/theta)."""
    if x <= 0:
        return 0.0
    z = x / theta
    return _gser(k, z) if z < k + 1 else 1.0 - _gcf(k, z)


def nb_cdf(n, mu, r):
    """P(Y <= n) for NB(mean mu, size r); r=None means Poisson."""
    if n < 0:
        return 0.0
    tot = 0.0
    for j in range(int(n) + 1):
        if r is None:
            lp = -mu + j * math.log(mu) - math.lgamma(j + 1)
        else:
            lp = (math.lgamma(j + r) - math.lgamma(r) - math.lgamma(j + 1)
                  + r * math.log(r / (r + mu)) + j * math.log(mu / (r + mu)))
        tot += math.exp(lp)
    return min(tot, 1.0)


def _bin(f):
    for lo, hi in zip(EDGES, EDGES[1:]):
        if lo <= f < hi:
            return (lo, hi)
    return None


def fit_zigamma(train):
    groups = defaultdict(list)
    for f, y in train:
        b = _bin(f)
        if b and f > 0:
            groups[b].append((f, y))
    params = {}
    for b, g in groups.items():
        if len(g) < MIN_BIN:
            continue
        pos = [y / f for f, y in g if y > 0]
        p0 = 1 - len(pos) / len(g)
        m = sum(pos) / len(pos); v = sum((x - m) ** 2 for x in pos) / (len(pos) - 1)
        params[b] = {"n": len(g), "p0": p0, "k": m * m / v, "theta": v / m}
    return params


def p_over_zigamma(params, f, line):
    b = _bin(f)
    if b not in params:
        return None
    q = params[b]
    return (1 - q["p0"]) * (1 - gamma_cdf(line / f, q["k"], q["theta"]))


def fit_nb(train):
    groups = defaultdict(list)
    for f, y in train:
        b = _bin(f)
        if b and f > 0:
            groups[b].append((f, y))
    params = {}
    for b, g in groups.items():
        if len(g) < MIN_BIN:
            continue
        c = sum(y for _, y in g) / sum(f for f, _ in g)
        # MoM dispersion: E[(y-mu)^2 - mu] = mu^2 / r
        num = sum((y - c * f) ** 2 - c * f for f, y in g)
        den = sum((c * f) ** 2 for f, _ in g)
        r = den / num if num > 0 else None
        params[b] = {"n": len(g), "c": c, "r": r}
    return params


def p_over_nb(params, f, line):
    b = _bin(f)
    if b not in params:
        return None
    q = params[b]
    return 1 - nb_cdf(math.floor(line), q["c"] * f, q["r"])


def evaluate_fn(test, pfn):
    pairs = []
    for f, y in test:
        for d in V.DELTAS:
            line = math.floor(f * (1 + d)) + 0.5
            if line <= 0:
                continue
            p = pfn(f, line)
            if p is None:
                continue
            pairs.append((min(max(p, 1e-6), 1 - 1e-6), 1 if y > line else 0))
    return V.score(pairs)


def bias_at(test, pfn, d):
    """Mean predicted minus observed P(over) at line f*(1+d)."""
    s = n = 0
    for f, y in test:
        line = math.floor(f * (1 + d)) + 0.5
        p = pfn(f, line)
        if line <= 0 or p is None:
            continue
        s += p - (1 if y > line else 0); n += 1
    return round(100 * s / n, 2) if n else None


def main(argv=None):
    import argparse
    from statistics import NormalDist
    ap = argparse.ArgumentParser(); ap.add_argument("files", nargs="+")
    ap.add_argument("--train", default="2018-2022"); ap.add_argument("--holdout", default="2023-2025")
    ap.add_argument("--out"); a = ap.parse_args(argv)
    tr = range(*(lambda x: (x[0], x[1] + 1))(list(map(int, a.train.split("-")))))
    ho = range(*(lambda x: (x[0], x[1] + 1))(list(map(int, a.holdout.split("-")))))
    fc = V.forecasts(V.load(a.files))
    rep = {"schema": "sportsedge-nfl-prop-skewed-v1", "status": "PAPER_RESEARCH_ONLY",
           "line_source": "PROXY_LINES_NOT_SPORTSBOOK", "train_seasons": list(tr),
           "holdout_seasons": list(ho), "stats": {}}
    for stat in V.STATS:
        train = [(f, y) for s, st, f, y in fc if st == stat and s in tr]
        test = [(f, y) for s, st, f, y in fc if st == stat and s in ho]
        frac = V.CURRENT_FRAC[stat]
        fixed = lambda f, L, fr=frac: 1 - NormalDist(f, max(1.0, fr * f)).cdf(L)
        bins = V.ratio_bins(train)
        emp = lambda f, L, b=bins: V.p_over_ratio(b, f, L)
        if stat == "receptions":
            prm = fit_nb(train); par = lambda f, L, p=prm: p_over_nb(p, f, L); fam = "negbin"
        else:
            prm = fit_zigamma(train); par = lambda f, L, p=prm: p_over_zigamma(p, f, L); fam = "zi_gamma"
        rep["stats"][stat] = {
            "train_n": len(train), "holdout_n": len(test), "family": fam,
            "params": {f"{lo}-{hi}": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in q.items()}
                       for (lo, hi), q in sorted(prm.items())},
            "fixed_frac": evaluate_fn(test, fixed), "empirical_ratio": evaluate_fn(test, emp),
            fam: evaluate_fn(test, par),
            "over_bias_pts": {m: {str(d): bias_at(test, fn, d) for d in V.DELTAS}
                              for m, fn in (("fixed_frac", fixed), ("empirical_ratio", emp), (fam, par))},
        }
    js = json.dumps(rep, indent=1)
    if a.out:
        open(a.out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
