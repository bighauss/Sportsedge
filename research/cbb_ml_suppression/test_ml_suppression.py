import os, sys, math, random
from datetime import date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ml_suppression as ms


def test_decide_rules():
    assert ms.decide(0.14, 0.12, 0.13, 700)[1] == "longshot"
    assert ms.decide(0.60, 0.30, 0.35, 200)[1] == "gap"
    assert ms.decide(0.52, 0.50, 0.49, -110)[1] == "shrunk_ev<=0"
    keep, why, ev = ms.decide(0.56, 0.52, 0.55, -105); assert keep and ev > 0


def test_rule_uses_only_prior_months_and_c0_before_min():
    random.seed(1); G = []
    for k in range(200):
        d = date(2025, 1, 1) + timedelta(days=k)
        for j in range(5):
            q = random.uniform(0.2, 0.8); p = min(max(q + random.gauss(0, 0.1), 0.02), 0.98)
            G.append(dict(d=d, q=q, p=p, y=float(random.random() < q)))
    out = ms.apply_rule(G)
    assert all(o["p_used"] == o["q"] for o in out if o["d"] < date(2025, 3, 1))  # <300 prior games before March
    G2 = [dict(g, y=1.0 - g["y"]) if g["d"] >= date(2025, 6, 1) else g for g in G]
    out2 = ms.apply_rule(G2)
    assert all(a["p_used"] == b["p_used"] for a, b in zip(out, out2) if a["d"] < date(2025, 7, 1))  # no lookahead within month


def test_fit_logit_recovers():
    rng = np.random.default_rng(0); X = rng.normal(size=(20000, 2)); w = np.array([0.1, 1.0, 0.0])
    y = (rng.random(20000) < 1 / (1 + np.exp(-(w[0] + X @ w[1:])))).astype(float)
    assert np.allclose(ms.fit_logit(X, y), w, atol=0.06)
