"""Dev-only controlled comparison, early 2025-26 (2025-11-03..2025-12-14) vs DraftKings close (same ESPN snapshot as v2.2/v2.3).
Previous season = 2024-25 (all games). 2026-27 / the spent holdout is never loaded."""
import sys, os, json, math, pickle
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22")); sys.path.insert(0, os.path.join(H, "..", "cbb_calibration_audit"))
import hb_ratings as hb, challenger_v2 as c2, evaluate_v22 as e22

data, cache, outp = sys.argv[1], sys.argv[2], sys.argv[3]
rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
assert not any(r["season"] == 2027 for r in rows)
prev = [r for r in rows if r["season"] == 2025]; cur = [r for r in rows if r["season"] == 2026]
END = date(2025, 12, 15)
variants = {"hb_tuned": dict(tune=True), "hb_default_b0.8_tau4": dict(tune=False)}
tab22 = {x["g"]["id"]: x for x in pickle.load(open(cache, "rb")) if x["g"]["season"] == 2026}
res = {}
preds = {}
for name, kw in variants.items():
    out = hb.walk(prev, [g for g in cur if g["d"] < END], date(2025, 11, 3), **kw)
    preds[name] = {o["g"]["id"]: o for o in out}
    res.setdefault("hyper_path", {})[name] = sorted({(str(o["refit"]), o["hyper"]) for o in out})


def dk(g):
    o = g.get("odds", {}).get("DraftKings")
    return o["close"] if o and e22.consistent(o["close"]) else None


def block(ids):
    out = {}
    G = [tab22[i]["g"] if i in tab22 else preds["hb_tuned"][i]["g"] for i in ids]
    am = np.array([g["hs"] - g["as_"] for g in G], float)
    km = np.array([-dk(g)["spread_home"] for g in G])
    out["n"] = len(G); out["market_margin_mae"] = float(np.mean(np.abs(km - am)))
    y = (am > 0).astype(float); okml = [i for i, g in enumerate(G) if dk(g)["ml_home"] is not None and dk(g)["ml_away"] is not None and am[i] != 0]
    pq = np.array([c2.novig(dk(G[i])["ml_home"], dk(G[i])["ml_away"]) for i in okml]); yy = y[okml]
    out["market_ml_brier"] = float(np.mean((pq - yy) ** 2)); out["n_ml"] = len(okml)
    for name in preds:
        mm = np.array([preds[name][i]["m"] for i in ids]); sd = np.array([preds[name][i]["sd_m"] for i in ids])
        p = np.array([c2.win_prob(m_, s_) for m_, s_ in zip(mm, sd)])
        out[name] = dict(margin_mae=float(np.mean(np.abs(mm - am))), ml_brier=float(np.mean((p[okml] - yy) ** 2)),
                         mean_sd=float(sd.mean()), z_sd=float(np.std((am - mm) / sd)))
    if all(i in tab22 for i in ids):
        mm = np.array([tab22[i]["m"] for i in ids]); p = np.array([tab22[i]["p"] for i in ids])
        out["v2.2_frozen"] = dict(margin_mae=float(np.mean(np.abs(mm - am))), ml_brier=float(np.mean((p[okml] - yy) ** 2)))
    return out


ids_all = [i for i in preds["hb_tuned"] if dk(preds["hb_tuned"][i]["g"])]
res["nov03_nov16_hb_only"] = block([i for i in ids_all if preds["hb_tuned"][i]["g"]["d"] < date(2025, 11, 17)])
res["nov17_dec14_matched_v22"] = block([i for i in ids_all if preds["hb_tuned"][i]["g"]["d"] >= date(2025, 11, 17) and i in tab22])
json.dump(res, open(outp, "w"), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))

# paired day-block bootstrap: hb_tuned vs v2.2 frozen and vs DK, margin abs error, matched Nov17-Dec14 games
ids = [i for i in ids_all if preds["hb_tuned"][i]["g"]["d"] >= date(2025, 11, 17) and i in tab22]
byday = {}
for i in ids:
    g = tab22[i]["g"]; a = g["hs"] - g["as_"]
    byday.setdefault(g["d"], []).append((abs(preds["hb_tuned"][i]["m"] - a), abs(tab22[i]["m"] - a), abs(-dk(g)["spread_home"] - a)))
days = sorted(byday); rng = np.random.default_rng(20261202); D1 = []; D2 = []
for _ in range(2000):
    pick = rng.integers(0, len(days), len(days)); L = [z for j in pick for z in byday[days[j]]]
    A = np.array(L); D1.append(A[:, 0].mean() - A[:, 1].mean()); D2.append(A[:, 0].mean() - A[:, 2].mean())
res["bootstrap_mae_diff"] = {"hb_minus_v22": [float(np.percentile(D1, 2.5)), float(np.percentile(D1, 97.5))],
                             "hb_minus_dk": [float(np.percentile(D2, 2.5)), float(np.percentile(D2, 97.5))], "n_days": len(days), "reps": 2000}
json.dump(res, open(outp, "w"), indent=1, default=str)
print(res["bootstrap_mae_diff"])

# Nov 3-16 2025: no DraftKings lines exist in the ESPN snapshot (ESPN BET only); report vs ESPN BET, labelled as such.
def eb(g):
    o = g.get("odds", {}).get("ESPN BET")
    return o["close"] if o and e22.consistent(o["close"]) else None
E_ = [preds["hb_tuned"][i] for i in preds["hb_tuned"] if preds["hb_tuned"][i]["g"]["d"] < date(2025, 11, 17) and eb(preds["hb_tuned"][i]["g"])]
am = np.array([o["g"]["hs"] - o["g"]["as_"] for o in E_], float)
res["nov03_nov16_vs_ESPNBET_not_DK"] = dict(n=len(E_), espnbet_margin_mae=float(np.mean(np.abs(np.array([-eb(o["g"])["spread_home"] for o in E_]) - am))),
    **{name: float(np.mean(np.abs(np.array([preds[name][o["g"]["id"]]["m"] for o in E_]) - am))) for name in preds})
json.dump(res, open(outp, "w"), indent=1, default=str)
print(res["nov03_nov16_vs_ESPNBET_not_DK"])
