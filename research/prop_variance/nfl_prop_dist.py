"""Frozen, market-blind NFL prop outcome distribution (PAPER research only).

Builds/uses a TRAIN-ONLY table of empirical ratio quantiles R = Y/f per forecast bin
(fit by fit_nfl_prop_variance.forecasts on train seasons). p_over(stat, f, line) returns
P(Y > line) by linear interpolation of the quantile function; no sportsbook input.
Fails closed (raises) on unknown stat, out-of-bin forecast or a params digest mismatch.
NFL only: never apply these params to CFB.

Build: python research/prop_variance/nfl_prop_dist.py build ps_*.csv.gz --out params.json
"""
import argparse, bisect, hashlib, json, sys

N_Q = 201  # quantile levels 0, 0.005, ..., 1


class DistError(ValueError):
    pass


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def quantile_table(sorted_ratios, n_q=N_Q):
    v = sorted_ratios; n = len(v)
    out = []
    for i in range(n_q):
        x = i / (n_q - 1) * (n - 1); lo = int(x); fr = x - lo
        out.append(round(v[lo] + (v[min(lo + 1, n - 1)] - v[lo]) * fr, 5))
    return out


def build(train_by_stat, train_seasons, edges=(0, 10, 25, 50, 100, 200, 1e9)):
    from fit_nfl_prop_variance import ratio_bins
    stats = {}
    for stat, train in sorted(train_by_stat.items()):
        bins = ratio_bins(train, edges)
        stats[stat] = [{"lo": lo, "hi": hi, "n": len(v), "q": quantile_table(v)}
                       for (lo, hi), v in sorted(bins.items())]
    body = {"schema": "sportsedge-nfl-prop-dist-v1", "sport": "NFL", "train_seasons": list(train_seasons),
            "status": "PAPER_RESEARCH_ONLY", "market_inputs": "NONE", "stats": stats}
    return dict(body, sha256=_digest(body))


def load(path):
    p = json.load(open(path))
    sha = p.pop("sha256", None)
    if sha != _digest(p):
        raise DistError("PARAMS_DIGEST_MISMATCH")
    if p.get("sport") != "NFL":
        raise DistError("NFL_ONLY_PARAMS")
    return p


def p_over(params, stat, f, line):
    if stat not in params["stats"]:
        raise DistError(f"UNKNOWN_STAT:{stat}")
    if not f > 0:
        raise DistError("NONPOSITIVE_FORECAST")
    for b in params["stats"][stat]:
        if b["lo"] <= f < b["hi"]:
            q = b["q"]; t = line / f; k = len(q) - 1
            if t < q[0]: return 1.0
            if t >= q[-1]: return 0.0
            j = bisect.bisect_right(q, t) - 1
            # q is nondecreasing; ties (point masses, e.g. ratio 0) resolve to the top of the tie
            fr = 0.0 if q[j + 1] == q[j] else (t - q[j]) / (q[j + 1] - q[j])
            return 1.0 - (j + fr) / k
    raise DistError(f"FORECAST_OUT_OF_BINS:{stat}:{f}")


def main(argv=None):
    import fit_nfl_prop_variance as F
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["build", "score"])
    ap.add_argument("files", nargs="+"); ap.add_argument("--train", default="2018-2022")
    ap.add_argument("--holdout", default="2023-2025"); ap.add_argument("--params"); ap.add_argument("--out")
    a = ap.parse_args(argv)
    rng = lambda s: range(int(s.split("-")[0]), int(s.split("-")[1]) + 1)
    tr, ho = rng(a.train), rng(a.holdout)
    fc = list(F.forecasts(F.load(a.files)))
    if a.cmd == "build":
        p = build({st: [(f, y) for s, x, f, y in fc if x == st and s in tr] for st in F.STATS}, tr)
        js = json.dumps(p, indent=1)
        if a.out: open(a.out, "w").write(js)
        else: print(js)
        return 0
    params = load(a.params); res = {}
    for st in F.STATS:
        test = [(f, y) for s, x, f, y in fc if x == st and s in ho]
        bins = F.ratio_bins([(f, y) for s, x, f, y in fc if x == st and s in tr])
        pt, pf, md = [], [], 0.0
        for f, y in test:
            for d in F.DELTAS:
                line = F.math.floor(f * (1 + d)) + 0.5
                if line <= 0: continue
                try: p = p_over(params, st, f, line)
                except DistError: continue
                q = F.p_over_ratio(bins, f, line)
                pt.append((min(max(p, 1e-6), 1 - 1e-6), int(y > line))); pf.append((q, int(y > line))); md = max(md, abs(p - q))
        res[st] = {"pairs": len(pt), "table": F.score(pt), "full_empirical": F.score(pf), "max_abs_p_diff": round(md, 4)}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    sys.exit(main())
