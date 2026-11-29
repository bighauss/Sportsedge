#!/usr/bin/env python3
"""CFB skewed player-prop distributions, fitted on CFB TRAIN seasons only (stdlib only).

Extends fit_cfb_prop_variance (CFB walk-forward study). Same forecasts (EWMA of prior
eligible games), same proxy lines, same train/holdout split. Two parametric families per
forecast-size bin, fitted on CFB train pairs only:
  * yards (pass/rush/rec): zero-inflated gamma on R = Y/f. p0 = P(Y <= 0) on train;
    R | Y > 0 ~ Gamma(k, theta) by method of moments. Negative yardage is folded into the
    zero mass (proxy lines are >= 0.5).
  * receptions: negative binomial with mean c*f and dispersion r by method of moments
    (Poisson fallback when var <= mean).
No NFL parameter is read or transferred. The math mirrors research/prop_variance/skewed_fit.py
(#608) but is self-contained so this file does not depend on the NFL study.
Proxy lines are NOT sportsbook lines: this measures calibration, not edge. PAPER only.
"""
from __future__ import annotations
import argparse, json, math, os, sys
from collections import defaultdict
from statistics import NormalDist

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_cfb_prop_variance as C  # noqa: E402

EDGES = (0, 10, 25, 50, 100, 200, 1e9)
MIN_BIN = 200
SCHEMA = "sportsedge-cfb-prop-skewed-v1"


def _gser(a, x):
    s = term = 1.0 / a; ap = a
    for _ in range(2000):
        ap += 1; term *= x / ap; s += term
        if abs(term) < abs(s) * 1e-14:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    tiny = 1e-300; b = x + 1 - a; c = 1 / tiny; d = 1 / b; h = d
    for i in range(1, 2000):
        an = -i * (i - a); b += 2
        d = an * d + b; d = tiny if abs(d) < tiny else d
        c = b + an / c; c = tiny if abs(c) < tiny else c
        d = 1 / d; de = d * c; h *= de
        if abs(de - 1) < 1e-14:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gamma_cdf(x, k, theta):
    if x <= 0:
        return 0.0
    z = x / theta
    return _gser(k, z) if z < k + 1 else 1.0 - _gcf(k, z)


def nb_cdf(n, mu, r):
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


def _groups(train):
    g = defaultdict(list)
    for f, y in train:
        b = _bin(f)
        if b and f > 0:
            g[b].append((f, y))
    return {b: v for b, v in g.items() if len(v) >= MIN_BIN}


def fit_zigamma(train):
    params = {}
    for b, g in _groups(train).items():
        pos = [y / f for f, y in g if y > 0]
        if len(pos) < 2:
            continue
        m = sum(pos) / len(pos); v = sum((x - m) ** 2 for x in pos) / (len(pos) - 1)
        if v <= 0:
            continue
        params[b] = {"n": len(g), "p0": 1 - len(pos) / len(g), "k": m * m / v, "theta": v / m}
    return params


def p_over_zigamma(params, f, line):
    q = params.get(_bin(f))
    if q is None:
        return None
    return (1 - q["p0"]) * (1 - gamma_cdf(line / f, q["k"], q["theta"]))


def fit_nb(train):
    params = {}
    for b, g in _groups(train).items():
        c = sum(y for _, y in g) / sum(f for f, _ in g)
        num = sum((y - c * f) ** 2 - c * f for f, y in g)
        den = sum((c * f) ** 2 for f, _ in g)
        params[b] = {"n": len(g), "c": c, "r": den / num if num > 0 else None}
    return params


def p_over_nb(params, f, line):
    q = params.get(_bin(f))
    if q is None:
        return None
    return 1 - nb_cdf(math.floor(line), q["c"] * f, q["r"])


def _lines(f):
    for d in C.DELTAS:
        line = math.floor(f * (1 + d)) + 0.5
        if line > 0:
            yield d, line


def evaluate_fn(test, pfn):
    """Score only rows every compared model can price (identical keys across models)."""
    pairs, by_d = [], defaultdict(lambda: [0, 0.0, 0])
    for f, y in test:
        for d, line in _lines(f):
            p = pfn(f, line)
            if p is None:
                continue
            p = min(max(p, 1e-6), 1 - 1e-6); o = 1 if y > line else 0
            pairs.append((p, o)); b = by_d[d]; b[0] += 1; b[1] += p; b[2] += o
    out = C.score(pairs) if pairs else {"n": 0}
    out["over_bias_pts_by_line"] = {f"{1 + d:.2f}f": round(100 * (s - h) / c, 2)
                                    for d, (c, s, h) in sorted(by_d.items())}
    return out


def compare(train, test, stat):
    frac = C.CFB_PINNED_FRAC[stat]
    bins = C.ratio_bins(train)
    if stat == "receptions":
        prm, fam = fit_nb(train), "negbin"
        par = lambda f, L: p_over_nb(prm, f, L)
    else:
        prm, fam = fit_zigamma(train), "zi_gamma"
        par = lambda f, L: p_over_zigamma(prm, f, L)
    emp = lambda f, L: C.p_over_ratio(bins, f, L)
    # common support: rows whose forecast bin is fitted by BOTH train-only models
    common = [(f, y) for f, y in test if _bin(f) in prm and any(lo <= f < hi for lo, hi in bins)]
    pinned = lambda f, L: 1 - NormalDist(f, max(1.0, frac * f)).cdf(L)
    return {
        "train_n": len(train), "holdout_n": len(test), "holdout_common_n": len(common),
        "family": fam,
        "params": {f"{lo}-{hi:g}": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in q.items()}
                   for (lo, hi), q in sorted(prm.items())},
        "pinned_fixed_frac_normal": evaluate_fn(common, pinned),
        "train_empirical_ratio": evaluate_fn(common, emp),
        fam: evaluate_fn(common, par),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dir", help="folder with cfbfastR-data player_stats_<season>.csv")
    ap.add_argument("--train", default="2014-2021")
    ap.add_argument("--holdout", default="2022-2025")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t0, t1 = map(int, a.train.split("-")); h0, h1 = map(int, a.holdout.split("-"))
    if h0 <= t1:
        raise SystemExit("holdout must start after train ends")
    games = {}
    for s in range(t0, h1 + 1):
        p = os.path.join(a.dir, f"player_stats_{s}.csv")
        if os.path.exists(p):
            games.update(C.aggregate(p))
    fc = C.forecasts(games)
    rep = {"schema": SCHEMA, "sport": "CFB", "train": [t0, t1], "holdout": [h0, h1],
           "line_source": "PROXY_LINES_NOT_SPORTSBOOK", "status": "PAPER_RESEARCH_ONLY",
           "nfl_parameters_used": False, "player_games": len(games), "stats": {}}
    for stat in C.ELIG:
        train = [(f, y) for s, st, f, y in fc if st == stat and t0 <= s <= t1]
        test = [(f, y) for s, st, f, y in fc if st == stat and h0 <= s <= h1]
        if len(train) < 500 or len(test) < 200:
            rep["stats"][stat] = {"state": "INSUFFICIENT_SAMPLE", "train": len(train), "test": len(test)}
            continue
        rep["stats"][stat] = compare(train, test, stat)
    js = json.dumps(rep, indent=1)
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
