"""PAPER-ONLY scenario: add shrunken Albany course history (albany.json ch_2026_k12, strokes/round) to each
player's total SG, re-price the captured rows. Main card/frozen models untouched. The history test was REJECTED
(see albany_history.py), so this is a what-if, not a model change."""
import json, sys, numpy as np
from research.pga.hero_2026 import run_card as R
from research.pga.hero_2026.sim_ext import simulate_scores, settle, matchup
from research.pga.hero_2026.price_card import dec

snap = json.load(open(sys.argv[1])); alb = json.load(open(sys.argv[2])); full = json.load(open(sys.argv[3])); frl = json.load(open(sys.argv[4])); out = sys.argv[5]
CH = alb["ch_2026_k12"]
base = R.field(snap, "FLOOR")
scen = [{**p, "sg_app": p["sg_app"] + (0.0 if p["name"] == "Tiger Woods" else CH.get(p["name"], 0.0))} for p in base]
N = 200_000
tot, rng = simulate_scores(scen, N, 20261203)
parts = [settle(tot[i:i+20000], rng) for i in range(0, N, 20000)]
sh = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
names = [p["name"] for p in scen]
P = {n: {"outright": float(sh["win"][:, i].mean()), "top5": float(sh["top5"][:, i].mean()), "top10": float(sh["top10"][:, i].mean())} for i, n in enumerate(names)}
t1, r1 = simulate_scores(scen, N, 20261204, rounds=1)
lead = t1 == t1.min(1, keepdims=True); w1 = lead / lead.sum(1, keepdims=True)
for i, n in enumerate(names): P[n]["frl"] = float(w1[:, i].mean())
rows = []
for r in full["rows"]:
    if r["status"].startswith("UNPRICEABLE") or not r["file"].endswith("close.csv") or r["market"] == "matchup" and False: continue
    d = dec(r["odds"])
    if r["market"] == "matchup":
        a, b = r["player"], r["opponent"]
        m = matchup(tot, names.index(a), names.index(b)); pw, pt = m["i"]["p"], m["tie"]["p"]
        ev = min(pw*d+pt-1, pw*d+pt*d/2-1)
    else:
        ev = P[r["player"]][r["market"]] * d - 1
    rows.append({**{k: r[k] for k in ("player", "opponent", "market", "odds", "ev")}, "scenario_ev": round(ev, 4), "base_status": r["status"]})
for r in frl["rows"]:
    if r["market"] != "frl" or r["status"].startswith("UNPRICEABLE"): continue
    d = dec(r["odds"]); rows.append({"player": r["player"], "opponent": "", "market": "frl", "odds": r["odds"], "ev": r["ev"], "scenario_ev": round(P[r["player"]]["frl"]*d-1, 4), "base_status": r["status"]})
json.dump({"status": "PAPER_ONLY_SCENARIO_NOT_MODEL", "probs": P, "rows": rows}, open(out, "w"), indent=1)
