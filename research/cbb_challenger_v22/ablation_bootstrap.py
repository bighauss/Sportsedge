"""Paired day-block bootstrap of each single-feature variant vs reference, pooled over dev segments A+B+E."""
import sys, os, json, collections
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ablate, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cbb_calibration_audit"))
import evaluate_v2 as ev

def per_game(name):
    r = ablate.evaluate(ablate.CONFIGS[name], keep=True)
    return name, {x["g"]["id"]: (x["g"]["d"], abs(x["m"] - x["am"]), abs(x["t"] - x["at"]),
                                 ((x["p"] - (1.0 if x["am"] > 0 else 0.0)) ** 2) if x["am"] != 0 else None) for x in r["_tab"]}

if __name__ == "__main__":
    ref = sys.argv[2]; names = list(ablate.CONFIGS)
    with Pool(8) as p:
        G = dict(p.map(per_game, names))
    R = {}
    for n in names:
        if n == ref: continue
        out = {}
        for j, met in ((1, "margin_abs_err"), (2, "total_abs_err"), (3, "brier")):
            by = collections.defaultdict(list)
            for gid, v in G[n].items():
                w = G[ref].get(gid)
                if w and v[j] is not None and w[j] is not None:
                    by[v[0]].append(v[j] - w[j])
            vals = [z for L in by.values() for z in L]
            out[met] = dict(n=len(vals), diff=float(np.mean(vals)), ci95=ev.block_bootstrap(by, n=1000))
        R[n] = out
        print(n, {k: (round(v["diff"], 4), [round(x, 4) for x in v["ci95"]]) for k, v in out.items()})
    json.dump(R, open(sys.argv[1], "w"), indent=1)
