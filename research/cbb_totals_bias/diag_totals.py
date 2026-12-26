"""D3 diagnostic (PAPER/0u, not a challenger): CBB model total vs actual vs DK total, weekly walk-forward.
RETRO reconstruction: finals are re-stamped captured at tip+3h (the real capture is Dec 19), and the
ratings are the Dec 19 snapshot (in-sample). Pace, league pace, HCA and SD are refit on games before each cut.
Args: games_season.json games_teams.json ratings.json cbbl_dir."""
import json, sys, glob, statistics as st, random
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, census = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
dk = {}
for f in glob.glob(sys.argv[4] + "/l_2026-1*.json"):
    for g in json.load(open(f)):
        for l in g["lines"]:
            if l["provider"] == "Draft Kings" and l.get("overUnder") is not None: dk[str(g["gameId"])] = float(l["overUnder"])
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]
rows = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    ctx = N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z")
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: p = N.project(ctx, g["home_team_id"], g["away_team_id"], neutral=g["neutral"], _need_sd=False)
        except N.Pass: continue
        act = g["home_points"] + g["away_points"]
        rows.append(dict(wk=c0, d=g["tipoff_utc"][:10], m=p["total"], a=act, dk=dk.get(g["game_id"]), poss_m=p["possessions"], poss_a=g["possessions"]))
def ci(rs, f):
    by = {}
    for r in rs: by.setdefault(r["d"], []).append(f(r))
    ds = sorted(by); rng = random.Random(20261219); bs = []
    for _ in range(2000):
        s = [x for d in rng.choices(ds, k=len(ds)) for x in by[d]]; bs.append(st.mean(s))
    bs.sort(); return round(st.mean(f(r) for r in rs), 3), [round(bs[49], 3), round(bs[1949], 3)]
out = dict(census=census, n=len(rows), by_week={})
for w in CUTS[:-1]:
    rs = [r for r in rows if r["wk"] == w]; rd = [r for r in rs if r["dk"] is not None]
    out["by_week"][w] = dict(n=len(rs), model_minus_actual=round(st.mean(r["m"]-r["a"] for r in rs), 2) if rs else None,
        n_dk=len(rd), dk_minus_actual=round(st.mean(r["dk"]-r["a"] for r in rd), 2) if rd else None, model_minus_dk=round(st.mean(r["m"]-r["dk"] for r in rd), 2) if rd else None,
        pace_model_minus_actual=round(st.mean(r["poss_m"]-r["poss_a"] for r in rs), 2) if rs else None)
rd = [r for r in rows if r["dk"] is not None]
out["pooled"] = dict(model_minus_actual=ci(rows, lambda r: r["m"]-r["a"]), dk_minus_actual=ci(rd, lambda r: r["dk"]-r["a"]),
    model_minus_dk=ci(rd, lambda r: r["m"]-r["dk"]), pace_model_minus_actual=ci(rows, lambda r: r["poss_m"]-r["poss_a"]),
    mae_model=round(st.mean(abs(r["m"]-r["a"]) for r in rd), 3), mae_dk=round(st.mean(abs(r["dk"]-r["a"]) for r in rd), 3),
    over_rate_vs_dk_actual=round(st.mean(r["a"] > r["dk"] for r in rd if r["a"] != r["dk"]), 4), model_over_dk_share=round(st.mean(r["m"] > r["dk"] for r in rd), 4),
    sd_total_resid_model=round(st.pstdev(r["m"]-r["a"] for r in rows), 3), sd_total_resid_dk=round(st.pstdev(r["dk"]-r["a"] for r in rd), 3), n_dk=len(rd))
print(json.dumps(out, indent=1))
