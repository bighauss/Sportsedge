"""Independent exact-source PGA #646 regression probes; synthetic only.

Usage: python research/market_consistency/pga_pr646_replay.py --source <directory>
Source: research/pga/hero_2026 at 18a434fedd76ead3e719085e5f990ea122be4bfc.
These probes target callable functions, not upstream wrapper coverage.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
from v5_cross_market_audit import load
from pga_field_contract import Field, placement

EXPECTED = {
    "price_card.py": "9ff0b0c69168c951057d0ffc54a01bf30b0c73bd95ec64b2763b2d920243b645",
    "sim_ext.py": "cb5a1f9c81d0ac12e8251c54b3bb8dbec038294c7749c8d5cf490468c3a83335",
}


def replay(source):
    hashes={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in EXPECTED}
    if hashes != EXPECTED:
        raise ValueError("source differs from reviewed exact head")
    sim=load(source/"sim_ext.py","pga_sim")
    price=load(source/"price_card.py","pga_price")
    scores=np.random.default_rng(99).integers(250,290,(50000,20))
    ids=tuple(map(str,range(20)))
    shares=sim.settle(scores,np.random.default_rng(1))
    errors={}
    for k in (5,10):
        alt=placement(Field("G",ids,20,True),"G",ids,scores,
                      np.full(scores.shape,"FINISHED"),k,
                      settlement="EXPLICIT_FRACTIONAL_DEAD_HEAT")
        errors[k]=max(abs(alt[p]["expected_fraction"]-shares["top"+str(k)][:,i].mean())
                      for i,p in enumerate(ids))
    pred={"card":[{"name":"A","top5":{"p":.5,"sens_min":.49,
                                     "fair_american":100,"mc_se":.002}}],
          "matchups_72h":{}}
    row={"player":"A","market":"top5","odds_american":"120"}
    statuses={}
    for n,r in (("missing_capture_clock",row),("future_capture_clock",dict(row,captured_utc="2099-01-01T00:00:00Z")),
                ("numeric_fractional_price",dict(row,odds_american=110.5)),
                ("string_fractional_price",dict(row,odds_american="110.5"))):
        statuses[n]=price.price(pred,[r])[0]["status"]
    pred["card"][0]["top5"]["p"]=float("nan")
    statuses["nan_probability"]=price.price(pred,[row])[0]["status"]
    return {"source_sha256":hashes,"dead_heat_max_difference":errors,
            "small_field_top5_share_sum":float(sim.settle(np.array([[280,282]]),
                np.random.default_rng(1))["top5"].sum()),
            "pricing_statuses":statuses,
            "scope":"direct helpers only; upstream field/time/schema gates are not assessed"}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",type=Path,required=True)
    r=replay(ap.parse_args().source)
    print(json.dumps(r,indent=2))
    sys.exit(0 if all(s=="REJECTED" for s in r["pricing_statuses"].values())
             and all(x<1e-12 for x in r["dead_heat_max_difference"].values()) else 1)
