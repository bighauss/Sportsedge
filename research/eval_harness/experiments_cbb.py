"""CBB experiments (E1-E5, T1-T4) re-scored through the harness's own metrics and bootstrap. Each experiment module supplies only
its pre-registered row-level predictions (build_rows / build / experiments); every number here is recomputed by the harness."""
import os, sys
import numpy as np
from . import metrics as M
from .bootstrap import DayBlock, ci
from .adapters.cbb import load_tab, DEFAULT_CACHE

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
for p in ("cbb_totals_ot", "cbb_totals_skew", "cbb_h1_variance", "cbb_ml_suppression", "cbb_ablations_v24", "cbb_challenger_v22",
          "cbb_calibration_audit", "cbb_challenger_v23", "cbb_hb_early"):
    if os.path.join(R, p) not in sys.path: sys.path.insert(0, os.path.join(R, p))
DATA = "/workspace/cbb_audit_grok/games_v22.jsonl"


def score_probs(rows, arms, ref, pairs, eps=1e-4, nd=5, extra=True):
    """rows: dicts with d, y, ref prob and arm probs (+ '<arm>_pit'). Returns harness metrics + paired CIs."""
    y = np.array([r["y"] for r in rows]); bs = DayBlock([r["d"] for r in rows])
    P = {k: np.array([r[k] for r in rows]) for k in [ref] + list(arms)}
    LL = {k: M.logloss(v, y, eps) for k, v in P.items()}; BR = {k: M.brier(v, y) for k, v in P.items()}
    o = dict(n=len(rows))
    for k in P:
        o[f"{k}_logloss"] = round(float(LL[k].mean()), nd); o[f"{k}_brier"] = round(float(BR[k].mean()), nd)
        if k != ref and extra:
            if f"{k}_pit" in rows[0]: o[f"{k}_tce"] = round(M.tce([r[f"{k}_pit"] for r in rows]), 4)
            o[f"{k}_price_mae_vs_{ref}"] = round(float(np.abs(P[k] - P[ref]).mean()), 4)
    for a, b in pairs:
        o[f"{a}_minus_{b}_logloss_ci95"] = ci(bs.mean(LL[a] - LL[b]), nd); o[f"{a}_minus_{b}_brier_ci95"] = ci(bs.mean(BR[a] - BR[b]), nd)
    return o


def t1_t2(tab):
    import totals_t2 as t2
    arms, built = t2.build_rows(tab); names = [a for a, _ in arms]
    pairs = [("SKEW", "NORMAL"), ("OTMIX", "NORMAL"), ("EMP", "NORMAL"), ("V23_SKEW", "V23"), ("V23_OTMIX", "V23"), ("V23_EMP", "V23")] + [(a, "DK") for a in names]
    return {s: dict(score_probs(rows, names, "DK", pairs), pushes_excluded=pu) for s, (rows, pu) in built.items()}


def t3(tab):
    import h1_variance as hv
    out = {}
    for k, (rows, pu) in hv.build_rows(tab).items():
        if not rows: out[k] = dict(n=0, pushes_excluded=pu); continue
        o = score_probs(rows, ["SQRT", "CAL"], "DK", [("CAL", "SQRT"), ("CAL", "DK"), ("SQRT", "DK")])
        for a in ("SQRT", "CAL"):
            o[f"{a}_cov1sd"] = round(float(np.mean([r[a + "_z"] <= 1 for r in rows])), 4)
        out[k] = dict(o, pushes_excluded=pu)
    return out


def _roi(B, nd=4):
    if not B: return dict(n=0)
    ret = np.array([b["ret"] for b in B])
    return dict(n=len(B), roi=round(float(ret.mean()), 4), roi_ci95=ci(DayBlock([b["d"] for b in B]).mean(ret), nd) if len(B) >= 20 else None,
                mean_clv_at_close=round(float(np.mean([M.clv(b["price"], b["q"]) for b in B])), 4))


def t4(tab):
    import ml_suppression as ms
    G, segs, built = ms.build(tab); out = {}
    for s, (S, plays) in built.items():
        rows = [dict(d=g["d"], y=g["y"], q=g["q"], p=g["p"], p_used=g["p_used"]) for g in S]
        o = score_probs(rows, ["p", "p_used"], "q", [("p_used", "q"), ("p", "q")], eps=1e-12, nd=5, extra=False)
        R_ = [b for b in plays if b["keep"]]; Sp = [b for b in plays if not b["keep"]]
        o.update(raw_claimed_ev20_count=sum(b["raw_ev"] >= .2 for b in plays), retained_claimed_ev20_count=sum(b["shrunk_ev"] >= .2 for b in R_),
                 raw_plays=_roi(plays), retained=_roi(R_), suppressed=_roi(Sp))
        out[s] = o
    return out


def e1_e5(data=DATA, cache=DEFAULT_CACHE):
    import run_ablations as ra
    out = {}
    for key, R_, preds, segs, primary, others in ra.experiments(data, cache):
        if key == "coverage": continue
        act = {r["g"]["id"]: r["actual"] - r["market"] for r in R_}; d_of = {r["g"]["id"]: r["g"]["d"] for r in R_}
        res = {}
        for sname, f in segs.items():
            ids = [r["g"]["id"] for r in R_ if f(r) and all(r["g"]["id"] in p for k, p in preds.items() if k != "DK")]
            if not ids: res[sname] = dict(n=0); continue
            err = {k: M.mae([0.0 if k == "DK" else p[i] for i in ids], [act[i] for i in ids]) for k, p in preds.items()}
            bs = DayBlock([d_of[i] for i in ids]); o = dict(n=len(ids))
            for k, e in err.items(): o[f"{k}_mae"] = round(float(e.mean()), 4)
            exp = key.split("_")[0]
            for b in ("B0", "v23ckpt", "DK"):
                o[f"{exp}_minus_{b}_ci95"] = ci(bs.mean(err[exp] - err[b]), 4)
            res[sname] = o
        p = res.get(primary, {})
        ok = bool(p.get("n")) and all(p[f"{exp}_minus_{b}_ci95"][1] < 0 for b in ("B0", "v23ckpt", "DK"))
        ok = ok and all(res[s][f"{exp}_minus_B0_ci95"][0] <= 0 for s in others if res.get(s, {}).get("n"))
        res["verdict"] = "ACCEPT" if ok else "REJECT"
        out[key] = res
    return out


def run_all(cache=DEFAULT_CACHE, data=DATA, with_ablations=True):
    tab = load_tab(cache)
    out = dict(T1_T2=t1_t2(tab), T3=t3(tab), T4=t4(tab))
    if with_ablations: out["E1_E5"] = e1_e5(data, cache)
    return out
