"""WD1 pure functions (pre-registered in PREREGISTRATION.md). PAPER / 0u / NON_COUNTED."""
import math

BINS = 10
MIN_PRIOR = 200


def logit(p, eps=1e-6):
    p = min(1 - eps, max(eps, p))
    return math.log(p / (1 - p))


def sigmoid(x):
    return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))


def murphy(ps, ys, bins=BINS):
    """Brier = REL - RES + UNC with equal-count bins on ps (within-bin variance term ignored, as standard)."""
    n = len(ps)
    if n == 0:
        raise ValueError("EMPTY")
    pairs = sorted(zip(ps, ys))
    ybar = sum(ys) / n
    rel = res = 0.0
    for b in range(bins):
        ch = pairs[b * n // bins:(b + 1) * n // bins]
        if not ch:
            continue
        pk = sum(p for p, _ in ch) / len(ch)
        ok = sum(y for _, y in ch) / len(ch)
        rel += len(ch) * (pk - ok) ** 2
        res += len(ch) * (ok - ybar) ** 2
    return {"rel": rel / n, "res": res / n, "unc": ybar * (1 - ybar)}


def fit_platt(xs, ys, ridge=1e-3, iters=50):
    """Logistic y ~ a + b*x by Newton with a small ridge on (a, b-1) shrinking toward the identity."""
    a, b = 0.0, 1.0
    for _ in range(iters):
        ga = gb = haa = hab = hbb = 0.0
        for x, y in zip(xs, ys):
            p = sigmoid(a + b * x)
            w = p * (1 - p)
            ga += p - y; gb += (p - y) * x
            haa += w; hab += w * x; hbb += w * x * x
        ga += ridge * a; gb += ridge * (b - 1); haa += ridge; hbb += ridge
        det = haa * hbb - hab * hab
        if det <= 0:
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a -= da; b -= db
        if abs(da) + abs(db) < 1e-9:
            break
    return a, b


def walk_recal(rows, key="p_model"):
    """rows: dicts with day, mk, y, key. Adds p_recal using Platt fitted on strictly earlier days of the same market."""
    days = sorted({r["day"] for r in rows})
    for mk in sorted({r["mk"] for r in rows}):
        R = [r for r in rows if r["mk"] == mk]
        for d in days:
            prior = [r for r in R if r["day"] < d]
            if len(prior) < MIN_PRIOR:
                a, b = 0.0, 1.0
            else:
                a, b = fit_platt([logit(r[key]) for r in prior], [r["y"] for r in prior])
            for r in R:
                if r["day"] == d:
                    r["p_recal"] = sigmoid(a + b * logit(r[key])); r["platt"] = (round(a, 4), round(b, 4))
    return rows


def pmf_mean_var(pmf):
    m = sum(k * p for k, p in enumerate(pmf))
    return m, sum((k - m) ** 2 * p for k, p in enumerate(pmf))


def dispersion_ratio(items):
    """items: (pmf, y). mean squared error about pmf mean / mean pmf variance."""
    se = vv = 0.0
    for pmf, y in items:
        m, v = pmf_mean_var(pmf)
        se += (y - m) ** 2; vv += v
    return se / vv if vv > 0 else float("nan")
