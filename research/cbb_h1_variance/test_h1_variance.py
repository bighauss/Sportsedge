import os, sys
from datetime import date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h1_variance as hv


def test_rolling_recovers_share_and_sd_prior_only():
    rng = np.random.default_rng(3); items = []
    for k in range(120):
        d = date(2025, 1, 1) + timedelta(days=k)
        for j in range(20):
            ft = rng.normal(140, 10); fm = rng.normal(0, 10)
            items.append((d, f"{k}-{j}", ft, 0.48 * ft + rng.normal(0, 9), fm, 0.5 * fm + rng.normal(0, 8)))
    r = hv.rolling(items)
    s_t, s_m, sd_t, sd_m = r[items[-1][1]]
    assert abs(s_t - 0.48) < 0.01 and abs(s_m - 0.5) < 0.03 and abs(sd_t - 9) < 0.5 and abs(sd_m - 8) < 0.5
    items2 = [(d, i, a, b + (999 if d >= date(2025, 3, 1) else 0), c, e) for d, i, a, b, c, e in items]
    r2 = hv.rolling(items2)
    assert all(r[i] == r2[i] for d, i, *_ in items if d < date(2025, 3, 1))
