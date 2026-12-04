"""Single-feature ablations, dev seasons only (2024-25, 2025-26). Season 2027 rows are dropped before fitting."""
import json, sys, os
from datetime import date
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cbb_calibration_audit"))
import challenger_v2 as c2, evaluate_v2 as ev
import challenger_v22 as v

DATA = os.environ.get("CBB_V22_DATA", "/workspace/cbb_audit_grok/games_v22.jsonl")
ROWS = [r for r in c2.load(DATA) if r["season"] in (2025, 2026)]
STARTS = {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)}
SEG = {"A_2425_dec15+": lambda g: g["season"] == 2025,
       "B_2526_dec15+": lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15),
       "E_2526_nov17-dec14": lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15)}


def evaluate(cfg, keep=False):
    out = v.walk_forward(ROWS, cfg, STARTS)
    rc = v.recalibrated(out, cfg)
    tab = ev.table(rc, sig=ev.rolling_sigma(rc))
    res = {}
    for k, f in SEG.items():
        rows = [x for x in tab if f(x["g"])]
        s = ev.summarize(rows)
        s["bias"] = {kk: vv for kk, vv in ev.bias_tables(rows).items() if "neutral" in kk or "quintile" in kk or kk.endswith("|all")}
        early = [x for x in rows if min(x["g"].get("gp_home", 99), x["g"].get("gp_away", 99)) < v.EARLY_GP]
        s["early_total"] = c2.point_metrics([x["t"] for x in early], [x["at"] for x in early]) if early else None
        res[k] = s
    r = dict(cfg=v.asdict(cfg), seg=res)
    if keep:
        r["_tab"] = tab
    return r


CONFIGS = {
    "v2.1_equiv": v.Cfg22(group_recal=False),
    "base_group_recal": v.Cfg22(),
    "+rest": v.Cfg22(feats=("rest",)),
    "+b2b": v.Cfg22(feats=("b2b",)),
    "+travel": v.Cfg22(feats=("travel",)),
    "+instate": v.Cfg22(feats=("instate",)),
    "+team_hca": v.Cfg22(feats=("team_hca",)),
    "+tempo": v.Cfg22(feats=("tempo",)),
}

if __name__ == "__main__":
    names = sys.argv[2].split(",") if len(sys.argv) > 2 else list(CONFIGS)
    with Pool(min(8, len(names))) as p:
        res = p.map(evaluate, [CONFIGS[n] for n in names])
    out = dict(zip(names, res))
    json.dump(out, open(sys.argv[1], "w"), indent=1, default=str)
    for n, r in out.items():
        line = [n]
        for k, s in r["seg"].items():
            line.append(f"{k[:1]} mMAE {s['margin']['mae']:.3f} tMAE {s['total']['mae']:.3f} Brier {s['win']['brier']:.4f} LL {s['win']['logloss']:.4f}")
        print(" | ".join(line))
