import sys, json, statistics as S
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import drive_sim as D, d2_fit_eval as F
games = D.load_games(__import__("os").environ["NFL_WH"], "2026-12-13T04:15:00Z", range(2019, 2027))
base = json.load(open(__import__("pathlib").Path(__file__).with_name("params.json")))["params"]
lo, hi = int(sys.argv[1]), int(sys.argv[2])
for m in sys.argv[3].split(","):
    sm_, cs_ = m.split(":") if isinstance(m,str) else (m,1); p = dict(base, shrink_m=float(sm_), clock_scale=float(cs_))
    xs, ys, ts, ta = [], [], [], []
    def f(eng, g):
        if not (lo <= g["season"] <= hi) or g["season"] < 2020: return
        ctx = eng.context(g["home"], g["away"], g["neutral"], g["season"])
        sm = D.simulate(ctx, 300, D.game_seed(g["game_id"], 7), D.ot_rule(g["season"]))
        a = D.actual_outcome(g)
        xs.append(S.mean(sum(o["pts"][0]) - sum(o["pts"][1]) for o in sm)); ys.append(sum(a["pts"][0]) - sum(a["pts"][1]))
        ts.append(S.mean(sum(map(sum, o["pts"])) for o in sm)); ta.append(sum(map(sum, a["pts"])))
    F.walk(games, p, f)
    mx, my = S.mean(xs), S.mean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    print(f"cfg={m} n={len(xs)} margin_slope={slope:.2f} sd_pred={S.pstdev(xs):.2f} total_bias={S.mean(ts)-S.mean(ta):+.2f}", flush=True)
