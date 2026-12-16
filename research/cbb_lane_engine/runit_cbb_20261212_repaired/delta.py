#!/usr/bin/env python3
"""Delta: original Dec 12 card vs repaired-treatment re-run."""
import csv, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIG = "/home/hatch/workspace/runit_cbb_20261212/priced_20261212.csv"

def load(p):
    rows = list(csv.DictReader(open(p)))
    for r in rows:
        r["ev_challenger"] = float(r["ev_challenger"]) if r["ev_challenger"] != "" else None
    return rows

orig = load(ORIG)
rep = load(HERE / "priced_repaired.csv")
rep_by_key = {(r["game"], r["market"], r["selection"]): r for r in rep}
orig_ranked = [r for r in orig if r["status"] == "ranked"]
rep_ranked = [r for r in rep if r["status"] == "ranked"]
rep_ranked_keys = {(r["game"], r["market"], r["selection"]) for r in rep_ranked}
orig_ranked_keys = {(r["game"], r["market"], r["selection"]) for r in orig_ranked}
survivors = [r for r in orig_ranked
             if (r["game"], r["market"], r["selection"]) in rep_ranked_keys]
new_plays = [r for r in rep_ranked
             if (r["game"], r["market"], r["selection"]) not in orig_ranked_keys]

def pct(x):
    return f"{x:+.1%}" if x is not None else "n/a"

L = []
L.append("# DELTA - Dec 12 CBB card: original vs REPAIRED treatment")
L.append("")
L.append("## (a) Ranked plays")
L.append(f"- Original ranked plays: {len(orig_ranked)}")
L.append(f"- Repaired ranked plays: {len(rep_ranked)}")
L.append(f"- Original plays that SURVIVE as ranked under the repaired treatment: {len(survivors)}")
for r in sorted(rep_ranked, key=lambda x: -x["ev_challenger"]):
    tag = "survivor" if (r["game"], r["market"], r["selection"]) in orig_ranked_keys else "NEW"
    L.append(f"  - [{tag}] {r['game']} - {r['market']}: {r['selection']} ({r['dk_price']}) EV {pct(r['ev_challenger'])}")
L.append("")
L.append("## (b) Original top-10 plays by EV - repaired fate")
top10 = sorted(orig_ranked, key=lambda x: -x["ev_challenger"])[:10]
for i, r in enumerate(top10, 1):
    k = (r["game"], r["market"], r["selection"])
    q = rep_by_key[k]
    fate = "STILL RANKED" if k in rep_ranked_keys else f"not ranked (status: {q['status']}{' - ' + q['note'] if q['note'] else ''})"
    L.append(f"{i}. {r['game']} - {r['market']}: {r['selection']} ({r['dk_price']}) - original EV {pct(r['ev_challenger'])} -> repaired EV {pct(q['ev_challenger'])} - {fate}")
L.append("")
L.append("## (c) Boost-slip legs already held (from the original card)")
L.append("Four unique legs across the slips (Kansas +3.5 appears on both the parlay slip and the COTC slip):")
legs = [("A&M-Corpus Christi @ Boise State", "FG Spread", "A&M-Corpus Christi +17.5"),
        ("Florida A&M @ Tulsa", "FG Spread", "Florida A&M +32.5"),
        ("Kansas @ UConn", "FG Spread", "Kansas +3.5"),
        ("St. Johns @ Alabama", "FG Team Total", "Alabama Under 85.5")]
orig_by_key = {(r["game"], r["market"], r["selection"]): r for r in orig}
for k in legs:
    o, q = orig_by_key[k], rep_by_key[k]
    verdict = "STILL A PLAY (ranked)" if k in rep_ranked_keys else "NO LONGER A PLAY"
    L.append(f"- {k[0]} - {k[1]}: {k[2]} ({q['dk_price']}) - original EV {pct(o['ev_challenger'])} -> repaired EV {pct(q['ev_challenger'])} (model-only EV {pct(float(q['ev_model_challenger']))}) - {verdict} (repaired status: {q['status']}{' - ' + q['note'] if q['note'] else ''})")
L.append("")
rs = json.load(open(HERE / "summary_repaired.json"))
os_ = json.load(open("/home/hatch/workspace/runit_cbb_20261212/summary.json"))
L.append("## (d) Held counts by reason")
L.append(f"- +40% doubt hold: original {os_['held_doubt']} -> repaired {rs['held_doubt']} (a 75% market blend makes a blended +40% EV arithmetically near-impossible; the rule was still applied to blended EV)")
L.append(f"- HCA sensitivity hold: original {os_['held_sensitivity']} -> repaired {rs['held_sensitivity']} (repaired test is PRE-BLEND: model-only band EVs vs the 5% bar, applied only to rows whose blended EV first clears 5%)")
L.append(f"- Price cap: original {os_['held_cap']} -> repaired {rs['held_cap']}")
L.append(f"- Top-3 / correlated: original {os_['held_top3_corr']} -> repaired {rs['held_top3_corr']}")
L.append(f"- ML quotes refused (band): {rs['ml_refused_quotes']} (unchanged); excluded games: {rs['excluded_games']} (unchanged)")
L.append("")
rp = rs["repairs"]
L.append("## (e) Repair touch counts")
L.append(f"- R1 blowout margin correction (+4.1, projected margin in [20, 25] on the frozen-HCA projection): {rp['blowout_games']} games in band, {rp['blowout_rows']} margin/score-dependent rows repriced (FG spread, ML, team totals, 1H spread in those games; totals' means unchanged by construction)")
L.append(f"- R2 team-total sigma = 0.60 x total sigma = {rp['sig_tt_used']:.4f} (was 10.7446): {rp['tt_rows']} FG team-total rows")
L.append(f"- R3 fitted 1H shares (margin 55.7% of FG margin, total 47.1% of FG total; 1H sigmas unchanged): {rp['h1_rows']} 1H rows")
L.append(f"- R4 market blend (0.25 model + 0.75 DK no-vig, proportional de-vig): {rp['blend_rows']} of {rs['rows_priced']} rows blended (the other {rs['rows_priced'] - rp['blend_rows']} are one-sided refused ML quotes with no two-way price - model probability used unblended, status refused regardless)")
L.append("")
L.append("Implementation note (blend x sensitivity interaction): EVs, the +40% doubt check and ranking use the blended probability. The HCA sensitivity hold is judged on the model component BEFORE blending (min of model-only band_lo/band_hi EVs vs the 5% bar), exactly as specified; a play whose model edge dies across the HCA band is held even when its blended EV clears 5%.")
L.append("Blowout band membership is read off the frozen-HCA projected margin and the identical +4.1 shift (half to each team's projected points, favourite's favour, total unchanged) is applied in all four HCA scenarios.")
(HERE / "DELTA.md").write_text("\n".join(L) + "\n")
print("\n".join(L))
print("\n--- spot check: GW moneyline blend ---")
q = rep_by_key[("George Washington @ Boston College", "FG Moneyline", "George Washington")]
pm, nv, pb = float(q["p_model_challenger"]), float(q["p_novig"]), float(q["p_challenger"])
print(f"model p {pm:.4f} | novig {nv:.4f} | blended in file {pb:.4f} | 0.25*model+0.75*novig = {0.25*pm + 0.75*nv:.4f}")
