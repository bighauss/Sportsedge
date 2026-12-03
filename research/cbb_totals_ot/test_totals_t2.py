import os, sys, math
from datetime import date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import totals_t2 as t2


def test_otmix_cdf_is_valid_and_mean_preserving():
    prm = dict(ot=(18.0, 6.0, 15.0), skew=0.0, emp=None)
    sf, cdf = t2.dist_fns("OTMIX", 140.0, 16.0, prm, mu_m=0.0, sd_m=10.0)
    xs = np.linspace(60, 230, 3401); c = np.array([cdf(x) for x in xs])
    assert np.all(np.diff(c) >= -1e-12) and c[0] < 1e-6 and c[-1] > 1 - 1e-6
    mean = float(np.sum(np.diff(c) * (xs[1:] + xs[:-1]) / 2))
    assert abs(mean - 140.0) < 0.05


def test_otmix_pi_shrinks_for_lopsided_games():
    prm = dict(ot=(18.0, 6.0, 15.0), skew=0.0, emp=None)
    _, c_close = t2.dist_fns("OTMIX", 140.0, 16.0, prm, mu_m=0.0, sd_m=10.0)
    _, c_blow = t2.dist_fns("OTMIX", 140.0, 16.0, prm, mu_m=25.0, sd_m=10.0)
    # lopsided game -> almost no OT mass -> right tail thinner
    assert c_blow(175) > c_close(175)


def test_emp_matches_sample():
    zs = np.sort(np.array([-1.0, 0.0, 1.0, 2.0]))
    sf, cdf = t2.dist_fns("EMP", 100.0, 10.0, dict(emp=zs, ot=None, skew=0.0))
    assert cdf(100.0) == 0.5 and sf(115.0) == 0.25


def test_rolling_params_prior_only_and_tce():
    items = []
    rng = np.random.default_rng(1)
    for k in range(100):
        d = date(2025, 1, 1) + timedelta(days=k)
        items += [(d, f"{k}-{j}", float(rng.normal()), j == 0, 1.0) for j in range(25)]
    a = t2.rolling_params(items)
    b = t2.rolling_params([(d, i, r * (100 if d >= date(2025, 3, 1) else 1), o, s) for d, i, r, o, s in items])
    for d, i, *_ in items:
        if d < date(2025, 3, 1):
            assert a[i]["skew"] == b[i]["skew"]
    assert t2.tce(np.linspace(0.0005, 0.9995, 2000)) < 0.002
