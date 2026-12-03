"""T2 (OT mixture + empirical arms) and T1b (extra metrics for T1 arms). See PREREGISTRATION.md / PREREG_ADDENDUM_T1b.md.
Dev only; spent holdout never loaded. Research only; production pricer untouched."""
import os, sys, json, math, pickle, collections
from datetime import date
import numpy as np
from scipy.stats import norm, skewnorm
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_challenger_v22", "cbb_calibration_audit", "cbb_challenger_v23", "cbb_totals_skew"):
    sys.path.insert(0, os.path.join(H, "..", p))
import evaluate_v22 as e22, challenger_v2 as c2, market_residual as mr, totals_skew as ts

WINDOW, MIN_N, REPS = 1500, 300, 2000
TAILS = [(">", 0.90), (">", 0.95), (">", 0.975), ("<", 0.10), ("<", 0.05), ("<", 0.025)]


def rolling_params(items):
    """items: chronological (day, id, resid, is_ot, sd). Returns id -> params from the last WINDOW graded games before the
    weekly refit day: skew, ot (mu_ot, sd_ot, sd_reg) or None, emp (sorted standardized residuals) or None."""
    by = collections.defaultdict(list)
    for it in items:
        by[it[0]].append(it)
    out = {}; hist = []; refit = None; cur = None
    for d in sorted(by):
        if refit is None or (d - refit).days >= 7:
            Hh = hist[-WINDOW:]
            if len(Hh) >= MIN_N:
                z = np.array([h[2] for h in Hh]); zs = np.sort(np.array([h[2] / h[4] for h in Hh]))
                ot = np.array([h[2] for h in Hh if h[3]]); reg = np.array([h[2] for h in Hh if not h[3]])
                skew = float(((z - z.mean()) ** 3).mean() / z.std() ** 3)
                otp = (float(ot.mean() - reg.mean()), float(max(ot.std(), 1.0)), float(reg.std())) if len(ot) >= 20 else None
                cur = dict(skew=skew, ot=otp, emp=zs)
            else:
                cur = dict(skew=0.0, ot=None, emp=None)
            refit = d
        for it in by[d]:
            out[it[1]] = cur
        hist += by[d]
    return out


def dist_fns(kind, mu, sd, prm, mu_m=None, sd_m=None):
    """returns (sf(x), cdf(x)) for the arm."""
    if kind == "NORMAL" or (kind == "OTMIX" and prm["ot"] is None) or (kind == "EMP" and prm["emp"] is None):
        return (lambda x: float(norm.sf(x, mu, sd))), (lambda x: float(norm.cdf(x, mu, sd)))
    if kind == "SKEW":
        a, loc, sc = ts.skewnorm_params(mu, sd, prm["skew"])
        return (lambda x: float(skewnorm.sf(x, a, loc, sc))), (lambda x: float(skewnorm.cdf(x, a, loc, sc)))
    if kind == "OTMIX":
        mu_ot, sd_ot, sd_reg = prm["ot"]
        pi = min(0.5, float(norm.pdf(mu_m / sd_m) / sd_m))
        mr_ = mu - pi * mu_ot; so = math.sqrt(sd_reg ** 2 + sd_ot ** 2)
        cdf = lambda x: float((1 - pi) * norm.cdf(x, mr_, sd_reg) + pi * norm.cdf(x, mr_ + mu_ot, so))
        return (lambda x: 1 - cdf(x)), cdf
    if kind == "EMP":
        zs = prm["emp"]; n = len(zs)
        cdf = lambda x: float(np.searchsorted(zs, (x - mu) / sd, side="right") / n)
        return (lambda x: 1 - cdf(x)), cdf
    raise ValueError(kind)


def ll(p, y):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def tce(pits):
    pits = np.asarray(pits)
    devs = [abs(((pits > q) if s == ">" else (pits < q)).mean() - ((1 - q) if s == ">" else q)) for s, q in TAILS]
    return float(np.mean(devs))


def build_rows(tab):
    """-> (arms, {segment: (rows, pushes)}). Row-level probabilities/PITs used by main() and by research/eval_harness."""
    tab = sorted(tab, key=lambda x: (x["g"]["utc"], x["g"]["id"]))
    v23 = {}
    for r in mr.market_rows(tab, "total"):
        pass
    pr = {r["g"]["id"]: r["pred_resid"] for r in mr.walk(mr.market_rows(tab, "total"), "total", 200, date(2025, 1, 1))}
    for r in mr.market_rows(tab, "total"):
        if r["g"]["id"] in pr:
            v23[r["g"]["id"]] = r["market"] + pr[r["g"]["id"]]
    P22 = rolling_params([(x["g"]["d"], x["g"]["id"], x["at"] - x["t"], x["g"]["periods"] > 2, x["sig_t"]) for x in tab])
    P23 = rolling_params([(x["g"]["d"], x["g"]["id"], x["at"] - v23[x["g"]["id"]], x["g"]["periods"] > 2, x["sig_t"]) for x in tab if x["g"]["id"] in v23])
    arms = [("NORMAL", "v22"), ("SKEW", "v22"), ("OTMIX", "v22"), ("EMP", "v22"), ("V23", "v23"), ("V23_SKEW", "v23"), ("V23_OTMIX", "v23"), ("V23_EMP", "v23")]
    segs = {"S1_2526_DK_dec15+": ("DraftKings", lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15)),
            "S2_2526_DK_early": ("DraftKings", lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15)),
            "S3_2425_ESPNBET_dec15+": ("ESPN BET", lambda g: g["season"] == 2025)}
    built = {}
    for sname, (book, f) in segs.items():
        rows = []; pushes = 0
        for x in tab:
            g = x["g"]; o = g.get("odds", {}).get(book)
            if not f(g) or not o or g["id"] not in v23 or g["id"] not in P23:
                continue
            cl = o["close"]
            if not e22.consistent(cl) or cl["total"] is None or cl["over_price"] is None or cl["under_price"] is None:
                continue
            L = cl["total"]
            if x["at"] == L:
                pushes += 1; continue
            y = 1.0 if x["at"] > L else 0.0; pdk = c2.novig(cl["over_price"], cl["under_price"])
            rec = dict(d=g["d"], y=y, DK=pdk)
            for name, base in arms:
                kind = name.replace("V23_", "") if name != "V23" else "NORMAL"
                mu = x["t"] if base == "v22" else v23[g["id"]]; prm = P22[g["id"]] if base == "v22" else P23[g["id"]]
                sf, cdf = dist_fns(kind, mu, x["sig_t"], prm, mu_m=x["m"], sd_m=x["sig_m"])
                rec[name] = sf(L); rec[name + "_pit"] = cdf(x["at"])
            rows.append(rec)
        built[sname] = (rows, pushes)
    return arms, built


def main(cache, outp):
    tab = pickle.load(open(cache, "rb")); assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    arms, built = build_rows(tab)
    res = {}
    for sname, (rows, pushes) in built.items():
        names = ["DK"] + [a for a, _ in arms]
        o = dict(n=len(rows), pushes_excluded=pushes, over_rate=round(float(np.mean([r["y"] for r in rows])), 4))
        for k in names:
            o[f"{k}_logloss"] = round(float(np.mean([ll(r[k], r["y"]) for r in rows])), 5)
            o[f"{k}_brier"] = round(float(np.mean([(r[k] - r["y"]) ** 2 for r in rows])), 5)
            if k != "DK":
                o[f"{k}_tce"] = round(tce([r[k + "_pit"] for r in rows]), 4)
                o[f"{k}_tails"] = {f"{s}{q}": round(float(np.mean([(r[k + "_pit"] > q) if s == ">" else (r[k + "_pit"] < q) for r in rows])), 4) for s, q in TAILS}
                o[f"{k}_price_mae_vs_dk"] = round(float(np.mean([abs(r[k] - r["DK"]) for r in rows])), 4)
                o[f"{k}_share_gap_gt_0.10"] = round(float(np.mean([abs(r[k] - r["DK"]) > 0.10 for r in rows])), 4)
        days = sorted({r["d"] for r in rows}); di = {d: i for i, d in enumerate(days)}; nd = len(days)
        idx = np.array([di[r["d"]] for r in rows]); cnt = np.bincount(idx, minlength=nd).astype(float)
        daysum = lambda v: np.bincount(idx, weights=np.asarray(v, float), minlength=nd)
        LL = {k: daysum([ll(r[k], r["y"]) for r in rows]) for k in names}
        BR = {k: daysum([(r[k] - r["y"]) ** 2 for r in rows]) for k in names}
        PG = {k: daysum([abs(r[k] - r["DK"]) for r in rows]) for k in names if k != "DK"}
        TL = {k: [daysum([(r[k + "_pit"] > qq) if sgn == ">" else (r[k + "_pit"] < qq) for r in rows]) for sgn, qq in TAILS] for k in names if k != "DK"}
        nom = np.array([(1 - qq) if sgn == ">" else qq for sgn, qq in TAILS])
        rng = np.random.default_rng(20261202)
        W = np.stack([np.bincount(rng.integers(0, nd, nd), minlength=nd) for _ in range(REPS)]).astype(float)  # REPS x nd day weights
        N = W @ cnt
        mean = lambda dsum: (W @ dsum) / N
        tcev = lambda k: np.mean(np.abs(np.stack([(W @ t) / N for t in TL[k]], 1) - nom), 1)
        q = lambda v: [round(float(np.percentile(v, 2.5)), 5), round(float(np.percentile(v, 97.5)), 5)]
        pairs = [("SKEW", "NORMAL"), ("OTMIX", "NORMAL"), ("EMP", "NORMAL"), ("V23_SKEW", "V23"), ("V23_OTMIX", "V23"), ("V23_EMP", "V23")] + [(a, "DK") for a, _ in arms]
        for a, b in pairs:
            o[f"{a}_minus_{b}_logloss_ci95"] = q(mean(LL[a]) - mean(LL[b])); o[f"{a}_minus_{b}_brier_ci95"] = q(mean(BR[a]) - mean(BR[b]))
            if b != "DK":
                o[f"{a}_minus_{b}_tce_ci95"] = q(tcev(a) - tcev(b)); o[f"{a}_minus_{b}_price_mae_ci95"] = q(mean(PG[a]) - mean(PG[b]))
        for k in names:
            if k != "DK":
                o[f"{k}_tce_ci95"] = q(tcev(k))
        res[sname] = o
    def verdict(a, b):
        s1 = res["S1_2526_DK_dec15+"]
        ok = s1[f"{a}_minus_{b}_logloss_ci95"][1] < 0 and s1[f"{a}_minus_DK_logloss_ci95"][1] < 0
        ok = ok and all(res[s][f"{a}_minus_{b}_logloss_ci95"][0] <= 0 for s in ("S2_2526_DK_early", "S3_2425_ESPNBET_dec15+"))
        return "ACCEPT-AS-EVIDENCE (no promotion)" if ok else "REJECT"
    res["T2_verdicts"] = {f"{a}_vs_{b}": verdict(a, b) for a, b in (("OTMIX", "NORMAL"), ("EMP", "NORMAL"), ("V23_OTMIX", "V23"), ("V23_EMP", "V23"))}
    res["T1_verdicts_locked"] = {"SKEW_vs_NORMAL": "REJECT (T1, ca6c5e0)", "V23_SKEW_vs_V23": "REJECT (T1)"}
    json.dump(res, open(outp, "w"), indent=1)
    return res


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2])
    print(json.dumps(r["T2_verdicts"]))
    for s in ("S1_2526_DK_dec15+", "S2_2526_DK_early", "S3_2425_ESPNBET_dec15+"):
        o = r[s]; print(s, "n", o["n"], "push", o["pushes_excluded"])
        for k in ("DK", "NORMAL", "SKEW", "OTMIX", "EMP", "V23", "V23_SKEW", "V23_OTMIX", "V23_EMP"):
            print("  ", k, o[f"{k}_logloss"], o[f"{k}_brier"], o.get(f"{k}_tce"), o.get(f"{k}_price_mae_vs_dk"))
