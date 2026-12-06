"""DEV 2023-2025, descriptive only (no DK prices): game model vs nflverse closing line (NFLVERSE_NOT_DRAFTKINGS),
prop models' calibration. Run once after params are frozen."""
import json, math, sys
import leans as L

stats_paths, games_path, params_path, out = sys.argv[1].split(","), sys.argv[2], sys.argv[3], sys.argv[4]
P = json.load(open(params_path)); games = L.load_games(games_path)
G = P["game"]; res = []
for season in L.DEV:
    for week in range(3, 19):
        wk = [g for g in games if int(g["season"]) == season and int(g["week"]) == week and g["result"] != ""]
        if not wk:
            continue
        R = L.ridge_ratings(games, season, week, G["lam"])
        for g in wk:
            m, hp, ap = L.game_pred(R, g["home_team"], g["away_team"], g["location"] == "Neutral")
            res.append(dict(y=L.f(g["result"]), m=m, line=L.f(g["spread_line"]), t=L.f(g["total"]), tp=hp + ap,
                            tl=L.f(g["total_line"])))
mse = lambda k, key: sum((r["y" if k == "m" else "t"] - r[key]) ** 2 for r in res) / len(res)
ats = [r for r in res if r["y"] != r["line"]]
lean_cover = sum((r["m"] > r["line"]) == (r["y"] > r["line"]) for r in ats) / len(ats)
tot = [r for r in res if r["t"] != r["tl"]]
lean_tot = sum((r["tp"] > r["tl"]) == (r["t"] > r["tl"]) for r in tot) / len(tot)
out_d = dict(status="DEV_DESCRIPTIVE_NFLVERSE_LINES_NOT_DRAFTKINGS", n_games=len(res),
             margin_rmse_model=round(math.sqrt(mse("m", "m")), 3), margin_rmse_close_line=round(math.sqrt(mse("m", "line")), 3),
             total_rmse_model=round(math.sqrt(mse("t", "tp")), 3), total_rmse_close_line=round(math.sqrt(mse("t", "tl")), 3),
             lean_side_ats_hit=round(lean_cover, 4), lean_side_ats_n=len(ats), lean_side_total_hit=round(lean_tot, 4),
             lean_side_total_n=len(tot))
stats = L.load_stats(stats_paths); h = L.history(stats)
cal = {}
for model in ("ATD", "PASS_TD"):
    b = {}
    for pid, gs in h.items():
        for i, r in enumerate(gs):
            if r["season"] not in L.DEV or r["pos"] not in L.POSITIONS[model]:
                continue
            pr = gs[max(0, i - L.LAG):i]
            p = L.prop_prob(model, P["props"], pr, r["pos"], 0.5 if model == "ATD" else 1.5)
            if p is None:
                continue
            y = (r["td"] >= 1) if model == "ATD" else (r["ptd"] >= 2)
            k = min(9, int(p * 10)); c = b.setdefault(k, [0, 0.0, 0]); c[0] += 1; c[1] += p; c[2] += y
    cal[model + (" P(>=1)" if model == "ATD" else " P(over 1.5)")] = {f"{k/10:.1f}": dict(n=v[0], mean_p=round(v[1]/v[0], 3), hit=round(v[2]/v[0], 3)) for k, v in sorted(b.items())}
out_d["prop_calibration"] = cal
json.dump(out_d, open(out, "w"), indent=1); print(json.dumps(out_d, indent=1)[:1800])
