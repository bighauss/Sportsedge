"""Portable v5 score mean reconciliation under synthetic fixtures.

Pace inputs need not represent final-score means. This readout decomposes
regulation and overtime/extra-inning effects so downstream consumers cannot
silently label the input pace as the expected final score. This is not a
calibration test. Does not assert any live engine uses this portable model.
"""
import argparse,hashlib,json,math
from pathlib import Path
import numpy as np
from v5_cross_market_audit import load

FIXTURES=(("NFL",24,21),("NFL",35,14),("CFB",31,24),("CFB",45,10),
          ("CBB",73.2,72.7),("CBB",80,45),("MLB",4.5,4),("MLB",7,2))


def replay(repo,n=50000):
    p=repo/"engine/sportsedge_v5.py"
    v=load(p,"portable_v5")
    out=[]
    for sport,hp,ap in FIXTURES:
        s=v.simulate(sport,hp,ap,123,n)
        rh,ra=s["H"].sum(1),s["A"].sum(1)
        fh,fa=s["h"],s["a"]
        reg=rh+ra; final=fh+fa; pace=hp+ap
        se=float(final.std(ddof=1)/math.sqrt(n))
        out.append({"sport":sport,"input_pace":[hp,ap],
                    "regulation_mean":[float(rh.mean()),float(ra.mean())],
                    "completed_mean":[float(fh.mean()),float(fa.mean())],
                    "regulation_total_minus_input":float(reg.mean()-pace),
                    "extra_scoring_mean":float((final-reg).mean()),
                    "completed_total_minus_input":float(final.mean()-pace),
                    "completed_total_mc_se":se,
                    "negative_half_or_period_scores":int((s["H"]<0).sum()+(s["A"]<0).sum()),
                    "extra_period_rate":float(s["ot"].mean())})
    return {"source_sha256":hashlib.sha256(p.read_bytes()).hexdigest(),
            "synthetic_only":True,"draws_per_fixture":n,"fixtures":out,
            "interpretation":"Projection units and settlement scope must be explicit. Pace-vs-final differences are not automatically model bias."}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,required=True)
    a=ap.parse_args()
    print(json.dumps(replay(a.repo.resolve()),indent=2))
