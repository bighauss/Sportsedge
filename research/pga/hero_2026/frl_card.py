"""Round-1 (single round) pricing of DK 'Round' tab. PAPER / 0u / NON_COUNTED.
Leader: DK dead-heat on ties for the lead (no playoff for a round). Top-N: DK dead-heat reduction.
Column identity (headers not visible) inferred from implied-probability sums; see README/comment."""
import csv, json, sys, numpy as np
from research.pga.hero_2026 import run_card as R, build_snapshot as B
from research.pga.hero_2026.sim_ext import simulate_scores, settle
from research.pga.hero_2026.price_card import dec

snap = json.load(open(sys.argv[1])); raw = sys.argv[2]; csvp = sys.argv[3]; out = sys.argv[4]
rows = list(csv.DictReader(open(csvp)))
COLS = {"frl": "col1_price", "top5_r1": "col2_price", "top10_r1": "col3_price"}
SLOTS = {"frl": 1, "top5_r1": 5, "top10_r1": 10}

def run(players, n, **kw):
    tot, rng = simulate_scores(players, n, rounds=1, **kw)
    best = tot.min(1, keepdims=True); lead = tot == best
    win = lead / lead.sum(1, keepdims=True)
    s = settle(tot, rng, tops=(5, 10))
    return {"frl": win, "top5_r1": s["top5"], "top10_r1": s["top10"]}, players

def probs(players, n, **kw):
    sh, pl = run(players, n, **kw)
    return {p["name"]: {k: float(sh[k][:, i].mean()) for k in SLOTS} for i, p in enumerate(pl)}, sh

base = R.field(snap, "FLOOR")
P0, sh = probs(base, 200_000, seed=20261203)
se = {p["name"]: {k: float(sh[k][:, i].std(ddof=1) / np.sqrt(200_000)) for k in SLOTS} for i, p in enumerate(base)}
kreg = [{**p, **B.skill_from_snapshot_row(p0, raw, B.K_REGULARS)} if (p0 := next(x for x in snap["players"] if x["player_id"] == p["player_id"]))["sg_ott"] is not None else p for p in base]
SC = {"seed2": (base, dict(seed=2)), "seed3": (base, dict(seed=3)), "seed4": (base, dict(seed=4)),
      "k_regulars": (R.field({**snap, "players": [{**p, **B.skill_from_snapshot_row(p, raw, B.K_REGULARS)} if p["sg_ott"] is not None else p for p in snap["players"]]}, "FLOOR"), dict(seed=5)),
      "sd_x0.8": (base, dict(seed=6, sd_scale=.8)), "sd_x0.9": (base, dict(seed=7, sd_scale=.9)),
      "sd_x1.1": (base, dict(seed=8, sd_scale=1.1)), "sd_x1.2": (base, dict(seed=9, sd_scale=1.2)),
      "skill_x0.8": (base, dict(seed=10, sg_scale=.8)), "skill_x1.2": (base, dict(seed=11, sg_scale=1.2)),
      "form30": (R.field(snap, "FLOOR", .3), dict(seed=12)),
      "app1.25_putt0.75": ([{**p, "sg_app": p["sg_app"]*1.25, "sg_putt": p["sg_putt"]*.75} for p in base], dict(seed=13)),
      "common_sd1 (no effect in 1 round, sanity)": (base, dict(seed=14, common_sd=1.0)),
      "woods_median": (R.field(snap, "MEDIAN"), dict(seed=15)), "woods_excluded": (R.field(snap, "EXCLUDE"), dict(seed=16))}
S = {k: probs(pl, 60_000, **kw)[0] for k, (pl, kw) in SC.items()}

def ip(a): return 1 / dec(a)
res = []
for k, col in COLS.items():
    tot_ip = sum(ip(r[col]) for r in rows); slots = SLOTS[k]
    for r in rows:
        d = dec(r[col]); q = ip(r[col]) * slots / tot_ip
        row = dict(market=k, player=r["player"], odds=r[col], break_even=round(1/d, 4), novig_p_approx=round(q, 4), field_overround=round(tot_ip/slots, 3))
        if r["player"] == "Tiger Woods":
            m = [P0[r["player"]][k]] + [S[s][r["player"]][k] for s in S if r["player"] in S[s]]
            row.update(status="UNPRICEABLE_NO_MEASURED_SG", assumption_ev_range=[round(min(m)*d-1, 3), round(max(m)*d-1, 3)]); res.append(row); continue
        p = P0[r["player"]][k]; evs = [S[s][r["player"]][k]*d-1 for s in S if r["player"] in S[s]]
        ev = p*d-1
        flags = []
        if ev > .25 or abs(p-q) > .10: flags.append("LARGE_EDGE_LIKELY_UNSUPPORTED")
        if k == "frl" and p < .10: flags.append("LONGSHOT_PRIOR_OVERSTATES")
        sdv = [S[s][r["player"]][k] for s in ("sd_x0.8", "sd_x0.9", "sd_x1.1", "sd_x1.2")]
        row.update(model_p=round(p, 4), mc_se=round(se[r["player"]][k], 5), fair_american=R.american(p), edge_vs_novig=round(p-q, 4),
                   ev=round(ev, 4), ev_sens_min=round(min(evs), 3), ev_sens_max=round(max(evs), 3),
                   sens_pos=f"{sum(e>0 for e in evs)}/{len(evs)}", sd_sweep_p=[round(x, 4) for x in sdv],
                   status="POSITIVE_EV_STABLE" if ev > 0 and min(evs) > 0 else "POSITIVE_EV_NOT_STABLE" if ev > 0 else "NEGATIVE_EV", flags=flags)
        res.append(row)
json.dump({"status": "RESEARCH_PAPER_0U_NON_COUNTED", "scenarios": list(S), "rows": res}, open(out, "w"), indent=1)
import collections; print(collections.Counter((x["market"], x["status"]) for x in res))
