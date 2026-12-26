"""Line replay + recalibration: shared math (PAPER / 0u; no edge claim).

Row schema (one binary event per row; side = home / over):
  sport, market, gid (game cluster id), date (ISO game date, the split key), kickoff_utc,
  capture_utc (None for untimed provider archives), timing, key (line identity), line,
  p_dk (DK multiplicative no-vig P(side)), p_model (point-in-time model P(side) or None), y (1/0),
  x (numeric point-in-time features for the miss challenger), seg (segment labels).
Rows hold DK prices: they are written only to *_LOCAL* files outside the repository.
"""
import math
from collections import defaultdict

import numpy as np

EPS = 1e-6
SEED, BOOT = 20261226, 10000


def am_to_p(o):
    o = float(o)
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def novig2(a, b):
    """Multiplicative no-vig probability of side a from two American prices."""
    pa, pb = am_to_p(a), am_to_p(b)
    return pa / (pa + pb)


def clip(p):
    return min(max(float(p), EPS), 1 - EPS)


def logit(p):
    p = clip(p)
    return math.log(p / (1 - p))


def sigm(z):
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def ll(p, y):
    p = clip(p)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def brier(p, y):
    return (float(p) - y) ** 2


# ------------------------------------------------------------------ time ordering and dedupe
def pregame_last(rows):
    """Keep only captures strictly before kickoff; per line identity `key` return the LAST pregame
    capture (grading row, with `open_*` fields from the FIRST pregame capture) and the counts.
    Untimed archive rows (capture_utc None, timing UNTIMED_ARCHIVE) are kept as-is, one per key."""
    counts, groups = defaultdict(int), defaultdict(list)
    for r in rows:
        if r.get("capture_utc") is None:
            if r.get("timing") != "UNTIMED_ARCHIVE":
                counts["no_capture_time_dropped"] += 1
                continue
        elif r["kickoff_utc"] is None or r["capture_utc"] >= r["kickoff_utc"]:
            counts["captured_at_or_after_kickoff_dropped"] += 1
            continue
        groups[r["key"]].append(r)
    out = []
    for k, g in groups.items():
        g = sorted(g, key=lambda r: (r.get("capture_utc") or "", r.get("order", 0)))
        last, first = dict(g[-1]), g[0]
        last["n_snapshots"] = len(g)
        last["open_capture_utc"], last["open_p_dk"], last["open_line"] = first.get("capture_utc"), first["p_dk"], first.get("line")
        counts["duplicate_snapshots_superseded"] += len(g) - 1
        out.append(last)
    counts["graded_lines"] = len(out)
    return sorted(out, key=lambda r: (r["date"], r["gid"], r["key"])), dict(counts)


def chrono_cut(rows):
    """Median unique date: earlier half = date < cut (fit), later half = date >= cut (score)."""
    days = sorted({r["date"] for r in rows})
    return days[len(days) // 2]


def split(rows, cut):
    return [r for r in rows if r["date"] < cut], [r for r in rows if r["date"] >= cut]


# ------------------------------------------------------------------ inference
def cluster_boot(rows, vals, cluster="gid", reps=BOOT, seed=SEED):
    """Cluster percentile bootstrap of a row-weighted mean; one-sided p = share of resamples >= 0."""
    b = defaultdict(lambda: [0.0, 0])
    for r, v in zip(rows, vals):
        b[r[cluster]][0] += float(v); b[r[cluster]][1] += 1
    keys = sorted(b)
    if not keys:
        return {"n": 0}
    s = np.array([b[k][0] for k in keys]); n = np.array([b[k][1] for k in keys], float)
    est = float(s.sum() / n.sum())
    if len(keys) < 5:
        return {"mean": round(est, 5), "ci95": None, "p_one_sided": None, "n": int(n.sum()), "clusters": len(keys)}
    idx = np.random.default_rng(seed).integers(0, len(keys), (reps, len(keys)))
    bs = s[idx].sum(1) / n[idx].sum(1)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return {"mean": round(est, 5), "ci95": [round(float(lo), 5), round(float(hi), 5)],
            "p_one_sided": round(float((np.sum(bs >= 0) + 1) / (reps + 1)), 5),
            "n": int(n.sum()), "clusters": len(keys)}


def holm(pvals, alpha=0.05):
    """{name: p} -> {name: (adjusted p, reject)} Holm step-down."""
    order = sorted(pvals, key=lambda k: pvals[k])
    out, run, m = {}, 0.0, len(order)
    for i, k in enumerate(order):
        run = max(run, min(1.0, (m - i) * pvals[k]))
        out[k] = (round(run, 5), run < alpha)
    return out


# ------------------------------------------------------------------ challengers
def fit_blend(rows):
    """Per-market w in [0,1]: P = sigm(w logit(p_model) + (1-w) logit(p_dk)), grid-minimised log loss."""
    grid, out = [i / 100 for i in range(101)], {}
    for mk in sorted({r["market"] for r in rows}):
        g = [r for r in rows if r["market"] == mk]
        lm = np.array([logit(r["p_model"]) for r in g]); ld = np.array([logit(r["p_dk"]) for r in g])
        y = np.array([r["y"] for r in g])
        best = min(grid, key=lambda w: _ll_vec(w * lm + (1 - w) * ld, y))
        out[mk] = {"w_model": best, "n_fit": len(g)}
    return out


def apply_blend(p, r):
    w = p.get(r["market"], {"w_model": 0.0})["w_model"]
    return sigm(w * logit(r["p_model"]) + (1 - w) * logit(r["p_dk"]))


def _ll_vec(z, y):
    p = np.clip(1 / (1 + np.exp(-z)), EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def logistic(X, y, offset=None, lam=0.0, penalize_from=0, iters=50):
    """L2 logistic regression by Newton steps; columns before `penalize_from` are unpenalised."""
    X = np.asarray(X, float); y = np.asarray(y, float)
    off = np.zeros(len(y)) if offset is None else np.asarray(offset, float)
    b = np.zeros(X.shape[1]); P = np.eye(X.shape[1]) * lam
    P[:penalize_from, :penalize_from] = 0
    for _ in range(iters):
        z = X @ b + off
        p = 1 / (1 + np.exp(-z))
        g = X.T @ (p - y) + P @ b
        H = (X * (p * (1 - p))[:, None]).T @ X + P + 1e-9 * np.eye(len(b))
        step = np.linalg.solve(H, g)
        b -= step
        if np.max(np.abs(step)) < 1e-10:
            break
    return b


def fit_platt(rows):
    """Per-market Platt recalibration of the model alone: P = sigm(a + b logit(p_model))."""
    out = {}
    for mk in sorted({r["market"] for r in rows}):
        g = [r for r in rows if r["market"] == mk]
        X = np.array([[1.0, logit(r["p_model"])] for r in g]); y = [r["y"] for r in g]
        a, b = logistic(X, y)
        out[mk] = {"a": float(a), "b": float(b), "n_fit": len(g)}
    return out


def apply_platt(p, r):
    c = p.get(r["market"])
    return r["p_model"] if c is None else sigm(c["a"] + c["b"] * logit(r["p_model"]))


def miss_design(r, feats, mu=None, sd=None):
    """Features DK may under-weight: model-vs-DK logit gap plus the sport's point-in-time features."""
    v = [logit(r["p_model"]) - logit(r["p_dk"])] + [float(r["x"].get(f, 0.0) or 0.0) for f in feats]
    v = np.array(v)
    if mu is not None:
        v = (v - mu) / sd
    return np.concatenate([[1.0], v])


def fit_miss(rows, feats, lams=(1.0, 10.0, 100.0, 1000.0), folds=4):
    """Offset ridge logistic: logit P = logit(p_dk) + b0 + b . z(features). lambda by date-blocked CV
    inside the fit rows only (earlier dates train, next block validates)."""
    raw = np.array([miss_design(r, feats)[1:] for r in rows])
    mu, sd = raw.mean(0), raw.std(0)
    sd[sd == 0] = 1.0
    X = np.array([miss_design(r, feats, mu, sd) for r in rows]); y = np.array([r["y"] for r in rows])
    off = np.array([logit(r["p_dk"]) for r in rows])
    days = sorted({r["date"] for r in rows}); blocks = np.array_split(np.array(days), folds + 1)
    cv = {}
    for lam in lams:
        losses = []
        for k in range(1, folds + 1):
            tr = np.array([r["date"] < blocks[k][0] for r in rows]); va = np.array([r["date"] in set(blocks[k]) for r in rows])
            if tr.sum() < 30 or va.sum() < 10:
                continue
            b = logistic(X[tr], y[tr], off[tr], lam, penalize_from=1)
            losses.append(_ll_vec(X[va] @ b + off[va], y[va]) * va.sum())
        cv[lam] = sum(losses) / max(1, sum(1 for _ in losses)) if losses else float("inf")
    lam = min(cv, key=cv.get) if any(math.isfinite(v) for v in cv.values()) else max(lams)
    b = logistic(X, y, off, lam, penalize_from=1)
    return {"feats": list(feats), "mu": mu.tolist(), "sd": sd.tolist(), "lam": lam, "coef": b.tolist(),
            "cv": {str(k): (round(v, 4) if math.isfinite(v) else None) for k, v in cv.items()}, "n_fit": len(rows)}


def apply_miss(p, r):
    z = miss_design(r, p["feats"], np.array(p["mu"]), np.array(p["sd"])) @ np.array(p["coef"])
    return sigm(logit(r["p_dk"]) + float(z))


APPLY = {"BLEND": apply_blend, "MISS": apply_miss, "PLATT": apply_platt}


# ------------------------------------------------------------------ diagnosis
def compare(rows, cluster="gid"):
    """Model vs DK on the same rows: log loss, Brier, delta (model - DK; < 0 = model better) with CI."""
    if not rows:
        return {"n": 0}
    lm = [ll(r["p_model"], r["y"]) for r in rows]; ld = [ll(r["p_dk"], r["y"]) for r in rows]
    bm = [brier(r["p_model"], r["y"]) for r in rows]; bd = [brier(r["p_dk"], r["y"]) for r in rows]
    return {"n": len(rows), "games": len({r["gid"] for r in rows}),
            "ll_model": round(float(np.mean(lm)), 4), "ll_dk": round(float(np.mean(ld)), 4),
            "brier_model": round(float(np.mean(bm)), 4), "brier_dk": round(float(np.mean(bd)), 4),
            "d_ll_model_minus_dk": cluster_boot(rows, [a - b for a, b in zip(lm, ld)], cluster, reps=2000),
            "mean_p_model": round(float(np.mean([r["p_model"] for r in rows])), 3),
            "mean_p_dk": round(float(np.mean([r["p_dk"] for r in rows])), 3),
            "freq_y": round(float(np.mean([r["y"] for r in rows])), 3)}


def segments(rows, fields, cluster="gid", min_n=None):
    min_n = min_n or (40 if len(rows) >= 400 else 15)
    out = {}
    for f in fields:
        groups = defaultdict(list)
        for r in rows:
            if r["seg"].get(f) is not None:
                groups[r["seg"][f]].append(r)
        out[f] = {str(k): compare(g, cluster) for k, g in sorted(groups.items(), key=lambda kv: str(kv[0]))
                  if len(g) >= min_n}
    return out


def dk_calibration(rows, fields, cluster="gid", min_n=None):
    min_n = min_n or (40 if len(rows) >= 400 else 15)
    """Market calibration: observed frequency minus mean DK no-vig P(side), by segment and P bin."""
    def one(g):
        return {"n": len(g), "mean_p_dk": round(float(np.mean([r["p_dk"] for r in g])), 3),
                "freq": round(float(np.mean([r["y"] for r in g])), 3),
                "freq_minus_p": cluster_boot(g, [r["y"] - r["p_dk"] for r in g], cluster, reps=2000)}
    out = {"ALL": one(rows) if rows else {"n": 0}}
    for f in list(fields) + ["p_dk_bin"]:
        groups = defaultdict(list)
        for r in rows:
            k = (f"{min(int(r['p_dk'] * 10), 9) / 10:.1f}" if f == "p_dk_bin" else r["seg"].get(f))
            if k is not None:
                groups[k].append(r)
        out[f] = {str(k): one(g) for k, g in sorted(groups.items(), key=lambda kv: str(kv[0])) if len(g) >= min_n}
    return out


def movement(rows):
    """Open -> last pregame DK movement vs model agreement. DESCRIPTIVE ONLY (no CLV criterion)."""
    m = [r for r in rows if r.get("p_model") is not None and r.get("open_p_dk") is not None
         and abs(logit(r["p_dk"]) - logit(r["open_p_dk"])) > 1e-9]
    if not m:
        return {"n_moved": 0}
    agree = [(r["p_model"] - r["open_p_dk"]) * (r["p_dk"] - r["open_p_dk"]) > 0 for r in m]
    return {"n_moved": len(m), "share_moved_toward_model": round(float(np.mean(agree)), 3),
            "toward_model": cluster_boot(m, [1.0 * a - 0.5 for a in agree], reps=2000)}
