"""Five-sport structural replay, synthetic inputs only, no predictive validation.

Uses portable v5, not the production unified engine or other challengers.
Run: python research/market_consistency/portfolio_regression_replay.py --repo .
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import numpy as np

from v5_cross_market_audit import load, run_v5
from joint_score_acceptance import audit, Withheld
from mlb_final_score_candidate import completed_game_pmf, market_probability
from pga_field_contract import Field, placement, expected_net_at_decimal

N = 50000


def frequency(d):
    return tuple(float(x.mean()) for x in (d>0,d==0,d<0))


def hoops_football(v,sport,h,a):
    s=v.simulate(sport,h,a,123,N)
    H,A=s["H"],s["A"]
    half=H.shape[1]//2
    raw={"h1_home":H[:,:half].sum(1),"h1_away":A[:,:half].sum(1),
         "h2_home":H[:,half:].sum(1),"h2_away":A[:,half:].sum(1),
         "final_home":s["h"],"final_away":s["a"]}
    # v5 hoops returns integer-valued floats from rint. Never truncate fractional
    # scores; only cast after exact integer verification.
    if any(not np.isfinite(x).all() or np.any(x!=np.rint(x)) for x in raw.values()):
        raise RuntimeError("noninteger simulated score")
    raw={k:x.astype(np.int64) for k,x in raw.items()}
    claims={}
    for period,prefix in (("FINAL",""),("H1","1H_")):
        factor=1 if period=="FINAL" else .5
        for m,side,line in (("SPREAD","HOME",-3),("TOTAL","OVER",h+a),
                            ("HOME_TT","OVER",h),("AWAY_TT","OVER",a)):
            line*=factor
            d=v.diff(s,sport,prefix+m,line)
            claims[period,m,side,line]=frequency(d)
    claims["FINAL","ML","HOME",0]=frequency(v.diff(s,sport,"ML",0))
    result={"negative_half_scores":int((H<0).sum()+(A<0).sum()),
            "negative_final_scores":int((s["h"]<0).sum()+(s["a"]<0).sum())}
    try:
        r=audit(raw,claims)
        result.update(pass_gate=r["pass"],claims_checked=r["claims_checked"],
                      h1_share=r["regulation_h1_share"],ot_rate=r["overtime_frequency"])
    except Withheld as exc:
        result.update(pass_gate=False,reason=str(exc))
    return result


def run(repo):
    p=repo/"engine/sportsedge_v5.py"
    v=load(p,"portable_v5")
    # NFL cross-stat impossibility: caught only by linked QB opportunity draws.
    b=dict(sport="NFL",home="H",away="A",home_proj=24,away_proj=21,sgp="X")
    q=dict(player="QB",team="H",price_a=-110,price_b=-110)
    rs=[dict(b,**q,market="COMPLETIONS",proj=25,line=25.5,side="A"),
        dict(b,**q,market="PASS_ATT",proj=32,line=20.5,side="B"),
        dict(b,market="SGP",price_a=300)]
    joint=[r["model_p"] for r in run_v5(v,rs) if r["pick"].startswith("SGP:")]
    nfl={"impossible_completion_attempt_sgp":joint,"pass":not any(x>0 for x in joint)}

    cbb={f"{h}-{a}":hoops_football(v,"CBB",h,a) for h,a in ((73,72),(80,45),(95,35),(50,50))}
    cfb={f"{h}-{a}":hoops_football(v,"CFB",h,a) for h,a in ((31,24),(45,10),(17,14))}

    # MLB: verify the transformation on a known set of v5 draws. The conditional
    # extra-inning kernel is estimated from these very SAME synthetic draws only
    # to test exact reconstruction; no empirical historical accuracy claim.
    s=v.simulate("MLB",4.5,4,123,N)
    ra,rh=s["A"].sum(1),s["H"].sum(1)
    fa,fh=s["a"],s["h"]
    reg=Counter(zip(ra,rh))
    extra=defaultdict(Counter)
    for a,h,x,y in zip(ra,rh,fa,fh):
        if a==h: extra[int(a)][int(x-a),int(y-h)]+=1
    reg={k:p/N for k,p in reg.items()}
    extra={k:{s:p/sum(c.values()) for s,p in c.items()} for k,c in extra.items()}
    final=completed_game_pmf(reg,extra)
    observed={k:p/N for k,p in Counter(zip(fa,fh)).items()}
    max_error=max(abs(final.get(k,0)-observed.get(k,0)) for k in set(final)|set(observed))
    mlb={"completed_score_pmf_max_abs_error":max_error,
         "ml_minus_half_match":market_probability(final,"HOME_ML")==market_probability(final,"HOME_RL",-.5),
         "no_ties":all(a!=h for a,h in final),
         "synthetic_same_sample_reconstruction_only":True}

    # PGA: an explicitly complete four-person synthetic field (not real PGA).
    # Two golfers tied at the boundary in every other trial.
    field=Field("SYNTHETIC",("A","B","C","D"),4,True)
    scores=np.tile([[65,66,66,70],[65,66,67,68]],(N//2,1))
    state=np.full(scores.shape,"FINISHED")
    r=placement(field,"SYNTHETIC",field.player_ids,scores,state,2,
                settlement="EXPLICIT_FRACTIONAL_DEAD_HEAT")
    pga={"top2_expected_slot_mass":sum(q["expected_fraction"] for q in r.values()),
         "tied_golfer_event_probability":r["C"]["event_probability"],
         "tied_golfer_expected_fraction":r["C"]["expected_fraction"],
         "illustrative_binary_vs_fractional_net_at_decimal_3":[r["C"]["event_probability"]*3-1,
             expected_net_at_decimal(r["C"]["expected_fraction"],3)]}
    return {"synthetic_only":True,"draws_per_score_fixture":N,"v5_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),
            "NFL":nfl,"CBB":cbb,"CFB":cfb,"MLB":mlb,"PGA":pga}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,required=True)
    a=ap.parse_args()
    r=run(a.repo.resolve())
    print(json.dumps(r,indent=2))
    checks = [r["NFL"]["pass"], all(x["pass_gate"] for s in ("CBB","CFB") for x in r[s].values()),
              r["MLB"]["completed_score_pmf_max_abs_error"] < 1e-12, r["MLB"]["ml_minus_half_match"],
              r["MLB"]["no_ties"], r["PGA"]["top2_expected_slot_mass"] == 2,
              r["PGA"]["tied_golfer_expected_fraction"] == .25]
    sys.exit(0 if all(checks) else 1)
