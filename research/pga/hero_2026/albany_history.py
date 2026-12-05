"""Albany (Hero World Challenge) course-history check. PAPER-ONLY research; never changes the main card.

DATA (free, MIT): array-carpenter/golfastr hosted release files (ESPN-derived): holes_<year>.csv,
schedules, skill_ratings.csv (point-in-time pre-event rating = decay-weighted mean strokes-vs-field
per round, shrunk; NOT OTIS and NOT available for the 2026 field in OTIS terms).

PRE-REGISTERED (written before the test was run):
 H0: a shrunken Albany course-history term adds no out-of-sample predictive value for a player's
     round strokes-vs-Hero-field beyond the pre-event rating.
 Model: pred = r_i  (pre-event rating, demeaned within the event field)  [baseline]
        pred = r_i + CH_i, CH_i = n/(n+K) * mean(prior Hero round residuals), residual = actual - rating at
        that earlier event, K = 12 rounds (pre-set; K=6,24 reported as sensitivity only). Prior = 0.
 Walk-forward: test years 2017..2025 (only prior Hero years used), playoff rounds (round>4) excluded.
 ACCEPT iff (a) pooled out-of-sample MSE falls, (b) it falls in >= 2/3 of test years, and (c) the 95% cluster
     bootstrap (player-year clusters) CI of the pooled MSE reduction excludes 0. Otherwise REJECT (keep main card).
 Low power is expected: ~20 players, <=9 events. A non-rejection is not evidence of an effect.
"""
import json, sys
import numpy as np, pandas as pd

K = 12
h = pd.read_csv(sys.argv[1]); sk = pd.read_csv(sys.argv[2]); sched = pd.read_csv(sys.argv[3])
h = h[h["round"] <= 4]
full = h.groupby(["year", "tournament_id", "player_id", "player_name", "round"]).agg(n=("hole", "nunique"), strokes=("score", "sum"), vs=("vs_field", "sum"), par=("par", "sum")).reset_index()
full = full[full.n == 18]
sk["tournament_id"] = sk["tournament_id"].astype(str); full["tournament_id"] = full["tournament_id"].astype(str)
d = full.merge(sk[["tournament_id", "player_id", "rating", "n_rounds"]], on=["tournament_id", "player_id"], how="left")
d["rating"] = d.rating.fillna(d.rating.mean()); d["has_rating"] = d.n_rounds.notna()
d["r"] = d.rating - d.groupby(["year", "round"]).rating.transform("mean")
d["y"] = -d.vs   # golfastr vs_field = score - field_avg (negative = better); flipped so positive = better
d["resid"] = d.y - d.r

def history(Kv):
    out = []
    for yr in sorted(d.year.unique()):
        test = d[d.year == yr].copy(); prior = d[d.year < yr]
        g = prior.groupby("player_id").resid.agg(["sum", "count"])
        test["ch"] = test.player_id.map(lambda p: (g.loc[p, "sum"] / (g.loc[p, "count"] + Kv)) if p in g.index else 0.0)
        test["nprior"] = test.player_id.map(lambda p: g.loc[p, "count"] if p in g.index else 0)
        out.append(test)
    return pd.concat(out)

res = {}
for Kv in (K, 6, 24):
    t = history(Kv); t = t[t.year >= 2017]
    e0, e1 = (t.y - t.r) ** 2, (t.y - t.r - t.ch) ** 2
    by = pd.DataFrame({"y": t.year, "e0": e0, "e1": e1}).groupby("y").mean()
    clusters = t.groupby(["year", "player_id"]).apply(lambda x: pd.Series({"s": ((x.y - x.r) ** 2 - (x.y - x.r - x.ch) ** 2).sum(), "n": len(x)}), include_groups=False)
    rng = np.random.default_rng(1); S, N = clusters.s.values, clusters.n.values
    bs = [S[i].sum() / N[i].sum() for i in (rng.integers(0, len(S), len(S)) for _ in range(5000))]
    res[Kv] = dict(rows=int(len(t)), mse_base=float(e0.mean()), mse_ch=float(e1.mean()), reduction=float(e0.mean() - e1.mean()),
                   ci95=[float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
                   years_improved=int((by.e1 < by.e0).sum()), years=int(len(by)), by_year=by.round(3).to_dict("index"))
r = res[K]
accept = r["reduction"] > 0 and r["years_improved"] >= 2 / 3 * r["years"] and r["ci95"][0] > 0
res["DECISION_K12"] = "ACCEPT" if accept else "REJECT"
# 2026 course-history terms for the current field (prior Hero rounds, all years incl. 2025), k=12, vs-field units/round
g = d.groupby("player_name").resid.agg(["sum", "count"])
ch26 = {p: float(g.loc[p, "sum"] / (g.loc[p, "count"] + K)) for p in g.index}
res["ch_2026_k12"] = {p: round(v, 3) for p, v in sorted(ch26.items(), key=lambda x: -x[1])}
res["ch_2026_nrounds"] = {p: int(g.loc[p, "count"]) for p in g.index}
# par-type scoring vs field (verified-from-data course profile)
pt = h.groupby(["par"]).agg(avg_to_par=("to_par", "mean"), holes=("hole", "size"))
res["par_scoring_avg_to_par"] = {int(k): round(float(v), 3) for k, v in pt.avg_to_par.items()}
res["par_scoring_share_of_net_under_par"] = {int(k): round(float(v), 3) for k, v in (h.groupby("par").to_par.sum() / h.to_par.sum()).items()}
last5 = h[h.year.isin([2021, 2022, 2023, 2024, 2025])]
res["par_scoring_avg_to_par_last5_seasons"] = {int(k): round(float(v), 3) for k, v in last5.groupby("par").to_par.mean().items()}
json.dump(res, open(sys.argv[4], "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in res.items() if isinstance(k, int) or str(k).startswith("DECISION")}, indent=1, default=str)[:2500])
print(res["par_scoring_avg_to_par_last5_seasons"], res["par_scoring_share_of_net_under_par"])
