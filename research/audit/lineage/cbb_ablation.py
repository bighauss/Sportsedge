"""Paired ablation of active CBB engine features (PAPER/0u, diagnostic). Same RETRO walk-forward as
research/cbb_totals_bias/diag_totals.py (in-sample Dec 19 ratings: flatters the ratings feature).
Arms: FULL; NO_HCA (hca 0); LEAGUE_PACE (each team pace = league pace); NO_RATINGS (all teams league-average).
Metric: MAE of margin and total vs actual; paired gain FULL vs ablated, 95% CI clustered by date (2,000, seed 20261219)."""
import json, sys, copy, random, statistics as st
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, _ = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]
def variants(ctx):
    v = {"FULL": ctx}
    a = copy.deepcopy(ctx); a["hca"]["value"] = 0.0; v["NO_HCA"] = a
    b = copy.deepcopy(ctx); b["team_pace"] = {t: (ctx["league_pace"], n) for t, (_, n) in ctx["team_pace"].items()}; v["LEAGUE_PACE"] = b
    c = copy.deepcopy(ctx); c["ratings"] = {t: {"off": ctx["league_mean_ortg"], "def": ctx["league_mean_ortg"]} for t in ctx["ratings"]}; v["NO_RATINGS"] = c
    return v
rows = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    vs = variants(N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z"))
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: pr = {k: N.project(v, g["home_team_id"], g["away_team_id"], neutral=g["neutral"], _need_sd=False) for k, v in vs.items()}
        except N.Pass: continue
        m, t = g["home_points"] - g["away_points"], g["home_points"] + g["away_points"]
        rows.append(dict(d=g["tipoff_utc"][:10], **{f"{k}_m": abs(m - p["margin"]) for k, p in pr.items()}, **{f"{k}_t": abs(t - p["total"]) for k, p in pr.items()}))
def ci(f):
    by = {}
    for r in rows: by.setdefault(r["d"], []).append(f(r))
    ds = sorted(by); rng = random.Random(20261219); bs = []
    for _ in range(2000):
        s = [x for d in rng.choices(ds, k=len(ds)) for x in by[d]]; bs.append(st.mean(s))
    bs.sort(); return dict(gain=round(st.mean(f(r) for r in rows), 3), ci=[round(bs[49], 3), round(bs[1949], 3)])
out = dict(n=len(rows), mae={k: round(st.mean(r[k] for r in rows), 3) for k in rows[0] if k != "d"})
for k in ("NO_HCA", "LEAGUE_PACE", "NO_RATINGS"):
    out[f"FULL_vs_{k}"] = dict(margin=ci(lambda r, k=k: r[f"{k}_m"] - r["FULL_m"]), total=ci(lambda r, k=k: r[f"{k}_t"] - r["FULL_t"]))
print(json.dumps(out, indent=1))
