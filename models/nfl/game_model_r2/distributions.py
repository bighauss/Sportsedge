"""Fit margin/total distributions on 2015-2020, evaluate on 2021-2025 (PAPER)."""
import json, sys, math
import numpy as np
from statistics import NormalDist
from nfl_game_model import load, qb_change_flags, walk_forward
N = NormalDist()
games = qb_change_flags(load(sys.argv[1]))
cfg = json.load(open(sys.argv[2]))["best_cfg"]["full"]
tr = walk_forward(games, cfg, 2016, 2020)
te = walk_forward(games, cfg, 2021, 2025)

def resid(pairs, k):
    return np.array([(g["home_score"] - g["away_score"] - p["margin"]) if k == "m"
                     else (g["home_score"] + g["away_score"] - p["total"]) for g, p in pairs])
sd_m, sd_t = float(np.std(resid(tr, "m"))), float(np.std(resid(tr, "t")))
KEYS = (3, 7, 10, 14, 6, 4, 1)

def pmf(mu, sd, w):
    ks = np.arange(-70, 71)
    base = np.array([N.cdf((k + .5 - mu) / sd) - N.cdf((k - .5 - mu) / sd) for k in ks])
    base *= np.array([w.get(abs(k), 1.0) for k in ks])
    return dict(zip(ks.tolist(), (base / base.sum()).tolist()))

def fit_w(pairs):
    # ratio of observed frequency of |margin|==k to normal-implied frequency, on training only
    w = {}
    for k in KEYS:
        obs = np.mean([abs(g["home_score"] - g["away_score"]) == k for g, _ in pairs])
        exp = np.mean([pmf(p["margin"], sd_m, {})[k] + pmf(p["margin"], sd_m, {})[-k] for g, p in pairs[::5]])
        w[k] = float(max(0.5, obs / exp))
    return w

w = fit_w(tr)
def ll(pairs, w):
    return float(np.mean([-math.log(max(1e-12, pmf(p["margin"], sd_m, w)[g["home_score"] - g["away_score"]]))
                          for g, p in pairs]))
def push_rate(pairs, w, line_key="spread_line"):
    pred, act = [], []
    for g, p in pairs:
        L = g[line_key]
        if L != int(L): continue
        pred.append(pmf(p["margin"], sd_m, w)[int(L)])
        act.append(g["home_score"] - g["away_score"] == int(L))
    return {"n_integer_lines": len(act), "pred_push": float(np.mean(pred)), "actual_push": float(np.mean(act))}

out = {"sd_margin_fit_2016_2020": sd_m, "sd_total_fit_2016_2020": sd_t, "key_weights": w,
       "test_2021_2025": {"exact_margin_logloss_normal": ll(te, {}), "exact_margin_logloss_keyweighted": ll(te, w),
                          "push_normal": push_rate(te, {}), "push_keyweighted": push_rate(te, w),
                          "resid_sd_margin": float(np.std(resid(te, "m"))), "resid_sd_total": float(np.std(resid(te, "t")))}}
json.dump(out, open(sys.argv[3], "w"), indent=2); print(json.dumps(out, indent=1))
