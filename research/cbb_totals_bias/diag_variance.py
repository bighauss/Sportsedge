"""D11 diagnostic (PAPER/0u): are the model's predictive SDs calibrated? Weekly walk-forward, same RETRO caveats
as diag_totals.py. For each week, SD = ctx['sd'] fitted on prior games (in-sample retro residuals). Coverage of
central 50%/80% Normal intervals for margin and total, plus the realized residual SD."""
import json, sys, statistics as st
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, _ = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]
out = {}; allr = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    ctx = N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z")
    rs = []
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: p = N.project(ctx, g["home_team_id"], g["away_team_id"], neutral=g["neutral"])
        except N.Pass: continue
        rs.append(((g["home_points"] - g["away_points"]) - p["margin"], (g["home_points"] + g["away_points"]) - p["total"], p["sd_margin"], p["sd_total"]))
    if not rs: continue
    allr += rs
    out[c0] = dict(n=len(rs), sd_margin_used=round(rs[0][2], 2), sd_margin_realized=round(st.pstdev(r[0] for r in rs), 2),
                   sd_total_used=round(rs[0][3], 2), sd_total_realized=round(st.pstdev(r[1] for r in rs), 2))
cov = lambda i, j, z: round(st.mean(abs(r[i]) < z * r[j] for r in allr), 4)
out["pooled"] = dict(n=len(allr), margin_cov50=cov(0, 2, .6745), margin_cov80=cov(0, 2, 1.2816), total_cov50=cov(1, 3, .6745), total_cov80=cov(1, 3, 1.2816),
                     sd_margin_realized=round(st.pstdev(r[0] for r in allr), 2), sd_total_realized=round(st.pstdev(r[1] for r in allr), 2),
                     mean_sd_margin_used=round(st.mean(r[2] for r in allr), 2), mean_sd_total_used=round(st.mean(r[3] for r in allr), 2))
print(json.dumps(out, indent=1))
