"""T3 first-half variance calibration (see PREREGISTRATION.md). Dev only. Research only; JDSB123 lines read-only, not redistributed."""
import os, sys, json, math, pickle, collections
from datetime import date, timedelta
import numpy as np, pandas as pd
from scipy.stats import norm
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_challenger_v22", "cbb_calibration_audit", "cbb_totals_ot"):
    sys.path.insert(0, os.path.join(H, "..", p))
import challenger_v2 as c2
from totals_t2 import ll, tce, TAILS

REG = "/workspace/odds_registry/odds_data/normalized/jdsb123_ncaam_oddsapi.parquet"
WINDOW, MIN_N, REPS = 1500, 300, 2000


def h1_lines(path=REG):
    d = pd.read_parquet(path, columns=["season", "sportsbook", "is_consensus", "market", "period", "side", "line", "price_american",
                                       "timestamp_utc", "commence_utc", "home_team_id", "away_team_id", "source_event_id"])
    d = d[(d.sportsbook == "draftkings") & (~d.is_consensus) & (d.period == "h1") & d.season.isin([2025, 2026]) & (d.timestamp_utc < d.commence_utc)]
    d = d.sort_values("timestamp_utc").groupby(["source_event_id", "market", "side"]).tail(1)
    out = {}
    for r in d.itertuples():
        e = out.setdefault((str(r.home_team_id), str(r.away_team_id), r.commence_utc[:10]), {})
        e[(r.market, r.side)] = (r.line, r.price_american)
    return out


def rolling(items):
    """items chronological (day, id, fg_t, h1_t, fg_m, h1_m) -> id -> (s_t, s_m, sd_t, sd_m) from prior WINDOW games, weekly refit."""
    by = collections.defaultdict(list)
    for it in items: by[it[0]].append(it)
    out = {}; hist = []; refit = None; cur = None
    for d in sorted(by):
        if refit is None or (d - refit).days >= 7:
            Hh = hist[-WINDOW:]
            if len(Hh) >= MIN_N:
                A = np.array([h[2:] for h in Hh], float)  # fg_t_pred, h1_t_act, fg_m_pred, h1_m_act (predictions vs actuals)
                s_t = A[:, 1].sum() / A[:, 0].sum()
                s_m = float((A[:, 2] * A[:, 3]).sum() / max((A[:, 2] ** 2).sum(), 1e-9))
                cur = (s_t, s_m, float(np.std(A[:, 1] - s_t * A[:, 0])), float(np.std(A[:, 3] - s_m * A[:, 2])))
            else:
                cur = None
            refit = d
        for it in by[d]: out[it[1]] = cur
        hist += by[d]
    return out


def build_rows(tab, lines=None):
    """-> {f'{segment}_{market}': (rows, pushes)}; used by main() and research/eval_harness."""
    tab = [x for x in tab if x["g"].get("h1_home") is not None]; tab.sort(key=lambda x: (x["g"]["utc"], x["g"]["id"]))
    R = rolling([(x["g"]["d"], x["g"]["id"], x["t"], x["g"]["h1_home"] + x["g"]["h1_away"], x["m"], x["g"]["h1_home"] - x["g"]["h1_away"]) for x in tab])
    L = h1_lines() if lines is None else lines
    segs = {"P1_2425_DK_h1_dec15+": lambda g: g["season"] == 2025, "P2_2526_DK_h1_to_2026-01-06": lambda g: g["season"] == 2026}
    built = {}
    for sname, f in segs.items():
        for mk in ("total", "spread"):
            rows = []; pushes = 0
            for x in tab:
                g = x["g"]
                if not f(g) or R.get(g["id"]) is None: continue
                ln = None
                for dd in (0, 1):
                    k = (g["home"], g["away"], (g["d"] + timedelta(days=dd)).isoformat())
                    if k in L: ln = L[k]; break
                if ln is None: continue
                s_t, s_m, sd_t, sd_m = R[g["id"]]
                if mk == "total":
                    if ("total", "over") not in ln or ("total", "under") not in ln: continue
                    line, po = ln[("total", "over")]; _, pu = ln[("total", "under")]
                    mu = s_t * x["t"]; act = g["h1_home"] + g["h1_away"]; sq, cal = math.sqrt(0.5) * x["sig_t"], sd_t
                    if act == line: pushes += 1; continue
                    y = 1.0 if act > line else 0.0; thr = line
                else:
                    if ("spread", "home") not in ln or ("spread", "away") not in ln: continue
                    sh, po = ln[("spread", "home")]; _, pu = ln[("spread", "away")]
                    mu = s_m * x["m"]; act = g["h1_home"] - g["h1_away"]; sq, cal = math.sqrt(0.5) * x["sig_m"], sd_m
                    thr = -sh
                    if act == thr: pushes += 1; continue
                    y = 1.0 if act > thr else 0.0
                if po is None or pu is None or np.isnan(po) or np.isnan(pu): continue
                rows.append(dict(d=g["d"], y=y, DK=c2.novig(po, pu), SQRT=float(norm.sf(thr, mu, sq)), CAL=float(norm.sf(thr, mu, cal)),
                                 SQRT_pit=float(norm.cdf(act, mu, sq)), CAL_pit=float(norm.cdf(act, mu, cal)),
                                 SQRT_z=abs(act - mu) / sq, CAL_z=abs(act - mu) / cal, sq=sq, cal=cal))
            built[f"{sname}_{mk}"] = (rows, pushes)
    return built


def main(cache, outp):
    tab = pickle.load(open(cache, "rb")); assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    built = build_rows(tab)
    res = {}
    for key, (rows, pushes) in built.items():
        if True:
            o = dict(n=len(rows), pushes_excluded=pushes)
            if not rows: res[key] = o; continue
            for k in ("DK", "SQRT", "CAL"):
                o[f"{k}_logloss"] = round(float(np.mean([ll(r[k], r["y"]) for r in rows])), 5)
                o[f"{k}_brier"] = round(float(np.mean([(r[k] - r["y"]) ** 2 for r in rows])), 5)
                if k != "DK":
                    o[f"{k}_cov1sd"] = round(float(np.mean([r[k + "_z"] <= 1 for r in rows])), 4)
                    o[f"{k}_cov2sd"] = round(float(np.mean([r[k + "_z"] <= 2 for r in rows])), 4)
                    o[f"{k}_tce"] = round(tce([r[k + "_pit"] for r in rows]), 4)
                    o[f"{k}_price_mae_vs_dk"] = round(float(np.mean([abs(r[k] - r["DK"]) for r in rows])), 4)
                    o[f"{k}_mean_sd"] = round(float(np.mean([r["sq" if k == "SQRT" else "cal"] for r in rows])), 3)
            days = sorted({r["d"] for r in rows}); di = {d: i for i, d in enumerate(days)}; nd = len(days)
            idx = np.array([di[r["d"]] for r in rows]); cnt = np.bincount(idx, minlength=nd).astype(float)
            ds = lambda v: np.bincount(idx, weights=np.asarray(v, float), minlength=nd)
            rng = np.random.default_rng(20261202)
            W = np.stack([np.bincount(rng.integers(0, nd, nd), minlength=nd) for _ in range(REPS)]).astype(float); N = W @ cnt
            q = lambda v: [round(float(np.percentile(v, 2.5)), 5), round(float(np.percentile(v, 97.5)), 5)]
            LLs = {k: ds([ll(r[k], r["y"]) for r in rows]) for k in ("DK", "SQRT", "CAL")}
            BRs = {k: ds([(r[k] - r["y"]) ** 2 for r in rows]) for k in ("DK", "SQRT", "CAL")}
            for a, b in (("CAL", "SQRT"), ("CAL", "DK"), ("SQRT", "DK")):
                o[f"{a}_minus_{b}_logloss_ci95"] = q((W @ LLs[a] - W @ LLs[b]) / N); o[f"{a}_minus_{b}_brier_ci95"] = q((W @ BRs[a] - W @ BRs[b]) / N)
            res[key] = o
    p1t, p1s = res["P1_2425_DK_h1_dec15+_total"], res["P1_2425_DK_h1_dec15+_spread"]
    ok = p1t["CAL_minus_SQRT_logloss_ci95"][1] < 0 and p1s["CAL_minus_SQRT_logloss_ci95"][1] < 0
    ok = ok and all(res[f"P2_2526_DK_h1_to_2026-01-06_{m}"].get("CAL_minus_SQRT_logloss_ci95", [0, 0])[0] <= 0 for m in ("total", "spread"))
    res["T3_verdict"] = "ACCEPT-AS-EVIDENCE (no promotion)" if ok else "REJECT"
    json.dump(res, open(outp, "w"), indent=1)
    return res


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2])
    print(json.dumps(r, indent=1))
