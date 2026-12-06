#!/usr/bin/env python3
"""CFB-only skewed player-prop distributions for the market-blind challenger (#565, #57 P0).

Replaces the symmetric ``PROP_SD_FRAC`` normal, which overstates P(over) at or below the
projection by 5-11 pts on the 2022-25 CFB holdout (research/prop_variance, branch
claude/cfb-prop-variance-skewed @ e1b7c220).

Families, fitted on CFB TRAIN seasons 2014-2021 only (cfbfastR-data caa61040); no NFL parameter:
  * pass_yds / rush_yds / rec_yds: zero-inflated gamma on R = Y / f. P(Y <= 0) = p0,
    R | Y > 0 ~ Gamma(k, theta), per forecast-size bin.
  * receptions: negative binomial with mean c * f and dispersion r.

The table below is copied verbatim from cfb_prop_skewed_2014_2021_vs_2022_2025.json and pinned
by ``PARAMS_SHA256``. A forecast outside every fitted bin is priced from the nearest fitted bin
and flagged EXTRAPOLATED_BIN; it is never dropped.

Known limits (not validated, PAPER / 0u / NON_COUNTED):
  * the fit used v1 forecasts (EWMA over realized-role-eligible games); #626 marks that eligibility
    as superseded, so the downside tail is probably understated. Refit on v2 before any use.
  * it was fit around EWMA forecasts, not ``M.project_prop`` means; the ratio shape is assumed to
    transfer to the challenger's mean.
  * MEAN-PRESERVING SHAPE ONLY: the fitted location (E[R] = (1-p0) k theta, 0.92-1.21 across
    bins; c for receptions) is a bias correction of the study's EWMA forecast, not of this
    challenger's mean, and jumps at bin edges (rec_yds f=49.9 -> 50.0 moved P(over at f) from
    0.50 to 0.36). Only the shape (p0, k; r) is used; theta is rescaled so E[Y] = mean and the
    negbin mean is the challenger mean. Calibrating the challenger's own location needs a fit on
    its own forecasts.
  * one frozen table; the holdout shows +1-2 pt season drift, so rolling refits are required.
Stdlib only.
"""
from __future__ import annotations
import hashlib, json, math

SCHEMA = "sportsedge-cfb-prop-skew-pricer-v1"
SOURCE = {"fit_branch": "claude/cfb-prop-variance-skewed", "fit_commit": "e1b7c220",
          "fit_file": "research/prop_variance/cfb_prop_skewed_2014_2021_vs_2022_2025.json",
          "train_seasons": [2014, 2021], "sport": "CFB", "nfl_parameters_used": False,
          "forecast_eligibility": "V1_REALIZED_ROLE_SUPERSEDED"}
SCALE_MODE = "MEAN_PRESERVING_SHAPE_ONLY"
EDGES = (0, 10, 25, 50, 100, 200, 1e9)

PARAMS = {
    "pass_yds": {"family": "zi_gamma", "bins": {
        "100-200": {"n": 2722, "p0": 0.0, "k": 5.3573, "theta": 0.2211},
        "200-1e+09": {"n": 5035, "p0": 0.0, "k": 7.0574, "theta": 0.1355}}},
    "rush_yds": {"family": "zi_gamma", "bins": {
        "10-25": {"n": 614, "p0": 0.0081, "k": 1.6988, "theta": 1.1559},
        "25-50": {"n": 7449, "p0": 0.0063, "k": 2.061, "theta": 0.6222},
        "50-100": {"n": 11043, "p0": 0.0038, "k": 2.319, "theta": 0.4267},
        "100-200": {"n": 2608, "p0": 0.0, "k": 3.1367, "theta": 0.2688}}},
    "rec_yds": {"family": "zi_gamma", "bins": {
        "10-25": {"n": 3355, "p0": 0.025, "k": 1.6046, "theta": 1.1185},
        "25-50": {"n": 13717, "p0": 0.0133, "k": 1.9105, "theta": 0.6357},
        "50-100": {"n": 11525, "p0": 0.0062, "k": 2.2914, "theta": 0.4019},
        "100-200": {"n": 1109, "p0": 0.0054, "k": 3.0039, "theta": 0.2543}}},
    "receptions": {"family": "negbin", "bins": {
        "0-10": {"n": 29737, "c": 1.0274, "r": 23.9702}}},
}
PARAMS_SHA256 = hashlib.sha256(json.dumps(PARAMS, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _bounds(key):
    lo, hi = key.split("-", 1)
    return float(lo), float(hi)


def select_bin(market, f):
    """(bin_key, params, flag). flag is None in-bin or 'EXTRAPOLATED_BIN' (nearest fitted bin)."""
    bins = PARAMS[market]["bins"]
    best, dist = None, None
    for key in sorted(bins, key=lambda k: _bounds(k)[0]):
        lo, hi = _bounds(key)
        if lo <= f < hi:
            return key, bins[key], None
        d = lo - f if f < lo else f - hi
        if dist is None or d < dist:
            best, dist = key, d
    return best, bins[best], "EXTRAPOLATED_BIN"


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


def nb_pmf(j, mu, r):
    return math.exp(math.lgamma(j + r) - math.lgamma(r) - math.lgamma(j + 1)
                    + r * math.log(r / (r + mu)) + j * math.log(mu / (r + mu)))


def nb_cdf(n, mu, r):
    if n < 0:
        return 0.0
    return min(1.0, sum(nb_pmf(j, mu, r) for j in range(int(n) + 1)))


def _theta(q):
    """Gamma scale rescaled so E[R] = 1 (mean-preserving; only p0 and k come from the fit)."""
    return 1.0 / ((1 - q["p0"]) * q["k"])


def _ycdf(dist, y):
    """P(Y <= y) for the yardage zi-gamma (continuous above zero)."""
    q, f = dist["params"], dist["mean"]
    if y < 0:
        return 0.0
    return q["p0"] + (1 - q["p0"]) * gamma_cdf(y / f, q["k"], _theta(q))


def describe(market, mean):
    """Distribution body fields (family, params, bin, flags) for a market-blind mean."""
    key, q, flag = select_bin(market, mean)
    fam = PARAMS[market]["family"]
    if fam == "zi_gamma":
        k, th, p0 = q["k"], _theta(q), q["p0"]
        m_r, v_r = k * th, k * th * th
        sd = mean * math.sqrt((1 - p0) * (v_r + m_r * m_r) - ((1 - p0) * m_r) ** 2)
    else:
        sd = math.sqrt(mean + mean * mean / q["r"])
    return {"family": f"cfb_{fam}_v1", "params": dict(q), "bin": key, "scale": SCALE_MODE,
            "flags": [flag] if flag else [], "params_sha256": PARAMS_SHA256, "sd": sd}


def threshold_probs(dist, threshold):
    """(p_over, p_push, p_under) for a distribution built by ``describe``."""
    t = float(threshold)
    if dist["family"] == "cfb_negbin_v1":
        q = dist["params"]; mu, r = dist["mean"], q["r"]
        if t.is_integer():
            below = nb_cdf(int(t) - 1, mu, r); push = nb_pmf(int(t), mu, r)
            return max(0.0, 1.0 - below - push), push, below
        under = nb_cdf(math.floor(t), mu, r)
        return 1.0 - under, 0.0, under
    if t.is_integer():
        lo, hi = _ycdf(dist, t - 0.5), _ycdf(dist, t + 0.5)
        return 1.0 - hi, hi - lo, lo
    under = _ycdf(dist, t)
    return 1.0 - under, 0.0, under
