import os, sys, math
import numpy as np
from datetime import date, timedelta
from scipy.stats import skewnorm
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import totals_skew as ts


def test_moments_match():
    for g in (-0.6, 0.0, 0.35, 0.9):
        a, loc, scale = ts.skewnorm_params(140.0, 16.0, g)
        m, v, s = skewnorm.stats(a, loc, scale, moments="mvs")
        assert abs(m - 140) < 1e-6 and abs(math.sqrt(v) - 16) < 1e-6 and abs(s - g) < 1e-3


def test_zero_skew_equals_normal():
    assert abs(ts.p_over(141.5, 140, 16, 0.0) - ts.p_over(141.5, 140, 16)) < 1e-12


def test_positive_skew_lowers_p_over_near_mean():
    # right-skew with fixed mean: the median falls below the mean, so P(over a line at the mean) < 0.5
    assert ts.p_over(140, 140, 16, 0.4) < 0.5


def test_rolling_skew_uses_only_prior_days():
    rng = np.random.default_rng(0); items = []
    for k in range(120):
        d = date(2025, 1, 1) + timedelta(days=k)
        items += [(d, f"{k}-{j}", float(rng.gamma(2.0, 5.0))) for j in range(20)]
    a = ts.rolling_skew(items)
    items2 = [(d, i, r * (50 if d >= date(2025, 3, 1) else 1)) for d, i, r in items]
    b = ts.rolling_skew(items2)
    early = [i for d, i, _ in items if d < date(2025, 3, 1)]
    assert all(a[i] == b[i] for i in early)
