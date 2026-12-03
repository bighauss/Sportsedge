"""Accuracy breakdown: frozen v2.2 base / v2.3 checkpoint (tag cbb-challenger-v23-checkpoint-20261202) vs the SAME closing snapshot.
DEV seasons only (2024-25 ESPN BET; 2025-26 DraftKings). Spent 2026-11-10..12-01 holdout never loaded. PAPER / 0u / NON_COUNTED.
Books are never pooled: each block is one sportsbook. Closing lines come from ESPN core odds (no timestamps).
Bootstrap: paired day-block, 2000 reps, seed 20261202."""
import sys, os, json, math, pickle, collections
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_challenger_v22", "cbb_calibration_audit", "cbb_challenger_v23"):
    sys.path.insert(0, os.path.join(H, "..", p))
import evaluate_v22 as e22, challenger_v2 as c2, market_residual as mr

REPS = 2000


def phase(d, season):
    if d < date(season - 1, 12, 15): return "early(<Dec15)"
    if d < date(season, 2, 1): return "mid(Dec15-Jan31)"
    return "late(Feb1+)"


def boot(byday, f):
    days = sorted(byday); rng = np.random.default_rng(20261202); out = []
    for _ in range(REPS):
        L = [z for j in rng.integers(0, len(days), len(days)) for z in byday[days[j]]]
        out.append(f(L))
    return [round(float(np.percentile(out, 2.5)), 4), round(float(np.percentile(out, 97.5)), 4)]


def roi_block(B):
    if not B: return dict(n=0)
    by = collections.defaultdict(list)
    for b in B: by[b["d"]].append(b)
    r = np.array([b["ret"] for b in B])
    return dict(n=len(B), win_rate=round(float(np.mean([b["won"] for b in B])), 4), roi=round(float(r.mean()), 4),
                roi_ci95=boot(by, lambda L: np.mean([z["ret"] for z in L])) if len(B) >= 20 else None,
                model_p=round(float(np.mean([b["p"] for b in B])), 4),
                market_novig_p=round(float(np.mean([b["q"] for b in B])), 4) if B[0].get("q") is not None else None)


def err_block(R, keys):
    """R rows with 'd' and abs errors per key; MAE + CI of (key - market)."""
    if not R: return dict(n=0)
    by = collections.defaultdict(list)
    for r in R: by[r["d"]].append(r)
    out = dict(n=len(R))
    for k in keys:
        out[f"{k}_mae"] = round(float(np.mean([r[k] for r in R])), 4)
        if k != "market" and len(R) >= 30:
            out[f"{k}_minus_market_ci95"] = boot(by, lambda L, k=k: np.mean([z[k] for z in L]) - np.mean([z["market"] for z in L]))
    return out


def ev_b(e):
    return "0-5%" if e < .05 else "5-10%" if e < .10 else "10-20%" if e < .20 else "20%+"


def odds_b(price):
    return ("<=-300" if price <= -300 else "-299..-150" if price <= -150 else "-149..+149" if price < 150 else
            "+150..+299" if price < 300 else "+300..+599" if price < 600 else "+600+")


def run(tab, book, seg_filter, v23):
    rows = [x for x in tab if seg_filter(x) and book in x["g"].get("odds", {}) and e22.consistent(x["g"]["odds"][book]["close"])]
    out = {}
    # ---------- spread (margin) ----------
    S = []; SB = []
    for x in rows:
        cl = x["g"]["odds"][book]["close"]; g = x["g"]; km = -cl["spread_home"]
        r = dict(d=g["d"], phase=phase(g["d"], g["season"]), market=abs(km - x["am"]), v22=abs(x["m"] - x["am"]))
        if g["id"] in v23["margin"]:
            r["v23"] = abs(km + v23["margin"][g["id"]] - x["am"])
        S.append(r)
        pa, pb = cl["spread_home_price"], cl["spread_away_price"]
        if pa is not None and pb is not None and x["am"] != km:
            p_home_cover = 1 - c2.phi((km - x["m"]) / x["sig_m"])
            for sp, price, won in ((p_home_cover, pa, x["am"] > km), (1 - p_home_cover, pb, x["am"] < km)):
                e = sp * e22.payout(price) - (1 - sp)
                if e > 0:
                    SB.append(dict(d=g["d"], phase=phase(g["d"], g["season"]), p=sp, ev=e, won=float(won),
                                   ret=e22.payout(price) if won else -1.0, fav=(km > 0) == (sp is p_home_cover), absline=abs(km)))
    S3 = [r for r in S if "v23" in r]
    out["spread"] = dict(all=err_block(S3, ["market", "v22", "v23"]),
                         by_phase={p: err_block([r for r in S3 if r["phase"] == p], ["market", "v22", "v23"]) for p in sorted({r["phase"] for r in S3})},
                         v22_ats_by_ev={b: roi_block([z for z in SB if ev_b(z["ev"]) == b]) for b in ("0-5%", "5-10%", "10-20%", "20%+")},
                         v22_ats_fav_dog={k: roi_block([z for z in SB if z["fav"] == f]) for k, f in (("favorite", True), ("underdog", False))},
                         v22_ats_by_line={k: roi_block([z for z in SB if lo <= z["absline"] < hi]) for k, lo, hi in (("0-4.5", 0, 5), ("5-9.5", 5, 10), ("10-14.5", 10, 15), ("15+", 15, 99))})
    # ---------- total ----------
    T = []; TB = []
    for x in rows:
        cl = x["g"]["odds"][book]["close"]; g = x["g"]
        if cl["total"] is None: continue
        kt = cl["total"]
        r = dict(d=g["d"], phase=phase(g["d"], g["season"]), market=abs(kt - x["at"]), v22=abs(x["t"] - x["at"]))
        if g["id"] in v23["total"]:
            r["v23"] = abs(kt + v23["total"][g["id"]] - x["at"])
        T.append(r)
        pa, pb = cl["over_price"], cl["under_price"]
        if pa is not None and pb is not None and x["at"] != kt:
            po = 1 - c2.phi((kt - x["t"]) / x["sig_t"])
            for sp, price, won, side in ((po, pa, x["at"] > kt, "over"), (1 - po, pb, x["at"] < kt, "under")):
                e = sp * e22.payout(price) - (1 - sp)
                if e > 0:
                    TB.append(dict(d=g["d"], phase=phase(g["d"], g["season"]), p=sp, ev=e, won=float(won), ret=e22.payout(price) if won else -1.0, side=side))
    T3 = [r for r in T if "v23" in r]
    out["total"] = dict(all=err_block(T3, ["market", "v22", "v23"]),
                        by_phase={p: err_block([r for r in T3 if r["phase"] == p], ["market", "v22", "v23"]) for p in sorted({r["phase"] for r in T3})},
                        v22_ou_by_ev={b: roi_block([z for z in TB if ev_b(z["ev"]) == b]) for b in ("0-5%", "5-10%", "10-20%", "20%+")},
                        v22_ou_by_side={s: roi_block([z for z in TB if z["side"] == s]) for s in ("over", "under")})
    # ---------- moneyline (v2.3 does not change ML; v2.2 base probability) ----------
    M = []; MB = []
    for x in rows:
        cl = x["g"]["odds"][book]["close"]; g = x["g"]
        if cl["ml_home"] is None or cl["ml_away"] is None or x["am"] == 0: continue
        q = c2.novig(cl["ml_home"], cl["ml_away"]); y = 1.0 if x["am"] > 0 else 0.0
        M.append(dict(d=g["d"], phase=phase(g["d"], g["season"]), p=x["p"], q=q, y=y))
        for sp, sq, price, won in ((x["p"], q, cl["ml_home"], y == 1), (1 - x["p"], 1 - q, cl["ml_away"], y == 0)):
            e = sp * e22.payout(price) - (1 - sp)
            if e > 0:
                MB.append(dict(d=g["d"], phase=phase(g["d"], g["season"]), p=sp, q=sq, ev=e, won=float(won), ret=e22.payout(price) if won else -1.0,
                               fav=sq >= 0.5, odds=odds_b(price)))

    def brier(L):
        if not L: return dict(n=0)
        by = collections.defaultdict(list)
        for r in L: by[r["d"]].append(r)
        return dict(n=len(L), model_brier=round(float(np.mean([(r["p"] - r["y"]) ** 2 for r in L])), 4),
                    market_brier=round(float(np.mean([(r["q"] - r["y"]) ** 2 for r in L])), 4),
                    model_minus_market_ci95=boot(by, lambda Z: np.mean([(z["p"] - z["y"]) ** 2 - (z["q"] - z["y"]) ** 2 for z in Z])) if len(L) >= 30 else None)
    pb = lambda p: f"{int(min(p, .999) * 10) * 10}-{int(min(p, .999) * 10) * 10 + 10}%"
    out["moneyline"] = dict(all=brier(M), by_phase={p: brier([r for r in M if r["phase"] == p]) for p in sorted({r["phase"] for r in M})},
                            reliability_model_p={b: dict(n=len(L), mean_p=round(float(np.mean([r["p"] for r in L])), 4), mean_q=round(float(np.mean([r["q"] for r in L])), 4),
                                                         win=round(float(np.mean([r["y"] for r in L])), 4)) for b, L in sorted(collections.defaultdict(list, {}).items())} or None,
                            v22_by_ev={b: roi_block([z for z in MB if ev_b(z["ev"]) == b]) for b in ("0-5%", "5-10%", "10-20%", "20%+")},
                            v22_fav_dog={k: roi_block([z for z in MB if z["fav"] == f]) for k, f in (("favorite", True), ("underdog", False))},
                            v22_by_odds={k: roi_block([z for z in MB if z["odds"] == k]) for k in ("<=-300", "-299..-150", "-149..+149", "+150..+299", "+300..+599", "+600+")},
                            v22_by_phase={p: roi_block([z for z in MB if z["phase"] == p]) for p in sorted({z["phase"] for z in MB})})
    rel = collections.defaultdict(list)
    for r in M: rel[pb(r["p"])].append(r)
    out["moneyline"]["reliability_model_p"] = {b: dict(n=len(L), mean_model_p=round(float(np.mean([r["p"] for r in L])), 4),
                                                       mean_market_p=round(float(np.mean([r["q"] for r in L])), 4), win_rate=round(float(np.mean([r["y"] for r in L])), 4))
                                               for b, L in sorted(rel.items(), key=lambda kv: int(kv[0].split("-")[0]))}
    # ---------- first half / team totals ----------
    out["first_half"] = "GAP: no 1H lines in the ESPN core-odds snapshot for this book (only full-game spread/total/ML); 1H model accuracy exists but cannot be benchmarked against a 1H market."
    out["team_totals"] = "GAP: no posted team-total lines; only market-implied (total±spread)/2 is available (see evaluate_v22 team_total block)."
    return out


def main(cache, outp):
    tab = pickle.load(open(cache, "rb"))
    assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    v23 = {}
    for kind in ("margin", "total"):
        R = mr.market_rows(tab, kind)
        o = mr.walk(R, kind, 200, date(2025, 1, 1), use_model=True, use_team=True)  # pre-registered 'full_lam200' variant of the checkpoint
        v23[kind] = {r["g"]["id"]: r["pred_resid"] for r in o}
    res = dict(note="v23 = checkpoint variant full_lam200 (market + predicted residual); v22 = frozen independent model; ML uses v2.2 base probability (v2.3 has no ML model). v23 residual walk starts 2025-01-01 and uses DK-else-ESPN BET rows for training.",
               DK_2025_26=run(tab, "DraftKings", lambda x: x["g"]["season"] == 2026, v23),
               ESPNBET_2024_25=run(tab, "ESPN BET", lambda x: x["g"]["season"] == 2025, v23))
    json.dump(res, open(outp, "w"), indent=1, default=str)
    return res


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2])
    for bk in ("DK_2025_26", "ESPNBET_2024_25"):
        print(bk, "spread", r[bk]["spread"]["all"]); print(bk, "total", r[bk]["total"]["all"]); print(bk, "ml", r[bk]["moneyline"]["all"])
