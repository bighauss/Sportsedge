"""D11 correction (PAPER/0u): coverage of the PRODUCTION SD constants (cbb_pricing.py: sd_margin 12.5, sd_total 17.0,
team total 17/sqrt2), on the same RETRO walk-forward residuals as diag_variance.py. Args as diag_variance.py."""
import json, sys, math, statistics as st
from datetime import timedelta
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
games, boxes = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])); rat = open(sys.argv[3], "rb").read()
pg, _ = R.prior_games(games, boxes, "2026-12-19T23:59:00Z", 2027)
for g in pg: g["final_captured_utc"] = N.stamp(N.utc(g["tipoff_utc"], "t") + timedelta(hours=3))
CUTS = ["2026-11-17", "2026-11-24", "2026-12-01", "2026-12-08", "2026-12-15", "2026-12-20"]; rs = []
for c0, c1 in zip(CUTS, CUTS[1:]):
    ctx = N.fit_context(rat, pg, season=2027, freeze_utc=c0 + "T00:00:00Z")
    for g in pg:
        if not (c0 <= g["tipoff_utc"][:10] < c1): continue
        try: p = N.project(ctx, g["home_team_id"], g["away_team_id"], neutral=g["neutral"], _need_sd=False)
        except N.Pass: continue
        rs.append(((g["home_points"] - g["away_points"]) - p["margin"], (g["home_points"] + g["away_points"]) - p["total"],
                   g["home_points"] - p["home_points"], g["away_points"] - p["away_points"]))
cov = lambda v, s, z: round(st.mean(abs(x) < z * s for x in v), 4)
m, t = [r[0] for r in rs], [r[1] for r in rs]; tt = [r[2] for r in rs] + [r[3] for r in rs]; ttc = [x - st.mean(tt) for x in tt]
print(json.dumps(dict(n=len(rs),
  margin=dict(sd_const=12.5, sd_realized=round(st.pstdev(m), 2), mean_resid=round(st.mean(m), 2), cov50=cov(m, 12.5, .6745), cov80=cov(m, 12.5, 1.2816)),
  total=dict(sd_const=17.0, sd_realized=round(st.pstdev(t), 2), mean_resid=round(st.mean(t), 2), cov50=cov(t, 17.0, .6745), cov80=cov(t, 17.0, 1.2816)),
  team_total=dict(sd_const=round(17 / math.sqrt(2), 2), sd_realized=round(st.pstdev(tt), 2), mean_resid=round(st.mean(tt), 2), cov50=cov(tt, 17 / math.sqrt(2), .6745), cov80=cov(tt, 17 / math.sqrt(2), 1.2816),
                  corr_home_away_resid=round(st.correlation([r[2] for r in rs], [r[3] for r in rs]), 3))), indent=1))
