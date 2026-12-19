"""T1 screen per README.md preregistration (PAPER/0u). Same args and RETRO caveats as diag_totals.py."""
import json, sys, glob, statistics as st, random
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, _ = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
dk = {}
for f in glob.glob(sys.argv[4] + "/l_2026-1*.json"):
    for g in json.load(open(f)):
        for l in g["lines"]:
            if l["provider"] == "Draft Kings" and l.get("overUnder") is not None: dk[str(g["gameId"])] = float(l["overUnder"])
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]; BETA = 2.1
rows = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    ctx = N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z")
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: p = N.project(ctx, g["home_team_id"], g["away_team_id"], neutral=g["neutral"], _need_sd=False)
        except N.Pass: continue
        rows.append(dict(wk=c0, d=g["tipoff_utc"][:10], m=p["total"], a=g["home_points"] + g["away_points"], dk=dk.get(g["game_id"]), pd=p["possessions"] - g["possessions"]))
test = []
for w in CUTS[1:-1]:
    prior = [r["pd"] for r in rows if r["d"] < w]; corr = BETA * st.mean(prior)
    for r in rows:
        if r["wk"] == w: r["t1"] = r["m"] - corr; r["corr"] = corr; test.append(r)
by = {}
for r in test: by.setdefault(r["d"], []).append(abs(r["a"] - r["m"]) - abs(r["a"] - r["t1"]))
ds = sorted(by); rng = random.Random(20261219); bs = []
for _ in range(2000):
    s = [x for d in rng.choices(ds, k=len(ds)) for x in by[d]]; bs.append(st.mean(s))
bs.sort(); g = st.mean(v for d in ds for v in by[d]); td = [r for r in test if r["dk"] is not None]
print(json.dumps(dict(n=len(test), dates=len(ds), corrections={w: round(next(r["corr"] for r in test if r["wk"] == w), 3) for w in CUTS[1:-1]},
    mae_A=round(st.mean(abs(r["a"]-r["m"]) for r in test), 3), mae_T1=round(st.mean(abs(r["a"]-r["t1"]) for r in test), 3),
    gain=round(g, 4), ci=[round(bs[49], 4), round(bs[1949], 4)], verdict="PASS" if g > 0 and bs[49] > 0 else "REJECTED",
    bias_A=round(st.mean(r["m"]-r["a"] for r in test), 3), bias_T1=round(st.mean(r["t1"]-r["a"] for r in test), 3),
    n_dk=len(td), mae_dk=round(st.mean(abs(r["a"]-r["dk"]) for r in td), 3), mae_T1_on_dk_rows=round(st.mean(abs(r["a"]-r["t1"]) for r in td), 3),
    T1_minus_dk=round(st.mean(r["t1"]-r["dk"] for r in td), 3)), indent=1))
