"""Grid over challenger configs on DEV seasons only (2025=2024-25, 2026=2025-26). Season 2027 (2026-27) is the
untouched final holdout and is REMOVED here before any fitting."""
import json, sys, itertools
from datetime import date
from multiprocessing import Pool
import numpy as np
import challenger_v2 as c

DATA = sys.argv[1]; OUT = sys.argv[2]
ROWS = [r for r in c.load(DATA) if r["season"] in (2025, 2026)]
STARTS = {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)}
SEG = {"A_2425_dec15+": lambda g: g["season"] == 2025,
       "B_2526_dec15+": lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15),
       "E_2526_early": lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15)}


def evaluate(cfg):
    out = c.walk_forward(ROWS, cfg, STARTS)
    res = {}
    for k, f in SEG.items():
        ps = [x for x in out if f(x[0])]
        hs = np.array([x[0]["hs"] if cfg.target == "fg" else x[0]["h1_home"] for x in ps]); as_ = np.array([x[0]["as_"] if cfg.target == "fg" else x[0]["h1_away"] for x in ps])
        hp = np.array([x[1] for x in ps]); ap = np.array([x[2] for x in ps])
        res[k] = dict(n=len(ps), pts_mse=float(np.mean(((hp - hs) ** 2 + (ap - as_) ** 2) / 2)),
                      margin=c.point_metrics(hp - ap, hs - as_), total=c.point_metrics(hp + ap, hs + as_),
                      neutral_total_bias=float(np.mean([(x[1] + x[2]) - (hs_ + as__) for x, hs_, as__ in zip(ps, hs, as_) if x[0]["neutral"]] or [np.nan])))
    return dict(cfg=c.asdict(cfg), seg=res)


if __name__ == "__main__":
    target = sys.argv[3] if len(sys.argv) > 3 else "fg"
    grid = [c.Cfg(lam=l, half_life=h, mov_cap=m, rho=r, neutral_total=n, target=target)
            for l, h, m, r, n in itertools.product((0.05, 0.1, 0.25, 0.5), (None, 30, 60), (None, 25), (0.0, 0.5, 0.8), (False, True))]
    with Pool(8) as p:
        res = p.map(evaluate, grid)
    json.dump(res, open(OUT, "w"))
    print(len(res))
