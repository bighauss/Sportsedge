"""T1 (see PREREGISTRATION.md): skew-normal vs normal P(over) for FG totals. Dev only. Research only."""
import os, sys, json, math, pickle, collections
from datetime import date, timedelta
import numpy as np
from scipy.stats import skewnorm, norm
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_challenger_v22", "cbb_calibration_audit", "cbb_challenger_v23"):
    sys.path.insert(0, os.path.join(H, "..", p))
import evaluate_v22 as e22, challenger_v2 as c2, market_residual as mr

WINDOW, CLIP, REPS = 1500, 0.95, 2000


def skewnorm_params(mean, sd, g):
    """method of moments: skew-normal (a, loc, scale) with given mean, sd, skewness g (clipped to +-CLIP)."""
    g = max(-CLIP, min(CLIP, g))
    if abs(g) < 1e-9:
        return 0.0, mean, sd
    t = abs(g) ** (2 / 3)
    delta = math.copysign(math.sqrt((math.pi / 2) * t / (t + ((4 - math.pi) / 2) ** (2 / 3))), g)
    a = delta / math.sqrt(1 - delta ** 2)
    scale = sd / math.sqrt(1 - 2 * delta ** 2 / math.pi)
    loc = mean - scale * delta * math.sqrt(2 / math.pi)
    return a, loc, scale


def p_over(line, mean, sd, g=None):
    if g is None:
        return float(1 - norm.cdf(line, mean, sd))
    a, loc, scale = skewnorm_params(mean, sd, g)
    return float(skewnorm.sf(line, a, loc, scale))


def rolling_skew(items):
    """items: list of (day, id, residual) in chronological order -> id -> skewness of the last WINDOW residuals graded
    strictly before the weekly refit day containing that game."""
    by = collections.defaultdict(list)
    for d, i, r in items:
        by[d].append((i, r))
    out = {}; hist = []; refit = None; g = 0.0
    for d in sorted(by):
        if refit is None or (d - refit).days >= 7:
            z = np.array(hist[-WINDOW:])
            g = float(((z - z.mean()) ** 3).mean() / z.std() ** 3) if len(z) >= 300 else 0.0
            refit = d
        for i, _ in by[d]:
            out[i] = g
        hist += [r for _, r in by[d]]
    return out


def main(cache, outp):
    tab = pickle.load(open(cache, "rb")); assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    tab.sort(key=lambda x: (x["g"]["utc"], x["g"]["id"]))
    v23 = {r["g"]["id"]: r["pred_resid"] for r in mr.walk(mr.market_rows(tab, "total"), "total", 200, date(2025, 1, 1))}
    # v23 mean needs the market total of the row's book (DK else ESPN BET), as in the checkpoint
    v23mean = {}
    for r in mr.market_rows(tab, "total"):
        if r["g"]["id"] in v23:
            v23mean[r["g"]["id"]] = r["market"] + v23[r["g"]["id"]]
    g22 = rolling_skew([(x["g"]["d"], x["g"]["id"], x["at"] - x["t"]) for x in tab])
    g23 = rolling_skew([(x["g"]["d"], x["g"]["id"], x["at"] - v23mean[x["g"]["id"]]) for x in tab if x["g"]["id"] in v23mean])
    segs = {"S1_2526_DK_dec15+": ("DraftKings", lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15)),
            "S2_2526_DK_early": ("DraftKings", lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15)),
            "S3_2425_ESPNBET_dec15+": ("ESPN BET", lambda g: g["season"] == 2025)}
    res = dict(skew_path_v22=sorted({round(v, 3) for v in g22.values()}))
    for sname, (book, f) in segs.items():
        R = []
        for x in tab:
            g = x["g"]; o = g.get("odds", {}).get(book)
            if not f(g) or not o or g["id"] not in v23mean:
                continue
            cl = o["close"]
            if not e22.consistent(cl) or cl["total"] is None or cl["over_price"] is None or cl["under_price"] is None or x["at"] == cl["total"]:
                continue
            L = cl["total"]; y = 1.0 if x["at"] > L else 0.0
            P = dict(DK=c2.novig(cl["over_price"], cl["under_price"]), NORMAL=p_over(L, x["t"], x["sig_t"]),
                     SKEW=p_over(L, x["t"], x["sig_t"], g22[g["id"]]), V23=p_over(L, v23mean[g["id"]], x["sig_t"]),
                     V23_SKEW=p_over(L, v23mean[g["id"]], x["sig_t"], g23.get(g["id"], 0.0)))
            R.append((g["d"], y, P))
        ll = lambda p, y: -(y * math.log(min(max(p, 1e-6), 1 - 1e-6)) + (1 - y) * math.log(min(max(1 - p, 1e-6), 1 - 1e-6)))
        out = dict(n=len(R))
        for k in ("DK", "NORMAL", "SKEW", "V23", "V23_SKEW"):
            out[f"{k}_logloss"] = round(float(np.mean([ll(P[k], y) for _, y, P in R])), 5)
            out[f"{k}_brier"] = round(float(np.mean([(P[k] - y) ** 2 for _, y, P in R])), 5)
        by = collections.defaultdict(list)
        for d, y, P in R: by[d].append((y, P))
        days = sorted(by); rng = np.random.default_rng(20261202)
        pairs = [("SKEW", "NORMAL"), ("SKEW", "DK"), ("V23_SKEW", "V23"), ("V23_SKEW", "DK"), ("NORMAL", "DK"), ("V23", "DK")]
        D = {p: ([], []) for p in pairs}
        for _ in range(REPS):
            L_ = [z for j in rng.integers(0, len(days), len(days)) for z in by[days[j]]]
            for a, b in pairs:
                D[(a, b)][0].append(np.mean([ll(P[a], y) - ll(P[b], y) for y, P in L_]))
                D[(a, b)][1].append(np.mean([(P[a] - y) ** 2 - (P[b] - y) ** 2 for y, P in L_]))
        for a, b in pairs:
            out[f"{a}_minus_{b}_logloss_ci95"] = [round(float(np.percentile(D[(a, b)][0], q)), 5) for q in (2.5, 97.5)]
            out[f"{a}_minus_{b}_brier_ci95"] = [round(float(np.percentile(D[(a, b)][1], q)), 5) for q in (2.5, 97.5)]
        out["over_rate"] = round(float(np.mean([y for _, y, _ in R])), 4)
        res[sname] = out
    def verdict(a, b):
        s1 = res["S1_2526_DK_dec15+"]
        ok = s1[f"{a}_minus_{b}_logloss_ci95"][1] < 0 and s1[f"{a}_minus_DK_logloss_ci95"][1] < 0
        ok = ok and all(res[s][f"{a}_minus_{b}_logloss_ci95"][0] <= 0 for s in ("S2_2526_DK_early", "S3_2425_ESPNBET_dec15+"))
        return "ACCEPT-AS-EVIDENCE (no promotion)" if ok else "REJECT"
    res["verdict_SKEW"] = verdict("SKEW", "NORMAL"); res["verdict_V23_SKEW"] = verdict("V23_SKEW", "V23")
    json.dump(res, open(outp, "w"), indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "skew_path_v22"}, indent=1)); print("skew path", res["skew_path_v22"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
