import json, sys, itertools, math
import numpy as np
from nfl_game_model import load, qb_change_flags, walk_forward

games = qb_change_flags(load(sys.argv[1]))

def metrics(pairs, use=lambda g, p: (p["margin"], p["total"])):
    am, at, pm, pt, mm, mt = [], [], [], [], [], []
    for g, p in pairs:
        m, t = use(g, p)
        am.append(g["home_score"] - g["away_score"]); at.append(g["home_score"] + g["away_score"])
        pm.append(m); pt.append(t); mm.append(g["spread_line"]); mt.append(g["total_line"])
    am, at, pm, pt, mm, mt = map(np.array, (am, at, pm, pt, mm, mt))
    slope = float(np.polyfit(pm, am, 1)[0]) if np.std(pm) > 1e-9 else None
    return {"n": len(am), "margin_mae": float(np.mean(abs(am - pm))), "total_mae": float(np.mean(abs(at - pt))),
            "margin_rmse": float(np.sqrt(np.mean((am - pm) ** 2))), "total_rmse": float(np.sqrt(np.mean((at - pt) ** 2))),
            "margin_slope": slope, "proj_margin_sd": float(np.std(pm)), "market_margin_sd": float(np.std(mm)),
            "share_within_3": float(np.mean(abs(pm) <= 3)), "market_share_within_3": float(np.mean(abs(mm) <= 3))}

CFGS = {"points_only": dict(use_qb=False, use_rest=False, use_weather=False),
        "full": dict(use_qb=True, use_rest=True, use_weather=True)}
grid = list(itertools.product([60, 120, 240, 400], [3, 8, 20, 50]))

def score(pairs):
    m = metrics(pairs); return m["margin_mae"] + m["total_mae"]

results = {"data_rows": len(games), "split": {"tune": "2018-2020", "test": "2021-2025 (untouched until final)"}}
best = {}
for name, base in CFGS.items():
    tried = []
    for hl, rg in grid:
        cfg = dict(base, half_life_days=hl, ridge=rg)
        tried.append(((hl, rg), score(walk_forward(games, cfg, 2018, 2020))))
    (hl, rg), s = min(tried, key=lambda x: x[1])
    best[name] = dict(base, half_life_days=hl, ridge=rg)
    results.setdefault("tuning", {})[name] = {"best": [hl, rg], "val_mae_sum": s,
                                              "grid": [[a, b, v] for (a, b), v in tried]}
# blend weight chosen on validation only
val = walk_forward(games, best["full"], 2018, 2020)
ws = np.linspace(0, 1, 21)
def blend(w): return lambda g, p: (w * p["margin"] + (1 - w) * g["spread_line"], w * p["total"] + (1 - w) * g["total_line"])
bw_m = min(ws, key=lambda w: metrics(val, blend(w))["margin_mae"])
bw_t = min(ws, key=lambda w: metrics(val, lambda g, p: (0, w * p["total"] + (1 - w) * g["total_line"]))["total_mae"])
results["blend_weight_model"] = {"margin": float(bw_m), "total": float(bw_t)}

# ---- single final test on 2021-2025 ----
test = {k: walk_forward(games, c, 2021, 2025) for k, c in best.items()}
keys = {(g["game_id"]) for g, _ in test["full"]} & {g["game_id"] for g, _ in test["points_only"]}
for k in test: test[k] = [(g, p) for g, p in test[k] if g["game_id"] in keys]
mean_m = np.mean([g["home_score"] - g["away_score"] for g in games if g["season"] < 2021])
mean_t = np.mean([g["home_score"] + g["away_score"] for g in games if g["season"] < 2021])
T = test["full"]
results["test"] = {
    "league_average": metrics(T, lambda g, p: (0.0 if g["neutral"] else mean_m, mean_t)),
    "points_only_model": metrics(test["points_only"]),
    "full_model_qb_rest_weather": metrics(T),
    "closing_market": metrics(T, lambda g, p: (g["spread_line"], g["total_line"])),
    "blend_val_weights": metrics(T, lambda g, p: (bw_m * p["margin"] + (1 - bw_m) * g["spread_line"],
                                                  bw_t * p["total"] + (1 - bw_t) * g["total_line"])),
    "blend_30_70": metrics(T, blend(0.3)),
}
# QB-change subset: does the adjustment help where it fires?
sub = [i for i, (g, _) in enumerate(T) if g["home_qb_new"] or g["away_qb_new"]]
results["test"]["qb_change_games"] = {
    "n": len(sub),
    "points_only": metrics([test["points_only"][i] for i in sub]),
    "full": metrics([T[i] for i in sub]),
    "market": metrics([T[i] for i in sub], lambda g, p: (g["spread_line"], g["total_line"])),
}
# coefficients from the last fit (for interpretation)
from nfl_game_model import Model
import datetime as dt
last = max(g["day"] for g in games) + 1
m = Model(best["full"]).fit([g for g in games if g["season"] >= 2023], last)
n = len(m.teams); b = m.beta[2 * n:]
results["final_fit_coefficients_points_per_team_score"] = {
    "home_field_half": float(b[0]), "own_qb_new": float(b[1]), "opp_qb_new": float(b[2]),
    "rest_adv_per_7_days": float(b[3]), "wind_per_10mph_over_10": float(b[4]), "cold_per_20F_under_40": float(b[5])}
results["best_cfg"] = best
json.dump(results, open(sys.argv[2], "w"), indent=2)
print(json.dumps(results["test"], indent=1)[:4000])
print(results["blend_weight_model"], results["final_fit_coefficients_points_per_team_score"], best)
