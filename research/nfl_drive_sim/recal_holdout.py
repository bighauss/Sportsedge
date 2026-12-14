import sys, json, math, statistics as S
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import drive_sim as D, d2_fit_eval as F
games = D.load_games(__import__("os").environ["NFL_WH"], "2026-12-13T04:15:00Z", range(2019, 2027))
base = json.load(open(__import__("pathlib").Path(__file__).with_name("params.json")))["params"]
for name, p in (("old", base), ("new", dict(base, shrink_m=70.0, clock_scale=1.065))):
    xs, ys, ts, ta, ll = [], [], [], [], []
    def f(eng, g):
        if g["season"] < 2025 or g["date"] >= "2026-12-13": return
        sm = D.simulate(eng.context(g["home"], g["away"], g["neutral"], g["season"]), 400, D.game_seed(g["game_id"], 11), D.ot_rule(g["season"]))
        a = D.actual_outcome(g); m = sum(a["pts"][0]) - sum(a["pts"][1])
        if m == 0: return
        ph = min(max(sum(1 for o in sm if sum(o["pts"][0]) > sum(o["pts"][1])) / len(sm), .01), .99)
        ll.append(-math.log(ph if m > 0 else 1 - ph))
        xs.append(S.mean(sum(o["pts"][0]) - sum(o["pts"][1]) for o in sm)); ys.append(m)
        ts.append(S.mean(sum(map(sum, o["pts"])) for o in sm)); ta.append(sum(map(sum, a["pts"])))
    F.walk(games, p, f)
    mx, my = S.mean(xs), S.mean(ys)
    sl = sum((x-mx)*(y-my) for x, y in zip(xs, ys)) / sum((x-mx)**2 for x in xs)
    mae = S.mean(abs(x - y) for x, y in zip(xs, ys))
    print(f"{name}: n={len(xs)} win_logloss={S.mean(ll):.4f} margin_slope={sl:.2f} margin_MAE={mae:.2f} total_bias={S.mean(ts)-S.mean(ta):+.2f}", flush=True)
