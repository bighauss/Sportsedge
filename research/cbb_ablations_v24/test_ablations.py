import os, sys
from datetime import date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_ablations as ra


def _rows(n_days, seed, signal):
    rng = np.random.default_rng(seed); R = []
    for k in range(n_days):
        d = date(2025, 1, 1) + timedelta(days=k)
        for j in range(30):
            x = rng.normal(); mk = rng.normal(0, 8); model = mk + rng.normal(0, 3)
            act = mk + signal * x + rng.normal(0, 10)
            R.append(dict(g=dict(id=f"{k}-{j}", d=d, utc=f"{d}T{j:02d}", neutral=False, season=2025), market=mk, model=model, actual=act, x=x, book="DraftKings"))
    return R


def test_ridge_walk_uses_only_prior_days():
    R = _rows(60, 1, 0.0)
    a = ra.ridge_walk(R, "x", date(2025, 1, 25))
    R2 = [dict(r, actual=r["actual"] + (100 if r["g"]["d"] >= date(2025, 2, 10) else 0)) for r in R]
    b = ra.ridge_walk(R2, "x", date(2025, 1, 25))
    early = [i for i in a if i.split("-")[0].isdigit() and int(i.split("-")[0]) < 40]
    assert early and all(abs(a[i] - b[i]) < 1e-9 for i in early)


def test_verdict_rejects_without_beating_dk_and_accepts_real_signal():
    for signal, want in ((0.0, "REJECT"), (4.0, "ACCEPT")):
        R = _rows(120, 2, signal)
        preds = {"DK": None, "B0": ra.ridge_walk(R, None, date(2025, 1, 25)), "v23ckpt": ra.ridge_walk(R, None, date(2025, 1, 25)),
                 "E9": ra.ridge_walk(R, "x", date(2025, 1, 25))}
        res = ra.evaluate(R, preds, {"S1": lambda r: True})
        assert ra.verdict(res, "E9", "S1", []) == want
