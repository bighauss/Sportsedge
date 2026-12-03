import os, sys, math
from datetime import date
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import diagnose_ml_edges as d


def _tab(n, seed, overconf=0.0):
    """synthetic games: outcome drawn from the MARKET probability; model = market logit + noise (+ optional overconfidence)."""
    rng = np.random.default_rng(seed); tab = []
    for i in range(n):
        lq = rng.normal(0, 1.2); q = 1 / (1 + math.exp(-lq))
        lp = lq * (1 + overconf) + rng.normal(0, 0.6); p = 1 / (1 + math.exp(-lp))
        won = rng.random() < q
        def am(pr):  # fair-ish price with 4.5% vig
            pr = min(max(pr * 1.0225, 0.01), 0.99)
            return round(-100 * pr / (1 - pr)) if pr >= 0.5 else round(100 * (1 - pr) / pr)
        cl = dict(spread_home=-lq * 5 or -0.5, ml_home=am(q), ml_away=am(1 - q), total=140.0)
        g = dict(id=str(i), d=date(2025, 1, 10), season=2025, neutral=False, conf=True, gp_home=12, gp_away=12,
                 odds={"BOOK": {"close": cl}})
        tab.append(dict(g=g, p=p, am=5 if won else -5))
    return tab


def test_logit_fit_recovers_coefficients():
    rng = np.random.default_rng(0); x = rng.normal(size=(20000, 2))
    y = (rng.random(20000) < 1 / (1 + np.exp(-(0.3 + 1.5 * x[:, 0] - 0.7 * x[:, 1])))).astype(float)
    w = d.logit_fit(x, y)
    assert abs(w[0] - 0.3) < 0.08 and abs(w[1] - 1.5) < 0.08 and abs(w[2] + 0.7) < 0.08


def test_noise_only_model_produces_fake_20pct_edges_that_track_market():
    """Mechanism behind the -18..-20% result: when the outcome follows the market and the model is market+noise,
    selecting EV>=20% picks noise; realised win rate tracks the market no-vig, not the model."""
    B = d.bets(_tab(20000, 1), "BOOK")
    s = d.summ([b for b in B if b["ev"] >= 0.20])
    assert s["n"] > 500
    assert s["model_p"] - s["win_rate"] > 0.08          # model claims far more than it wins
    assert abs(s["market_novig_p"] - s["win_rate"]) < 0.03  # market is right
    assert s["roi"] < 0


def test_disagreement_coefficient_near_zero_when_model_adds_nothing():
    c = d.calibration(d.games(_tab(20000, 2), "BOOK"))
    assert abs(c["disagreement_coef"]) < 0.08 and abs(c["market_slope"] - 1) < 0.1


def test_market_recalibrated_probability_removes_fake_edges():
    fix, coef = d.fit_market_recalibration(d.games(_tab(20000, 3), "BOOK"))
    assert abs(coef[2]) < 0.08
    B = d.bets(_tab(20000, 4), "BOOK", prob=fix)
    assert sum(b["ev"] >= 0.20 for b in B) == 0
