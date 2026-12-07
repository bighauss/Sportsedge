"""Independent synthetic NFL v5 replay and regulation-only candidate controls.

Run from repo root:
python research/market_consistency/nfl_td_integrity_replay.py --repo .
The result FAIL status is expected until baseline defects are repaired.
No real odds, player identities or forecasts.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from v5_cross_market_audit import load, run_v5
from sgp_contract_candidate import allocate_regulation_td_counts, joint_probability, Leg, Withheld


def replay(repo):
    v = load(repo / "engine/sportsedge_v5.py", "audit_v5")
    base = dict(sport="NFL", home="H", away="A", home_proj=24, away_proj=21)
    def rows(*rs):
        return run_v5(v, [dict(base, **r) for r in rs])

    invalid_share = rows(dict(market="ATD",player="P",team="H",proj=1.2,price_a=200))
    conflicting = rows(dict(market="ATD",player="P",team="H",proj=.2,price_a=200),
                       dict(market="TD2",player="P",team="H",proj=.9,price_a=200))
    atd = next(r["model_p"] for r in conflicting if "Anytime" in r["pick"])
    td2 = next(r["model_p"] for r in conflicting if "2+" in r["pick"])
    unknown_team = rows(dict(market="REC_YDS",player="P",team="WRONG",
                             proj=50,line=49.5,price_a=-110,price_b=-110))

    # 50k exactly aligned regulation draws from v5; independent candidate module.
    sim = v.simulate("NFL",24,21,123,50000)
    htd = sim["htd"]
    counts, residual = allocate_regulation_td_counts(htd,{"P":.4,"Q":.5},np.random.default_rng(99))
    draws = {("G","P:TD"):counts["P"]}
    a = Leg("a","G","P:TD","OVER",.5)
    b = Leg("b","G","P:TD","OVER",1.5)
    not_a = Leg("a","G","P:TD","UNDER",.5)
    nested = joint_probability(("a","b"),[a,b],"G",draws)
    impossible = joint_probability(("a","b"),[not_a,b],"G",draws)
    candidate_td2 = float((counts["P"]>=2).mean())
    rejected_invalid = False
    try:
        allocate_regulation_td_counts(htd,{"P":1.2},np.random.default_rng(99))
    except Withheld:
        rejected_invalid = True
    # The v5 touchdown counters explicitly return regulation drive TDs only;
    # final scores add OT margins without any corresponding scorer allocation.
    oh,oa = sim["h"]-sim["H"].sum(1),sim["a"]-sim["A"].sum(1)
    ot_six_seven=int((np.isin(oh,[6,7])|np.isin(oa,[6,7])).sum())
    result = {
        "baseline":{
            "invalid_share":{"pass":not invalid_share,"emitted":len(invalid_share)},
            "nested_td_milestone":{"pass":td2<=atd,"atd":atd,"td2":td2},
            "unknown_prop_team":{"pass":not unknown_team,"emitted":len(unknown_team)},
        },
        "scope_gap":{"ot_draws":int(sim["ot"].sum()),"draws_with_ot_6_or_7_points":ot_six_seven,
                     "note":"OT scoring-type/scorer path unavailable; cannot certify full-game TD props from regulation-only counts."},
        "candidate":{
            "exclusive_team_budget":bool(np.array_equal(counts["P"]+counts["Q"]+residual,htd)),
            "invalid_share_rejected":rejected_invalid,
            "nested_joint_matches_td2":nested==candidate_td2,
            "contradiction_zero":impossible==0,
            "td2":candidate_td2,"nested_joint":nested,"impossible_joint":impossible,
            "draws":len(htd),"regulation_only":True,
        }
    }
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",type=Path,required=True)
    a=p.parse_args()
    r=replay(a.repo.resolve())
    print(json.dumps(r,indent=2))
    sys.exit(0 if all(v["pass"] for v in r["baseline"].values()) else 1)
