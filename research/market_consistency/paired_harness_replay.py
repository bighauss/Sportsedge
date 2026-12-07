"""Exact-head #664 backtest input-boundary probes, synthetic only.
Run with --source pointing to the reviewed research/backtest_harness directory.
No upstream receipt authentication is evaluated.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import sys
from v5_cross_market_audit import load

EXPECTED={
    "harness.py":"d0cf486e61eb9e6135bb57bd8819eb43ff8e062316393aec4cc8e466973256bb",
    "../shared_bootstrap.py":"368aa3219f8b125586b0050e0c0340cb07bdbb0f745fa5c1eec1625a16f3c67e",
}


def probe(src):
    hashes={p:hashlib.sha256((src/p).read_bytes()).hexdigest() for p in EXPECTED}
    if hashes!=EXPECTED:
        raise ValueError("not reviewed exact head")
    h=load(src/"harness.py","review_harness")
    base=dict(event_id="E",date="2026-01-01",market="total",selection="over",
              line="2.5",model_p=.6,push_p=0,price=-110,opp_price=-110,outcome="W")
    def run(rows):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.csv"
            with p.open("w",newline="") as f:
                w=csv.DictWriter(f,fieldnames=base.keys());w.writeheader();w.writerows(rows)
            a,r=h.load(p)
            return h.run(a,reps=20),r
    r,_=run([base,dict(base,line="2.50")])
    duplicate=r["flat_stake_ev_gt_threshold"]
    r,_=run([base,dict(base,selection="under",outcome="W")])
    both=r["flat_stake_ev_gt_threshold"]
    r,_=run([dict(base,event_id=str(i),model_p=.5) for i in range(6)])
    no_selection=r["flat_stake_ev_gt_threshold"]
    return {"source_sha256":hashes,
            "duplicate_semantic_line":{"selected":duplicate["n"],"units":duplicate["units"]},
            "contradictory_two_way_outcomes":{"selected":both["n"],"units":both["units"]},
            "zero_selected_power":{"selected":no_selection["n"],"power_n":r["power"]["n"],
                                   "reported_mde_roi":r["power"]["mde_roi"]},
            "scope":"direct legacy harness only; upstream canonical identity and receipt gates unassessed"}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",type=Path,required=True)
    r=probe(ap.parse_args().source.resolve())
    print(json.dumps(r,indent=2))
    sys.exit(0 if r["duplicate_semantic_line"]["selected"]<=1
             and r["contradictory_two_way_outcomes"]["selected"]<=1
             and r["zero_selected_power"]["power_n"]==0 else 1)
