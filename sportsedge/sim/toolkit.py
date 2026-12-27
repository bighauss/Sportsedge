"""Statistics every sport uses on draws, projections and graded rows. PAPER / 0u, research only.

Simulation:   needed_draws, split_half, seed_stability
Dependence:   effective_n
Distribution: pit, pit_check, crps
Calibration:  calibration_curve, calibration_line
Shrinkage:    shrink_normal, shrink_rate (empirical Bayes, one level per group)
Drift:        cusum_threshold, cusum
Correlation:  correlation_check
Returns:      attribute, drawdown

Existing tools stay where they are: research/shared_bootstrap.py (block bootstrap),
sportsedge/sim/evaluate.py (scoring, Holm, FDR, ablation), research/backtest_harness (CSV harness).
"""
from __future__ import annotations

import math

import numpy as np

from research.shared_bootstrap import mean_difference

Z95 = 1.959963984540054


def _arr(x, name="VALUES"):
    a = np.asarray(x, dtype=float)
    if a.ndim != 1 or not len(a) or not np.isfinite(a).all():
        raise ValueError("INVALID_" + name)
    return a


def _phi(z):
    return .5 * math.erfc(-z / math.sqrt(2))


# -- Monte Carlo ------------------------------------------------------------------------------------
def needed_draws(p, target_se):
    """Draws so that a simulated probability p has standard error target_se."""
    if not 0 < p < 1 or not target_se > 0:
        raise ValueError("INVALID_TARGET")
    return math.ceil(p * (1 - p) / target_se ** 2 - 1e-9)


def split_half(values):
    """First against second half of one per-draw column (a 0/1 win column or a stat). |z| > 3 means the
    draws are not one stable sample (e.g. an engine whose state leaks from draw to draw)."""
    v = _arr(values)
    a, b = v[:len(v) // 2], v[len(v) // 2:]
    if len(a) < 30:
        raise ValueError("TOO_FEW_DRAWS")
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    d = a.mean() - b.mean()
    return {"first": a.mean(), "second": b.mean(), "z": d / se if se else 0.0 if d == 0 else math.inf,
            "mc_se": float(v.std(ddof=1) / math.sqrt(len(v)))}


def seed_stability(estimates, mc_se):
    """Do runs that differ only by seed scatter as much as their Monte Carlo error says?
    ratio near 1 is right; far above 1 means mc_se is understated (draws not independent)."""
    e = _arr(estimates)
    if len(e) < 3 or not mc_se > 0:
        raise ValueError("THREE_SEEDS_REQUIRED")
    k = len(e) - 1
    ratio = e.var(ddof=1) / mc_se ** 2
    z = (ratio ** (1 / 3) - (1 - 2 / (9 * k))) / math.sqrt(2 / (9 * k))      # Wilson-Hilferty chi-square tail
    return {"seeds": len(e), "sd": float(e.std(ddof=1)), "mc_se": mc_se, "variance_ratio": float(ratio),
            "p_value": 1 - _phi(z)}


# -- dependence -------------------------------------------------------------------------------------
def effective_n(values, blocks):
    """Independent rows this sample is worth for its mean: n x (iid variance / block-robust variance).
    Capped at n: a sample cannot be credited with more rows than it has."""
    v = _arr(values)
    if len(blocks) != len(v):
        raise ValueError("BLOCKS_NOT_ALIGNED")
    sums = {}
    for b, r in zip(blocks, v - v.mean()):
        sums[b] = sums.get(b, 0.0) + r
    g, n = len(sums), len(v)
    if g < 5:
        return {"n": n, "blocks": g, "n_eff": None, "state": "INSUFFICIENT_BLOCKS"}
    robust = sum(s * s for s in sums.values()) / n ** 2 * g / (g - 1)
    iid = v.var(ddof=1) / n
    eff = n if robust == 0 else min(n, n * iid / robust)
    return {"n": n, "blocks": g, "n_eff": eff, "design_effect": n / eff if eff else None,
            "state": "EXPLORATORY_FEW_BLOCKS" if g < 30 else "RESEARCH_ONLY"}


# -- distributions ----------------------------------------------------------------------------------
def pit(sample, actual, u):
    """Randomised probability integral transform of one result under simulated draws; u in [0, 1).
    Uniform when the simulation is right. Ties carry the randomisation, so counts work too."""
    s = np.asarray(sample)
    if not s.size or not 0 <= u < 1:
        raise ValueError("INVALID_PIT_INPUT")
    n = s.size + 1
    return float(((s < actual).sum() + u * ((s == actual).sum() + 1)) / n)


def pit_check(values, blocks, *, tails=(.05, .10), reps=2000, seed=7):
    """Tail and spread check of PIT values with whole-block intervals.
    Too much mass in both tails: draws too narrow. Too little: too wide."""
    v = _arr(values, "PIT")
    if (v < 0).any() or (v > 1).any() or len(blocks) != len(v):
        raise ValueError("INVALID_PIT")

    def boot(x):
        d = {}
        for b, y in zip(blocks, x):
            d.setdefault(b, []).append(float(y))
        return mean_difference(d, reps=reps, seed=seed, block_unit="block")
    out = {"n": len(v), "mean": boot(v), "spread": boot(12 * (v - .5) ** 2), "tails": []}
    for t in tails:
        out["tails"].append({"nominal": t, "low": boot(v < t), "high": boot(v > 1 - t)})
    ci = out["spread"]["ci95"]
    out["verdict"] = ("INSUFFICIENT_BLOCKS" if ci is None else "DRAWS_TOO_NARROW" if ci[0] > 1 else
                      "DRAWS_TOO_WIDE" if ci[1] < 1 else "NO_SPREAD_PROBLEM_FOUND")
    return out


def crps(sample, actual):
    """Continuous ranked probability score of simulated draws (lower is better, in the stat's units)."""
    s = np.sort(_arr(sample))
    n = len(s)
    spread = float((s * (2 * np.arange(1, n + 1) - n - 1)).sum()) * 2 / (n * n)
    return float(np.abs(s - actual).mean() - spread / 2)


# -- calibration ------------------------------------------------------------------------------------
def calibration_curve(p, won, blocks, *, bins=10, reps=2000, seed=7):
    """Equal-count bins with a block-bootstrap interval on observed minus predicted."""
    p, y = _arr(p, "PROBABILITY"), np.asarray(won, dtype=float)
    if (p < 0).any() or (p > 1).any() or len(y) != len(p) or not np.isin(y, (0, 1)).all() or len(blocks) != len(p):
        raise ValueError("INVALID_ROW")
    out = []
    for idx in np.array_split(np.argsort(p, kind="stable"), min(bins, len(p))):
        d = {}
        for i in idx:
            d.setdefault(blocks[i], []).append(float(y[i] - p[i]))
        gap = mean_difference(d, reps=reps, seed=seed, block_unit="block")
        out.append({"n": len(idx), "lo": float(p[idx[0]]), "hi": float(p[idx[-1]]), "pred": float(p[idx].mean()),
                    "obs": float(y[idx].mean()), "gap": gap["mean"], "gap_ci95": gap["ci95"]})
    return out


def calibration_line(p, won, *, iters=50):
    """(intercept, slope) of logit(P(win)) on logit(p). Slope below 1: probabilities too extreme."""
    p, y = np.clip(_arr(p, "PROBABILITY"), 1e-6, 1 - 1e-6), np.asarray(won, dtype=float)
    x = np.column_stack([np.ones(len(p)), np.log(p / (1 - p))])
    if y.min() == y.max() or np.ptp(x[:, 1]) == 0:
        raise ValueError("CALIBRATION_NOT_IDENTIFIED")
    b = np.array([0.0, 1.0])
    for _ in range(iters):
        q = 1 / (1 + np.exp(-(x @ b)))
        step = np.linalg.solve((x * (q * (1 - q))[:, None]).T @ x, x.T @ (y - q))
        b = b + step
        if np.abs(step).max() < 1e-10:
            return float(b[0]), float(b[1])
    raise ValueError("CALIBRATION_DID_NOT_CONVERGE")


# -- empirical Bayes --------------------------------------------------------------------------------
def shrink_normal(means, variances, groups=None):
    """Pull noisy unit means toward their group mean by how noisy each is.
    variances: sampling variance of each mean. The between-unit variance is the Paule-Mandel
    estimate, separately for each group. Returns (posterior mean, posterior sd, prior by group)."""
    m, v = _arr(means, "MEANS"), _arr(variances, "VARIANCES")
    groups = ["all"] * len(m) if groups is None else list(groups)
    if len(v) != len(m) or len(groups) != len(m) or (v <= 0).any():
        raise ValueError("INVALID_SHRINKAGE_INPUT")
    post, sd, prior = np.empty(len(m)), np.empty(len(m)), {}
    for g in dict.fromkeys(groups):
        i = np.array([x == g for x in groups])
        if i.sum() < 3:
            raise ValueError("GROUP_TOO_SMALL:" + str(g))
        a, s = m[i], v[i]

        def excess(t):
            w = 1 / (s + t)
            mu = (w * a).sum() / w.sum()
            return (w * (a - mu) ** 2).sum() - (len(a) - 1)
        lo, hi = 0.0, max(float(a.var(ddof=1)), 1e-12)
        while excess(hi) > 0:
            hi *= 2
        if excess(0.0) <= 0:
            hi = 0.0
        while hi - lo > 1e-12 * max(1.0, hi):
            mid = (lo + hi) / 2
            if mid in (lo, hi):
                break
            lo, hi = (mid, hi) if excess(mid) > 0 else (lo, mid)
        w = 1 / (s + hi)
        mu = (w * a).sum() / w.sum()
        keep = hi / (hi + s)
        post[i] = keep * a + (1 - keep) * mu
        sd[i] = np.sqrt(keep * s + (1 - keep) ** 2 / w.sum())
        prior[g] = {"mean": float(mu), "between_sd": math.sqrt(hi), "units": int(i.sum())}
    return post, sd, prior


def shrink_rate(successes, trials):
    """Beta-binomial empirical Bayes for a rate (catch, 3-point, strikeout). Returns
    (posterior rate, prior mean, prior strength in trials). Strength is inf when units show no real spread."""
    k, n = _arr(successes, "SUCCESSES"), _arr(trials, "TRIALS")
    if len(k) != len(n) or len(k) < 3 or (n <= 0).any() or (k < 0).any() or (k > n).any():
        raise ValueError("INVALID_SHRINKAGE_INPUT")
    mu = k.sum() / n.sum()
    if not 0 < mu < 1:
        return np.full(len(k), mu), float(mu), math.inf
    # Method of moments on the weighted spread (Kleinman 1973).
    s = (n * (k / n - mu) ** 2).sum()
    size, units = n.sum(), len(k)
    rho = (s / (mu * (1 - mu)) - (units - 1)) / (size - (n ** 2).sum() / size - (units - 1))
    if rho <= 0:
        return np.full(units, mu), float(mu), math.inf
    strength = 1 / min(rho, 1 - 1e-9) - 1
    return (k + strength * mu) / (n + strength), float(mu), float(strength)


# -- drift ------------------------------------------------------------------------------------------
def _cusum_paths(z, k):
    """(up, down) one-sided CUSUM at every step of the last axis."""
    up = dn = np.zeros(z.shape[:-1])
    ups, dns = np.empty(z.shape), np.empty(z.shape)
    for t in range(z.shape[-1]):
        up = np.maximum(0, up + z[..., t] - k)
        dn = np.maximum(0, dn - z[..., t] - k)
        ups[..., t], dns[..., t] = up, dn
    return ups, dns


def cusum_threshold(reference, horizon, *, k=.25, false_alarm=.05, reps=4000, seed=7):
    """Alarm level with the stated chance of any false alarm in `horizon` rows. Both the reference and
    the monitored rows are resampled from the reference, so the error in its mean and sd is priced in.
    Give one value per independent block (e.g. the game mean), not one per prop."""
    r = _arr(reference, "REFERENCE")
    if len(r) < 30 or horizon < 1 or not 0 < false_alarm < 1 or r.std() == 0:
        raise ValueError("INVALID_DRIFT_SETUP")
    rng = np.random.default_rng(seed)
    ref = rng.choice(r, (reps, len(r)))
    z = (rng.choice(r, (reps, horizon)) - ref.mean(axis=1)[:, None]) / ref.std(axis=1, ddof=1)[:, None]
    return float(np.quantile(np.maximum(*_cusum_paths(z, k)).max(axis=1), 1 - false_alarm))


def cusum(reference, monitored, threshold, *, k=.25):
    """Two-sided CUSUM on residuals (actual - predicted) against the reference period."""
    r, m = _arr(reference, "REFERENCE"), _arr(monitored, "MONITORED")
    z = (m - r.mean()) / r.std(ddof=1)
    up, dn = _cusum_paths(z, k)
    path = np.maximum(up, dn)
    hit = np.flatnonzero(path > threshold)
    return {"alarm": bool(len(hit)), "first_alarm_index": int(hit[0]) if len(hit) else None,
            "direction": None if not len(hit) else "UP" if up[hit[0]] > dn[hit[0]] else "DOWN",
            "peak": float(path.max()), "threshold": threshold, "path": path}


# -- correlation ------------------------------------------------------------------------------------
def correlation_check(simulated, x_resid, y_resid):
    """Simulated correlation (one per game, or one number) against history. History must be residuals
    (actual minus that game's projection), one pair per game: raw values mix in how games differ."""
    s, x, y = _arr(np.atleast_1d(simulated), "SIMULATED"), _arr(x_resid), _arr(y_resid)
    if len(x) != len(y) or len(x) < 10 or np.ptp(x) == 0 or np.ptp(y) == 0:
        raise ValueError("INVALID_HISTORY")
    r = float(np.corrcoef(x, y)[0, 1])
    z, h = math.atanh(max(min(r, .999999), -.999999)), Z95 / math.sqrt(len(x) - 3)
    ci = (math.tanh(z - h), math.tanh(z + h))
    sim = float(s.mean())
    return {"simulated": sim, "historical": r, "ci95": ci, "n": len(x),
            "verdict": "CONSISTENT" if ci[0] <= sim <= ci[1] else "SIMULATED_TOO_LOW" if sim < ci[0] else "SIMULATED_TOO_HIGH"}


# -- returns ----------------------------------------------------------------------------------------
def attribute(rows, *, block, by=None, reps=2000, seed=7):
    """Split flat-stake profit into three parts that add up exactly, per row and in total:
      vig      q * dec - 1        what the no-vig market says the bet costs
      claimed  (p - q) * dec      the edge the model claimed
      surprise (won - p) * dec    what happened against the model's own number
    claimed + surprise = the edge actually realised against the market. rows: p, p_dk, dec, won, block
    key; pushes and voids already removed. `by` names a row key to split on."""
    if not rows:
        return {}
    groups = {}
    for r in rows:
        if not (0 <= r["p"] <= 1 and 0 < r["p_dk"] < 1 and r["dec"] > 1 and r["won"] in (True, False)):
            raise ValueError("INVALID_ROW")
        groups.setdefault(r[by] if by else "all", []).append(r)
    out = {}
    for g, rs in groups.items():
        parts = {"vig": lambda r: r["p_dk"] * r["dec"] - 1, "claimed": lambda r: (r["p"] - r["p_dk"]) * r["dec"],
                 "surprise": lambda r: (r["won"] - r["p"]) * r["dec"],
                 "realised_vs_market": lambda r: (r["won"] - r["p_dk"]) * r["dec"],
                 "roi": lambda r: r["won"] * r["dec"] - 1}
        res = {"n": len(rs)}
        for name, f in parts.items():
            d = {}
            for r in rs:
                d.setdefault(r[block], []).append(f(r))
            b = mean_difference(d, reps=reps, seed=seed, block_unit=block)
            res[name] = {"mean": b["mean"], "ci95": b["ci95"]}
        res["blocks"] = b["blocks"]
        out[g] = res
    return out


def drawdown(profits):
    """Largest peak-to-trough fall of a chronological profit series, and where it was."""
    eq = np.concatenate([[0.0], np.cumsum(_arr(profits, "PROFITS"))])
    fall = np.maximum.accumulate(eq) - eq
    end = int(fall.argmax())
    return {"max_drawdown": float(fall[end]), "peak_index": int(eq[:end + 1].argmax()), "trough_index": end,
            "final": float(eq[-1])}


