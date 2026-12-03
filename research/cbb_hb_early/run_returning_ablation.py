"""Controlled ablation of ONE new input (returning minutes / transfers) inside the HB prior. Pre-registered variants, no tuning:
  hb_default  : b = 0.8 for every team, tau_ret = 4
  hb_ret      : b_t = returning-minutes share (team without inputs -> 0.8)
  hb_ret_tr   : b_t = min(1, ret_t + 0.5 * transfer_in_t)
Dev only: early 2025-26; Nov 3-16 vs ESPN BET (no DK in snapshot), Nov 17-Dec 14 vs DraftKings. Spent holdout never loaded."""
import sys, os, json
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22")); sys.path.insert(0, os.path.join(H, "..", "cbb_calibration_audit"))
import hb_ratings as hb, returning_minutes as rm, challenger_v2 as c2, evaluate_v22 as e22

data, box, roster, outp = sys.argv[1:5]
rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
prev = [r for r in rows if r["season"] == 2025]; cur = [r for r in rows if r["season"] == 2026 and r["d"] < date(2025, 12, 15)]
inp = rm.team_inputs(box, roster)
V = {"hb_default": None, "hb_ret": {t: v["ret"] for t, v in inp.items()},
     "hb_ret_tr": {t: min(1.0, v["ret"] + 0.5 * v["transfer_in"]) for t, v in inp.items()}}
P = {k: {o["g"]["id"]: o for o in hb.walk(prev, cur, date(2025, 11, 3), tune=False, b_team=bt)} for k, bt in V.items()}


def line(g, book):
    o = g.get("odds", {}).get(book)
    return o["close"] if o and e22.consistent(o["close"]) else None


res = dict(inputs=dict(n_teams=len(inp), source="sportsdataverse-data espn_mens_college_basketball_player_boxscores 2025 + rosters_2026 (MIT)"))
rng = np.random.default_rng(20261202)
for seg, lo, hi, book in (("nov03_nov16_ESPNBET", date(2025, 11, 3), date(2025, 11, 17), "ESPN BET"), ("nov17_dec14_DK", date(2025, 11, 17), date(2025, 12, 15), "DraftKings")):
    ids = [i for i, o in P["hb_default"].items() if lo <= o["g"]["d"] < hi and line(o["g"], book)]
    am = np.array([P["hb_default"][i]["g"]["hs"] - P["hb_default"][i]["g"]["as_"] for i in ids], float)
    mk = np.array([-line(P["hb_default"][i]["g"], book)["spread_home"] for i in ids])
    r = dict(n=len(ids), market_mae=float(np.mean(np.abs(mk - am))))
    E = {k: np.abs(np.array([P[k][i]["m"] for i in ids]) - am) for k in V}
    for k in V:
        r[k] = float(E[k].mean())
    days = sorted({P["hb_default"][i]["g"]["d"] for i in ids}); dix = {d: [j for j, i in enumerate(ids) if P["hb_default"][i]["g"]["d"] == d] for d in days}
    for k in ("hb_ret", "hb_ret_tr"):
        diffs = []
        for _ in range(2000):
            J = [j for d in rng.choice(len(days), len(days)) for j in dix[days[d]]]
            diffs.append(E[k][J].mean() - E["hb_default"][J].mean())
        r[f"{k}_minus_default_CI95"] = [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]
    res[seg] = r
json.dump(res, open(outp, "w"), indent=1)
print(json.dumps(res, indent=1))
