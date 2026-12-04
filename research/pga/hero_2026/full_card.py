"""Price EVERY captured row honestly (owner: nothing rejected by category). PAPER / 0u / NON_COUNTED.
Woods = UNPRICEABLE (no measured SG). Matchups = diagnostics under the Nov-19 rejected-family ruling
(only the owner may lift for counting). Matchup ties: tie_offered unknown -> both push and dead-heat shown;
stability uses the worse of the two. Sensitivity: 13 scenarios for outright/Top-N (from the prediction file),
10 re-simulated scenarios (50k) for matchups. No unit sizing."""
import csv, json, sys, itertools
import numpy as np
from research.pga.hero_2026 import run_card as R
from research.pga.hero_2026.sim_ext import simulate_scores, matchup
from research.pga.hero_2026.diagnose import normalize, novig
from research.pga.hero_2026.price_card import dec

pred = json.load(open(sys.argv[1])); snap = json.load(open(sys.argv[2]))
close, opn, out = sys.argv[3], sys.argv[4], sys.argv[5]
card = {r["name"]: r for r in pred["card"]}
pid = {r["name"]: r["player_id"] for r in pred["card"]}
base = R.field(snap, "FLOOR"); names = [p["name"] for p in base]
SC = {"seed2": dict(seed=2), "seed3": dict(seed=3), "seed4": dict(seed=4), "sd0.9": dict(seed=6, sd_scale=.9),
      "sd1.1": dict(seed=7, sd_scale=1.1), "skill0.8": dict(seed=8, sg_scale=.8), "skill1.2": dict(seed=9, sg_scale=1.2),
      "common_sd1": dict(seed=12, common_sd=1.0)}
pl_sets = {k: (base, v) for k, v in SC.items()}
pl_sets["form30"] = (R.field(snap, "FLOOR", .3), dict(seed=10))
pl_sets["app1.25_putt0.75"] = ([{**p, "sg_app": p["sg_app"]*1.25, "sg_putt": p["sg_putt"]*.75} for p in base], dict(seed=11))
mus = {}
for k, (pl, kw) in pl_sets.items():
    tot, _ = simulate_scores(pl, 50_000, **kw); mus[k] = (tot, [p["name"] for p in pl])
def mprob(a, b, tot, nm):
    m = matchup(tot, nm.index(a), nm.index(b)); return m["i"]["p"], m["tie"]["p"], m["j"]["p"]
mu_base = {(v["i"], v["j"]): v for v in pred["matchups_72h"].values()}
rows, bad = [], []
for url, path in (("7367685369", close), ("7367699518", opn)):
    r, b = normalize(path, "issues/57#issuecomment-" + url); rows += r; bad += b
# two-way no-vig for matchups
mpair = {}
for r in rows:
    if r["market"] == "matchup": mpair.setdefault((r["src_file"], frozenset((r["player"], r["opponent"]))), {})[r["player"]] = r
nv = {}
for tag in {r["src_file"] for r in rows}:
    nv[tag] = novig([r for r in rows if r["src_file"] == tag])
res = []
for r in rows:
    d = dec(r["odds_american"]); row = dict(file=r["src_file"], time=r["capture_time_ct"], player=r["player"], market=r["market"],
        opponent=r["opponent"], odds=r["odds_american"], break_even=round(1/d, 4))
    if "Tiger Woods" in (r["player"], r["opponent"]):
        row.update(status="UNPRICEABLE_NO_MEASURED_SG", note="assumption-row range only, never a selection")
        if r["market"] != "matchup":
            m = card[r["player"]]["win" if r["market"] == "outright" else r["market"]]
            row["assumption_ev_range"] = [round(m["sens_min"]*d-1, 3), round(m["sens_max"]*d-1, 3)]
        res.append(row); continue
    if r["market"] == "matchup":
        a, b = r["player"], r["opponent"]
        x = mu_base.get((a, b)); pw, pt = (x["i_win"], x["tie"]) if x else (mu_base[(b, a)]["j_win"], mu_base[(b, a)]["tie"])
        pair = mpair[(r["src_file"], frozenset((a, b)))]
        qa, qb = 1/dec(pair[a]["odds_american"]), 1/dec(pair[b]["odds_american"]); q = qa/(qa+qb)
        def ev(pw, pt):
            return min(pw*d+pt-1, pw*d+pt*d/2-1), pw*d+pt-1, pw*d+pt*d/2-1
        e, e_push, e_dh = ev(pw, pt)
        evs = []
        for k, (tot, nm) in mus.items():
            w, t, l = mprob(a, b, tot, nm); evs.append(ev(w, t)[0])
        row.update(model_p=round(pw, 4), model_p_tie=round(pt, 4), novig_p_2way=round(q, 4), ev_push=round(e_push, 4),
                   ev_dead_heat=round(e_dh, 4), ev=round(e, 4), tie_offered="UNKNOWN")
    else:
        k = "win" if r["market"] == "outright" else r["market"]; m = card[r["player"]][k]
        q = nv[r["src_file"]][(r["player"], r["market"])][0]
        sens = [pred["sensitivity"][s][pid[r["player"]]][k] for s in pred["sensitivity"]]
        evs = [p*d-1 for p in sens]
        row.update(model_p=round(m["p"], 4), mc_se=m["mc_se"], fair_american=m["fair_american"], novig_p_approx=round(q, 4),
                   ev=round(m["p"]*d-1, 4))
    row.update(edge_vs_novig=round(row["model_p"]-q, 4), ev_sens_min=round(min(evs), 3), ev_sens_max=round(max(evs), 3),
               sens_pos=f"{sum(e>0 for e in evs)}/{len(evs)}")
    flags = []
    if row["ev"] > .25 or abs(row["edge_vs_novig"]) > .10: flags.append("LARGE_EDGE_LIKELY_UNSUPPORTED")
    if r["market"] in ("outright", "top5", "top10") and row["model_p"] < .10: flags.append("LONGSHOT_MODEL_OVERSTATES_PRIOR")
    if r["market"] == "matchup": flags.append("MATCHUP_DIAGNOSTIC_REJECTED_FAMILY_RULING")
    stable = row["ev"] > 0 and min(evs) > 0
    row["status"] = ("POSITIVE_EV_STABLE_ALL_SCENARIOS" if stable else "POSITIVE_EV_NOT_STABLE" if row["ev"] > 0 else "NEGATIVE_EV")
    row["flags"] = flags; res.append(row)
json.dump({"status": "RESEARCH_PAPER_0U_NON_COUNTED", "provider_attested": "owner 2026-12-02 22:30 CT (ATTESTATION.md)",
           "unparseable": bad, "rows": res}, open(out, "w"), indent=1)
cols = ["file", "player", "opponent", "market", "odds", "break_even", "model_p", "novig_p_approx", "novig_p_2way", "model_p_tie", "ev", "ev_push", "ev_dead_heat", "ev_sens_min", "ev_sens_max", "sens_pos", "status", "flags", "assumption_ev_range"]
w = csv.DictWriter(open(out.replace(".json", ".csv"), "w", newline=""), cols, extrasaction="ignore"); w.writeheader(); w.writerows(res)
import collections; print(collections.Counter((x["file"][10:20], x["status"]) for x in res))
