"""V1 screen per README.md (PAPER/0u). Args as diag_variance.py."""
import json, sys, math, statistics as st, random
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, _ = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]
rows = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    ctx = N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z")
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: p = N.project(ctx, g["home_team_id"], g["away_team_id"], neutral=g["neutral"])
        except N.Pass: continue
        rows.append(dict(wk=c0, d=g["tipoff_utc"][:10], r=(g["home_points"] + g["away_points"]) - p["total"], sdA=p["sd_total"]))
lp = lambda r, s: -0.5 * math.log(2 * math.pi * s * s) - r * r / (2 * s * s)
test = []
for w in CUTS[1:-1]:
    sdv = st.pstdev(x["r"] for x in rows if x["wk"] < w)
    for x in rows:
        if x["wk"] == w: x["sdV"] = sdv; test.append(x)
by = {}
for x in test: by.setdefault(x["d"], []).append(lp(x["r"], x["sdV"]) - lp(x["r"], x["sdA"]))
ds = sorted(by); rng = random.Random(20261219); bs = []
for _ in range(2000):
    s = [v for d in rng.choices(ds, k=len(ds)) for v in by[d]]; bs.append(st.mean(s))
bs.sort(); g = st.mean(v for d in ds for v in by[d])
cov = lambda k, z: round(st.mean(abs(x["r"]) < z * x[k] for x in test), 4)
print(json.dumps(dict(n=len(test), dates=len(ds), sdV_by_week={w: round(next(x["sdV"] for x in test if x["wk"] == w), 2) for w in CUTS[1:-1]},
    mean_sdA=round(st.mean(x["sdA"] for x in test), 2), logscore_gain=round(g, 5), ci=[round(bs[49], 5), round(bs[1949], 5)],
    verdict="PASS" if g > 0 and bs[49] > 0 else "REJECTED", cov50_A=cov("sdA", .6745), cov50_V1=cov("sdV", .6745), cov80_A=cov("sdA", 1.2816), cov80_V1=cov("sdV", 1.2816)), indent=1))
