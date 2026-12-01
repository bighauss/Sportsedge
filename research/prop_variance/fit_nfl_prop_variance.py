#!/usr/bin/env python3
"""Walk-forward NFL player-prop variance calibration on public nflverse weekly stats.

Question: how wide is the real outcome distribution around a pre-game point forecast,
and do the fixed SD fractions used by SportsEdge prop pricing (e.g. CFB PROP_SD_FRAC)
produce calibrated over/under probabilities? NFL only; CFB must be fitted separately.

Point forecast: EWMA (alpha=0.35) of the player's PRIOR games only (strict time order,
regular + post season, no same-week or future data), after >= MIN_PRIOR prior observed
games. Eligibility (role filter) also uses prior games only.

Fit on TRAIN seasons, evaluate on untouched HOLDOUT seasons:
  * fixed fraction:   sd = frac * f          (frac from SportsEdge constants)
  * fitted power law: sd = a * f**b          (least squares on log |resid| moments, train only)
  * empirical ratio:  P(Y > L) from the train distribution of Y/f in forecast-size bins
Proxy lines: no historical prop lines are available, so thresholds are set at
f*(1+d) rounded to .5 for d in {-0.25,-0.10,0,+0.10,+0.25}. This measures calibration of
the distribution, NOT edge vs a sportsbook. Non-participation is not observed (nflverse
rows exist only for players with stats), so DNP risk is excluded and real variance is
understated, not overstated.
PAPER / research only.
"""
from __future__ import annotations
import argparse, csv, gzip, json, math, sys
from collections import defaultdict
from statistics import NormalDist

ALPHA, MIN_PRIOR = 0.35, 3
STATS = {  # stat -> (column, opportunity column, min opportunities for eligibility)
    "pass_yds": ("passing_yards", "attempts", 15),
    "rush_yds": ("rushing_yards", "carries", 5),
    "rec_yds": ("receiving_yards", "targets", 3),
    "receptions": ("receptions", "targets", 3),
}
CURRENT_FRAC = {"pass_yds": 0.28, "rush_yds": 0.45, "rec_yds": 0.50, "receptions": 0.40}
DELTAS = (-0.25, -0.10, 0.0, 0.10, 0.25)
N = NormalDist()


def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def load(paths):
    rows = []
    for p in paths:
        with gzip.open(p, "rt", newline="") as f:
            for r in csv.DictReader(f):
                st = (r.get("season_type") or "").upper()
                if st not in ("REG", "POST"):
                    continue
                rows.append(r)
    return rows


def forecasts(rows, include_week=False):
    """Yield (season, stat, f, y) with f from strictly prior observed games."""
    by = defaultdict(list)
    for r in rows:
        pid = r.get("player_id")
        s, w = num(r.get("season")), num(r.get("week"))
        if not pid or s is None or w is None:
            continue
        by[pid].append((int(s), int(w), 1 if r["season_type"].upper() == "POST" else 0, r))
    out = []
    for pid, games in by.items():
        games.sort(key=lambda g: (g[0], g[1]))
        keys = [(g[0], g[1]) for g in games]
        if len(keys) != len(set(keys)):
            continue  # duplicate player-week rows: refuse rather than guess
        for stat, (col, opp, mn) in STATS.items():
            ew, ew_opp, n = None, None, 0
            for s, w, _, r in games:
                y, o = num(r.get(col)), num(r.get(opp))
                if y is None or o is None or o < 0:
                    continue
                # Admission uses only prior observed games. A role collapse
                # in the scored game is an outcome, not an exclusion.
                if n >= MIN_PRIOR and ew is not None and ew > 0 and ew_opp >= mn:
                    out.append((s, stat, ew, y, w) if include_week else (s, stat, ew, y))
                # Update after scoring, including observed low/zero usage.
                ew = y if ew is None else ALPHA * y + (1 - ALPHA) * ew
                ew_opp = o if ew_opp is None else ALPHA * o + (1 - ALPHA) * ew_opp
                n += 1
    return out


def fit_power(train):
    """sd = a f^b via regression of log(resid^2) on log f, with lognormal bias correction."""
    xs, ys = [], []
    for f, y in train:
        r2 = (y - f) ** 2
        if f > 0 and r2 > 0:
            xs.append(math.log(f)); ys.append(math.log(r2))
    n = len(xs); mx, my = sum(xs) / n, sum(ys) / n
    b2 = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    c = my - b2 * mx
    # E[log r^2] = log var + E[log chi2_1] (= -1.2704); undo that bias
    a2 = math.exp(c + 1.2704)
    a, b = math.sqrt(a2), b2 / 2
    return a, b


def gammainc_upper_reg(k, x):
    """Q(k, x) = upper regularized incomplete gamma (Numerical Recipes series / Lentz CF)."""
    if x <= 0:
        return 1.0
    lg = math.lgamma(k)
    if x < k + 1:
        ap, s, d = k, 1.0 / k, 1.0 / k
        for _ in range(1000):
            ap += 1; d *= x / ap; s += d
            if abs(d) < abs(s) * 1e-14:
                break
        return max(0.0, 1.0 - s * math.exp(-x + k * math.log(x) - lg))
    b = x + 1 - k; c = 1 / 1e-300; d = 1 / b; h = d
    for i in range(1, 1000):
        an = -i * (i - k); b += 2
        d = an * d + b; d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c; c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d; de = d * c; h *= de
        if abs(de - 1) < 1e-14:
            break
    return min(1.0, math.exp(-x + k * math.log(x) - lg) * h)


def fit_gamma(train):
    """Train-only gamma: mean = m*f (m = mean train ratio), var = a f^b fitted on residuals
    around that mean by the same log-moment regression as fit_power."""
    m = sum(y for _, y in train) / sum(f for f, _ in train)
    a, b = fit_power([(m * f, y) for f, y in train])
    return m, a, b


def p_over_gamma(params, f, line):
    m, a, b = params
    mu = m * f; sd = max(1.0, a * mu ** b)
    k, theta = (mu / sd) ** 2, sd * sd / mu
    return gammainc_upper_reg(k, line / theta)


def ratio_bins(train, edges=(0, 10, 25, 50, 100, 200, 1e9)):
    bins = defaultdict(list)
    for f, y in train:
        for lo, hi in zip(edges, edges[1:]):
            if lo <= f < hi:
                bins[(lo, hi)].append(y / f); break
    return {k: sorted(v) for k, v in bins.items() if len(v) >= 200}


def p_over_ratio(bins, f, line):
    for (lo, hi), v in bins.items():
        if lo <= f < hi:
            t = line / f
            # count of ratios strictly above t (continuous-ish; lines are .5 so ties are rare)
            import bisect
            return (len(v) - bisect.bisect_right(v, t) + 0.5) / (len(v) + 1)
    return None


def common_ratio_support(test, bins):
    """Use the identical forecast sample for all paired distribution metrics."""
    return [(f, y) for f, y in test if any(lo <= f < hi for lo, hi in bins)]


def paired_week_bootstrap(rows, bins, frac, draws=2000, seed=20261130, power=None):
    """Paired challenger-minus-fixed loss; resample whole season/week clusters.

    All proxy thresholds for a player-game stay together, as do other
    player-games in the same week. Conditional on the fixed historical fit;
    this does not model training uncertainty or cross-week dependence.
    """
    import random
    clusters = defaultdict(lambda: [0, 0.0, 0.0])
    for season, week, f, y in rows:
        for d in DELTAS:
            line = math.floor(f * (1 + d)) + 0.5
            if line <= 0:
                continue
            p = p_over_ratio(bins, f, line)
            if p is None:
                continue
            sd = frac * f if power is None else power[0] * f ** power[1]
            q = 1 - NormalDist(f, max(1.0, sd)).cdf(line)
            p, q = [min(max(v, 1e-6), 1 - 1e-6) for v in (p, q)]
            o = int(y > line)
            cell = clusters[(season, week)]
            cell[0] += 1
            cell[1] += (p - o)**2 - (q - o)**2
            cell[2] += -math.log(p if o else 1-p) + math.log(q if o else 1-q)
    cells = [clusters[k] for k in sorted(clusters)]
    n = sum(c[0] for c in cells)
    result = {"clusters": len(cells), "n": n, "unit": "SEASON_WEEK",
              "direction": "EMPIRICAL_MINUS_FIXED" if power is None else "EMPIRICAL_MINUS_POWER_NORMAL", "draws": draws, "seed": seed}
    if len(cells) < 2 or draws < 2:
        return {**result, "state": "INSUFFICIENT_CLUSTERS"}
    rng = random.Random(seed)
    br, ll = [], []
    for _ in range(draws):
        sample = rng.choices(cells, k=len(cells))
        count = sum(c[0] for c in sample)
        br.append(sum(c[1] for c in sample) / count)
        ll.append(sum(c[2] for c in sample) / count)
    def summary(values, col):
        values.sort()
        return {"delta": sum(c[col] for c in cells) / n,
                "ci95": [values[int(.025*(draws-1))], values[int(.975*(draws-1))]]}
    return {**result, "state": "RESEARCH_ONLY", "brier": summary(br, 1),
            "logloss": summary(ll, 2)}


def score(pairs):
    """pairs: (p, outcome). Brier, log loss, and 10-bin reliability."""
    eps = 1e-6
    n = len(pairs)
    br = sum((p - o) ** 2 for p, o in pairs) / n
    ll = -sum(o * math.log(max(p, eps)) + (1 - o) * math.log(max(1 - p, eps)) for p, o in pairs) / n
    rel = defaultdict(lambda: [0, 0.0, 0])
    for p, o in pairs:
        k = min(int(p * 10), 9); rel[k][0] += 1; rel[k][1] += p; rel[k][2] += o
    ece = sum(abs(s / c - h / c) * c for c, s, h in rel.values()) / n
    table = {f"{k/10:.1f}-{(k+1)/10:.1f}": {"n": c, "pred": round(s / c, 3), "obs": round(h / c, 3)}
             for k, (c, s, h) in sorted(rel.items())}
    return {"n": n, "brier": round(br, 5), "logloss": round(ll, 5), "ece": round(ece, 4), "reliability": table}


def evaluate(test, sd_fn=None, bins=None, gamma=None):
    pairs = []
    for f, y in test:
        for d in DELTAS:
            line = math.floor(f * (1 + d)) + 0.5
            if line <= 0:
                continue
            if gamma is not None:
                p = p_over_gamma(gamma, f, line)
            elif bins is not None:
                p = p_over_ratio(bins, f, line)
                if p is None:
                    continue
            else:
                p = 1 - NormalDist(f, max(1.0, sd_fn(f))).cdf(line)
            pairs.append((min(max(p, 1e-6), 1 - 1e-6), 1 if y > line else 0))
    return score(pairs)


def replay_provenance(paths):
    """Hash actual inputs; compare the complete set against the pinned manifest."""
    import hashlib
    import subprocess
    from pathlib import Path
    script = Path(__file__).resolve()
    def digest(path):
        with open(path, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    manifest = script.with_name("INPUT_SHA256SUMS")
    expected = {}
    if manifest.is_file():
        for line in manifest.read_text().splitlines():
            if line.strip():
                checksum, filename = line.split(maxsplit=1)
                expected[Path(filename.lstrip("*")).name] = checksum
    actual = {Path(path).name: digest(path) for path in paths}
    try:
        head = subprocess.check_output(["git", "-C", str(script.parent), "rev-parse", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        head = None
    return {"git_head": head, "script_sha256": digest(script),
            "manifest_sha256": digest(manifest) if manifest.is_file() else None,
            "input_sha256": actual, "input_hash_verification":
            "MATCH" if expected and actual == expected else "NOT_VERIFIED"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--train", default="2018-2022")
    ap.add_argument("--holdout", default="2023-2025")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    tr = range(int(a.train.split("-")[0]), int(a.train.split("-")[1]) + 1)
    ho = range(int(a.holdout.split("-")[0]), int(a.holdout.split("-")[1]) + 1)
    if not tr or not ho or max(tr) >= min(ho):
        ap.error('training seasons must strictly precede holdout seasons')
    fc = forecasts(load(a.files), include_week=True)
    report = {"schema": "sportsedge-nfl-prop-variance-v2-prior-role", "alpha": ALPHA, "min_prior": MIN_PRIOR, "eligibility": "PRIOR_OPPORTUNITY_EWMA",
              "train_seasons": list(tr), "holdout_seasons": list(ho), "status": "PAPER_RESEARCH_ONLY",
              "line_source": "PROXY_LINES_NOT_SPORTSBOOK", "stats": {}}
    report["provenance"] = replay_provenance(a.files)
    for stat in STATS:
        train = [(f, y) for s, st, f, y, w in fc if st == stat and s in tr]
        test = [(f, y) for s, st, f, y, w in fc if st == stat and s in ho]
        if len(train) < 500 or len(test) < 200:
            report["stats"][stat] = {"state": "INSUFFICIENT_SAMPLE", "train": len(train), "test": len(test)}
            continue
        a_, b_ = fit_power(train)
        mae = sum(abs(y - f) for f, y in test) / len(test)
        rmse = math.sqrt(sum((y - f) ** 2 for f, y in test) / len(test))
        mean_f = sum(f for f, _ in test) / len(test)
        bins = ratio_bins(train)
        frac = CURRENT_FRAC[stat]
        g = fit_gamma(train)
        shared = common_ratio_support(test, bins)
        excluded = [f for f, _ in test if not any(lo <= f < hi for lo, hi in bins)]
        paired = {"holdout_n": len(shared), "excluded_n": len(excluded),
                  "excluded_forecast_range": [min(excluded), max(excluded)] if excluded else None,
                  "retained_forecast_range": [min(f for f, _ in shared), max(f for f, _ in shared)] if shared else None,
                  "supported_bins": [{"lo": lo, "hi": hi, "train_n": len(v)} for (lo, hi), v in sorted(bins.items())]}
        if shared:
            paired["week_bootstrap"] = paired_week_bootstrap([(s, w, f, y) for s, st, f, y, w in fc if st == stat and s in ho], bins, frac)
            paired["power_normal_week_bootstrap"] = paired_week_bootstrap([(s, w, f, y) for s, st, f, y, w in fc if st == stat and s in ho], bins, frac, power=(a_, b_))
            paired.update({
                "fixed_frac": evaluate(shared, lambda f: frac * f),
                "power_law_normal": evaluate(shared, lambda f: a_ * f ** b_),
                "empirical_ratio": evaluate(shared, bins=bins),
                "gamma": evaluate(shared, gamma=g),
            })
        report["stats"][stat] = {
            "train_n": len(train), "holdout_n": len(test), "common_support": paired,
            "holdout_mean_forecast": round(mean_f, 2), "holdout_mae": round(mae, 2), "holdout_rmse": round(rmse, 2),
            "holdout_signed_bias_y_minus_f": round(sum(y - f for f, y in test) / len(test), 2),
            "current_frac": frac, "implied_frac_at_mean": round(rmse / mean_f, 3),
            "power_fit": {"a": round(a_, 4), "b": round(b_, 4)},
            "fixed_frac": evaluate(test, lambda f: frac * f),
            "power_law_normal": evaluate(test, lambda f: a_ * f ** b_),
            "empirical_ratio": evaluate(test, bins=bins),
            "gamma_fit": {"mean_ratio": round(g[0], 4), "a": round(g[1], 4), "b": round(g[2], 4)},
            "gamma": evaluate(test, gamma=g),
        }
    js = json.dumps(report, indent=1)
    if a.out:
        open(a.out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
