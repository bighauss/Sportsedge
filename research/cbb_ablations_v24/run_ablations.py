"""Runs E1-E5 exactly as pre-registered in PREREGISTRATION.md. Dev only."""
import os, sys, json, pickle, collections
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
for p in ("cbb_calibration_audit", "cbb_challenger_v22", "cbb_challenger_v23", "cbb_hb_early"):
    sys.path.insert(0, os.path.join(H, "..", p))
import features as F, market_residual as mr, challenger_v2 as c2, returning_minutes as rm

PD = "/workspace/cbb_audit_grok/player_data"


def ridge_walk(R, extra, start, min_train=500, season_only=False):
    """B0 (+ optional extra key). R rows from mr.market_rows plus feature keys. Returns id -> predicted residual."""
    R = sorted(R, key=lambda r: (r["g"]["utc"], r["g"]["id"])); by = collections.defaultdict(list)
    for r in R:
        by[r["g"]["d"]].append(r)
    out = {}; w = None; md = None
    def X(r):
        x = [1.0, 0.0 if r["g"]["neutral"] else 1.0, r["model"] - r["market"]]
        if extra:
            x.append(r[extra])
        return x
    for d in sorted(by):
        if d < start:
            continue
        if w is None or (d - md).days >= 7:
            tr = [r for r in R if r["g"]["d"] < d and (not season_only or r["g"]["season"] == by[d][0]["g"]["season"])]
            if len(tr) < min_train:
                continue
            A = np.array([X(r) for r in tr]); y = np.array([r["actual"] - r["market"] for r in tr])
            w = np.linalg.solve(A.T @ A + 1e-3 * np.eye(A.shape[1]), A.T @ y); md = d
        for r in by[d]:
            out[r["g"]["id"]] = float(np.array(X(r)) @ w)
    return out


def boot(ids, err, d_of, a, b):
    days = sorted({d_of[i] for i in ids}); dix = collections.defaultdict(list)
    for i in ids:
        dix[d_of[i]].append(i)
    rng = np.random.default_rng(20261202); D = []
    for _ in range(2000):
        J = [i for j in rng.integers(0, len(days), len(days)) for i in dix[days[j]]]
        D.append(np.mean([err[a][i] for i in J]) - np.mean([err[b][i] for i in J]))
    return [round(float(np.percentile(D, 2.5)), 4), round(float(np.percentile(D, 97.5)), 4)]


def evaluate(R, preds, segs):
    """preds: name -> id -> predicted residual ('DK' = 0). Returns per segment MAE and CIs of exp vs others."""
    res = {}
    act = {r["g"]["id"]: r["actual"] - r["market"] for r in R}; d_of = {r["g"]["id"]: r["g"]["d"] for r in R}
    for sname, f in segs.items():
        ids = [r["g"]["id"] for r in R if f(r) and all(r["g"]["id"] in p for k, p in preds.items() if k != "DK")]
        if not ids:
            res[sname] = dict(n=0); continue
        err = {k: {i: abs(act[i] - (0.0 if k == "DK" else p[i])) for i in ids} for k, p in preds.items()}
        o = dict(n=len(ids), **{f"{k}_mae": round(float(np.mean(list(e.values()))), 4) for k, e in err.items()})
        for k in preds:
            if k.startswith("E"):
                for b in ("B0", "v23ckpt", "DK"):
                    if b in preds:
                        o[f"{k}_minus_{b}_ci95"] = boot(ids, err, d_of, k, b)
        res[sname] = o
    return res


def verdict(r, exp, primary, others):
    p = r.get(primary, {})
    if not p.get("n"):
        return "NO_DATA"
    ok = all(p.get(f"{exp}_minus_{b}_ci95", [0, 0])[1] < 0 for b in ("B0", "v23ckpt", "DK"))
    ok = ok and all(r.get(s, {}).get(f"{exp}_minus_B0_ci95", [0, 0])[0] <= 0 for s in others if r.get(s, {}).get("n"))
    return "ACCEPT" if ok else "REJECT"


def experiments(data, cache):
    """Yield (key, R, preds, segs, primary, others) for E1-E5 exactly as pre-registered; used by main() and research/eval_harness."""
    tab = pickle.load(open(cache, "rb")); assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
    segs = {"S1_2526_DK_dec15+": lambda r: r["book"] == "DraftKings" and r["g"]["season"] == 2026 and r["g"]["d"] >= date(2025, 12, 15),
            "S2_2526_DK_early": lambda r: r["book"] == "DraftKings" and r["g"]["season"] == 2026 and r["g"]["d"] < date(2025, 12, 15),
            "S3_2425_ESPNBET_jan1+": lambda r: r["book"] == "ESPN BET" and r["g"]["season"] == 2025}
    start = date(2025, 1, 1)
    val = {2025: F.roster_value(f"{PD}/mbb_player_value_2024.parquet", f"{PD}/rosters_2025.parquet"),
           2026: F.roster_value(f"{PD}/mbb_player_value_2025.parquet", f"{PD}/rosters_2026.parquet")}
    ret = {2025: rm.team_inputs(f"{PD}/player_box_2024.parquet", f"{PD}/rosters_2025.parquet"),
           2026: rm.team_inputs(f"{PD}/player_box_2025.parquet", f"{PD}/rosters_2026.parquet")}
    effp = F.eff_pace_predictions(rows)
    hbm = F.hb_early(rows)
    yield "coverage", dict(player_value_teams={s: len(v) for s, v in val.items()}, continuity_teams={s: len(v) for s, v in ret.items()},
                           eff_pace_games=len(effp), hb_games=len(hbm)), None, None, None, None
    v23 = {k: {r["g"]["id"]: r["pred_resid"] for r in mr.walk(mr.market_rows(tab, k), k, 200, start)} for k in ("margin", "total")}
    for kind, exps in (("margin", ("E1", "E2", "E3")), ("total", ("E4",))):
        R0 = mr.market_rows(tab, kind)
        for exp in exps:
            R = []
            for r in R0:
                g = r["g"]; s = g["season"]; r = dict(r)
                if exp == "E1":
                    if g["home"] not in val[s] or g["away"] not in val[s]: continue
                    r["x"] = val[s][g["home"]]["delta"] - val[s][g["away"]]["delta"]
                elif exp == "E2":
                    if g["home"] not in ret[s] or g["away"] not in ret[s]: continue
                    r["x"] = ret[s][g["home"]]["ret"] - ret[s][g["away"]]["ret"]
                elif exp == "E3":
                    if g["id"] not in effp: continue
                    r["x"] = effp[g["id"]][0] - r["market"]
                elif exp == "E4":
                    if g["id"] not in effp: continue
                    r["x"] = effp[g["id"]][1] - r["market"]
                R.append(r)
            preds = {"DK": None, "B0": ridge_walk(R, None, start), "v23ckpt": v23[kind], exp: ridge_walk(R, "x", start)}
            yield f"{exp}_{kind}", R, preds, segs, "S1_2526_DK_dec15+", ["S2_2526_DK_early", "S3_2425_ESPNBET_jan1+"]
    # E5: early 2025-26 only, coefficients fit within season (min 150 prior rows); B0 refit identically for control
    R = [dict(r, x=hbm[r["g"]["id"]] - r["market"]) for r in mr.market_rows(tab, "margin") if r["g"]["id"] in hbm]
    preds = {"DK": None, "B0": ridge_walk(R, None, date(2025, 11, 17), min_train=150, season_only=True), "v23ckpt": v23["margin"],
             "E5": ridge_walk(R, "x", date(2025, 11, 17), min_train=150, season_only=True)}
    yield "E5_margin", R, preds, {"S2_2526_DK_early": segs["S2_2526_DK_early"]}, "S2_2526_DK_early", []


def main(data, cache, outp):
    out = {}
    for key, R, preds, segs, primary, others in experiments(data, cache):
        if key == "coverage":
            out["coverage"] = R; continue
        res = evaluate(R, preds, segs)
        res["verdict"] = verdict(res, key.split("_")[0], primary, others)
        out[key] = res; print(key, json.dumps(res))
    json.dump(out, open(outp, "w"), indent=1, default=str)


if __name__ == "__main__":
    main(*sys.argv[1:4])
