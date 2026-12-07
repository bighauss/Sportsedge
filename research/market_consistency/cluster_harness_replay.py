"""Exact #664 unequal-cluster MDE replay. Synthetic only."""
import argparse,hashlib,json,sys
from pathlib import Path
from v5_cross_market_audit import load
from cluster_precision_audit import precision
EXPECTED={
"harness.py":"d0cf486e61eb9e6135bb57bd8819eb43ff8e062316393aec4cc8e466973256bb",
"../shared_bootstrap.py":"368aa3219f8b125586b0050e0c0340cb07bdbb0f745fa5c1eec1625a16f3c67e"}
def replay(src):
    hashes={p:hashlib.sha256((src/p).read_bytes()).hexdigest() for p in EXPECTED}
    if hashes!=EXPECTED: raise ValueError("not reviewed exact head")
    h=load(src/"harness.py","review_harness")
    sizes=[100,1,1,1,1,1]
    rows=[]
    for i,n in enumerate(sizes):
        for _ in range(n):
            x=h.Row();x.event=str(i);x.out="W" if i==0 else "L";x.price=-110
            rows.append(x)
    original=h.mde(rows,lambda x:x.event)
    exact=precision(sizes,rhos=(original["icc"],))
    return {"source_hashes":hashes,"fixture_sizes":sizes,"original_harness":original,
            "unequal_block_sensitivity_at_reported_icc":exact,
            "note":"conditional on stated equal-marginal-variance/common ICC assumptions; no actual sports return estimation"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    a=p.parse_args();r=replay(a.source.resolve())
    print(json.dumps(r,indent=2))
    h=r["original_harness"];x=r["unequal_block_sensitivity_at_reported_icc"]["sensitivity"][h["icc"]]
    sys.exit(0 if abs(h["n_effective"]-x["effective_rows"])<1e-9 else 1)
