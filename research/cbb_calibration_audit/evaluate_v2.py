"""Evaluate challenger v2 vs v1/v0 on dev seasons, optionally the untouched 2026-27 holdout (--final-holdout, run ONCE).

All probabilities use sigma estimated from PRIOR out-of-sample residuals only (rolling window), never same-day or later.
Market lines: ESPN core odds, provider DraftKings (id 100) primary; ESPN BET (id 58) labelled separately.
Live-odds providers are excluded upstream. Market data is used ONLY for benchmarking, never as a model input.
PAPER / 0u / NON_COUNTED.
"""
import argparse, json, math, collections, random
from datetime import date
import numpy as np
import challenger_v2 as c

FG = c.Cfg(lam=0.5, half_life=None, mov_cap=None, rho=0.8, neutral_total=True, target="fg", lam_no_prior=0.1)
H1 = c.Cfg(lam=1.0, half_life=None, mov_cap=None, rho=0.8, neutral_total=True, target="h1", lam_no_prior=0.25)
V1 = c.Cfg(lam=0.25, target="fg")          # commit c1168e4 behaviour (no prior, no recency, no neutral term)
V0 = c.Cfg(lam=5.0, target="fg")           # original grid-edge choice (D1 defect present)
TOT_W, TOT_KN, SIG_W = 1000, 50, 2000


def total_recal(out, W=TOT_W, kn=TOT_KN, target="fg"):
    """Online total-bias correction from PRIOR OOS residuals; neutral games get a shrunk neutral-specific offset."""
    hist = collections.defaultdict(list); adj_by_id = {}
    byday = collections.defaultdict(list)
    for x in out:
        byday[x[0]["d"]].append(x)
    for d in sorted(byday):
        for g, hp, ap, _ in byday[d]:
            allr = hist["all"][-W:]
            adj = float(np.mean(allr)) if len(allr) >= 50 else 0.0
            if g["neutral"]:
                nr = hist["N"][-W:]
                if nr:
                    adj += len(nr) / (len(nr) + kn) * (float(np.mean(nr)) - (float(np.mean(allr)) if allr else 0.0))
            adj_by_id[g["id"]] = adj
        for g, hp, ap, _ in byday[d]:
            s = c.scores(g, target)
            e = (hp + ap) - (s[0] + s[1])
            hist["all"].append(e)
            if g["neutral"]:
                hist["N"].append(e)
    return adj_by_id


def linear_recal(out, target="fg", kind="total", W=1500, min_n=300, kn=TOT_KN):
    """Online recalibration actual ~ a + b*pred fitted on PRIOR-day OOS predictions only (last W).
    Fixes over-dispersed extremes (DEFECT D3: high predicted totals/margins too high, low too low).
    For totals a shrunk neutral-site residual offset is added (DEFECT D2). Returns id -> recalibrated value."""
    byday = collections.defaultdict(list)
    for x in out:
        byday[x[0]["d"]].append(x)
    P, A, N, newv = [], [], [], {}
    for d in sorted(byday):
        if len(P) >= min_n:
            p = np.array(P[-W:]); a_ = np.array(A[-W:]); nn = np.array(N[-W:])
            b, a0 = np.polyfit(p, a_, 1)
            res = a_ - (a0 + b * p)
            noff = res[nn].mean() * nn.sum() / (nn.sum() + kn) if (kind == "total" and nn.any()) else 0.0
        else:
            a0, b, noff = 0.0, 1.0, 0.0
        for g, hp, ap, _ in byday[d]:
            v = (hp + ap) if kind == "total" else (hp - ap)
            newv[g["id"]] = a0 + b * v + (noff if g["neutral"] else 0.0)
        for g, hp, ap, _ in byday[d]:
            sc = c.scores(g, target)
            P.append((hp + ap) if kind == "total" else (hp - ap))
            A.append((sc[0] + sc[1]) if kind == "total" else (sc[0] - sc[1]))
            N.append(bool(g["neutral"]))
    return newv


def rolling_sigma(out, target="fg", W=SIG_W, kind="margin"):
    """sigma for each game from prior OOS residuals (games on earlier days only)."""
    byday = collections.defaultdict(list)
    for x in out:
        byday[x[0]["d"]].append(x)
    hist, sig = [], {}
    for d in sorted(byday):
        s_ = float(np.std(hist[-W:])) if len(hist) >= 200 else (12.0 if kind == "margin" else 16.0) * (0.75 if target == "h1" else 1.0)
        for g, hp, ap, _ in byday[d]:
            sig[g["id"]] = s_
        for g, hp, ap, _ in byday[d]:
            s = c.scores(g, target)
            hist.append(((hp - ap) - (s[0] - s[1])) if kind == "margin" else ((hp + ap) - (s[0] + s[1])))
    return sig


def table(out, target="fg", recal=None, sig=None, dist=("normal", None), mmap=None, tmap=None):
    rows = []
    for g, hp, ap, md in out:
        s = c.scores(g, target)
        m, t = hp - ap, hp + ap - (recal.get(g["id"], 0.0) if recal else 0.0)
        if mmap is not None:
            m = mmap[g["id"]]
        if tmap is not None:
            t = tmap[g["id"]]
        p = c.win_prob(m, sig[g["id"]], dist[0], dist[1]) if sig else None
        rows.append(dict(g=g, m=m, t=t, am=s[0] - s[1], at=s[0] + s[1], p=p))
    return rows


def summarize(rows):
    if not rows:
        return {"n": 0}
    r = dict(margin=c.point_metrics([x["m"] for x in rows], [x["am"] for x in rows]),
             total=c.point_metrics([x["t"] for x in rows], [x["at"] for x in rows]))
    pr = [x for x in rows if x["p"] is not None and x["am"] != 0]
    if pr:
        r["win"] = c.prob_metrics([x["p"] for x in pr], [1.0 if x["am"] > 0 else 0.0 for x in pr])
    return r


def segments(final):
    if final:
        return {"HOLDOUT_2627_nov10-dec01": lambda g: g["season"] == 2027}
    return {"A_2425_dec15+": lambda g: g["season"] == 2025,
            "B_2526_dec15+": lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15),
            "E_2526_nov17-dec14": lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15)}


def block_bootstrap(diff_by_day, n=2000, seed=0):
    days = list(diff_by_day); rnd = random.Random(seed); stats = []
    for _ in range(n):
        smp = [diff_by_day[rnd.choice(days)] for _ in days]
        tot = sum(sum(v) for v in smp); cnt = sum(len(v) for v in smp)
        stats.append(tot / cnt)
    stats.sort()
    return [stats[int(0.025 * n)], stats[int(0.975 * n)]]


def market(rows, book):
    """Benchmark vs closing line of `book` on matched games. PAPER results at actual close prices."""
    M = []
    for x in rows:
        o = x["g"].get("odds", {}).get(book)
        if not o:
            continue
        cl = o["close"]
        M.append((x, cl))
    out = {"book": book, "n_games_with_book": len(M)}
    sp = [(x, cl) for x, cl in M if cl["spread_home"] is not None]
    if sp:
        out["spread_n"] = len(sp)
        out["margin_mae_model"] = float(np.mean([abs(x["m"] - x["am"]) for x, _ in sp]))
        out["margin_mae_market"] = float(np.mean([abs(-cl["spread_home"] - x["am"]) for x, cl in sp]))
    to = [(x, cl) for x, cl in M if cl["total"] is not None]
    if to:
        out["total_n"] = len(to)
        out["total_mae_model"] = float(np.mean([abs(x["t"] - x["at"]) for x, _ in to]))
        out["total_mae_market"] = float(np.mean([abs(cl["total"] - x["at"]) for x, cl in to]))
        out["total_bias_model"] = float(np.mean([x["t"] - x["at"] for x, _ in to]))
        out["total_bias_market"] = float(np.mean([cl["total"] - x["at"] for x, cl in to]))
    ml = [(x, cl) for x, cl in M if cl["ml_home"] and cl["ml_away"] and x["am"] != 0 and x["p"] is not None]
    if ml:
        pm = [c.novig(cl["ml_home"], cl["ml_away"]) for _, cl in ml]
        y = [1.0 if x["am"] > 0 else 0.0 for x, _ in ml]
        out["ml_model"] = c.prob_metrics([x["p"] for x, _ in ml], y)
        out["ml_market_novig"] = c.prob_metrics(pm, y)
        # 50/50 blend: model vs market-anchored
        out["ml_blend_50_50"] = c.prob_metrics([0.5 * x["p"] + 0.5 * q for (x, _), q in zip(ml, pm)], y)
    # PAPER ATS / O-U at actual close prices, fixed a-priori thresholds (spread 3 pts, total 4 pts)
    def payout(price):
        return price / 100 if price > 0 else 100 / -price
    for name, sel in (("ats", sp), ("ou", to)):
        bets = []
        for x, cl in sel:
            if name == "ats":
                line = -cl["spread_home"]; edge = x["m"] - line
                if abs(edge) < 3 or cl["spread_home_price"] is None or cl["spread_away_price"] is None:
                    continue
                res = x["am"] - line; side_home = edge > 0
                price = cl["spread_home_price"] if side_home else cl["spread_away_price"]
                if res == 0:
                    bets.append(0.0); continue
                win = (res > 0) == side_home
            else:
                line = cl["total"]; edge = x["t"] - line
                if abs(edge) < 4 or cl["over_price"] is None or cl["under_price"] is None:
                    continue
                res = x["at"] - line; over = edge > 0
                price = cl["over_price"] if over else cl["under_price"]
                if res == 0:
                    bets.append(0.0); continue
                win = (res > 0) == over
            bets.append(payout(price) if win else -1.0)
        if bets:
            out[f"paper_{name}"] = dict(n=len(bets), roi_per_unit=float(np.mean(bets)), wins=int(sum(1 for b in bets if b > 0)))
    return out


def bias_tables(rows):
    B = collections.defaultdict(list)
    for x in rows:
        g = x["g"]; fav_home = x["m"] >= 0
        # margin error from the model favourite's perspective: + means favourite overrated
        fe = (x["m"] - x["am"]) * (1 if fav_home else -1)
        B["fav_margin_overrate|all"].append(fe)
        B[f"fav_margin_overrate|fav_{'home' if fav_home else 'away'}" + ("_neutral" if g["neutral"] else "")].append(fe)
        B[f"fav_margin_overrate|pred_gap_{min(int(abs(x['m']) // 5) * 5, 20)}+"].append(fe)
        B["total_err|neutral" if g["neutral"] else "total_err|home_site"].append(x["t"] - x["at"])
        B[f"total_err|OT" if g["periods"] > 2 else "total_err|regulation"].append(x["t"] - x["at"])
        B[f"margin_abs_err|actual_blowout_20+" if abs(x["am"]) >= 20 else "margin_abs_err|actual_<20"].append(abs(x["m"] - x["am"]))
    ts = sorted(x["t"] for x in rows)
    if ts:
        q = [ts[int(len(ts) * k / 5)] for k in range(1, 5)]
        for x in rows:
            b = sum(x["t"] >= v for v in q)
            B[f"total_err|pred_total_quintile_{b+1}"].append(x["t"] - x["at"])
    return {k: dict(n=len(v), mean=float(np.mean(v))) for k, v in sorted(B.items())}


def run(data, final=False):
    allrows = c.load(data)
    if final:
        rows = allrows
        # 2025-26 is walked forward too so that recalibration / sigma histories carry into the holdout
        # (only PRIOR-day residuals are ever used); ONLY season 2027 rows are scored.
        starts = {2026: date(2025, 11, 17), 2027: date(2026, 11, 10)}
    else:
        rows = [r for r in allrows if r["season"] in (2025, 2026)]
        starts = {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)}
    res = {}
    out = {}
    for name, cfg in (("v0", V0), ("v1", V1), ("v2", FG), ("v2_h1", H1)):
        o = c.walk_forward(rows, cfg, starts)
        out[name] = o
    seg = segments(final)
    rec_fg = total_recal(out["v2"]); rec_h1 = total_recal(out["v2_h1"], target="h1")
    tabs = {}
    for name in ("v0", "v1", "v2"):
        sig = rolling_sigma(out[name])
        tabs[name] = table(out[name], recal=rec_fg if name == "v2" else None, sig=sig)
    # v2.1 = v2 ratings + online linear recalibration of margin and total (sigma from recalibrated residuals)
    mm = linear_recal(out["v2"], kind="margin"); tm = linear_recal(out["v2"], kind="total")
    shifted = [(g, (mm[g["id"]] + tm[g["id"]]) / 2, (tm[g["id"]] - mm[g["id"]]) / 2, md) for g, hp, ap, md in out["v2"]]
    tabs["v2.1"] = table(shifted, sig=rolling_sigma(shifted))
    # variance-model alternatives on v2
    sig2 = rolling_sigma(out["v2"])
    alts = {"normal": ("normal", None), "t_df5": ("t", 5), "t_df10": ("t", 10), "logistic": ("logistic", None)}
    alt_tabs = {k: table(out["v2"], recal=rec_fg, sig=sig2, dist=v) for k, v in alts.items()}
    # independent 1H vs FG-scaled 1H
    h1 = table(out["v2_h1"], target="h1", recal=rec_h1, sig=rolling_sigma(out["v2_h1"], target="h1"))
    fgmap = {x["g"]["id"]: x for x in tabs["v2"]}
    h1_scaled = []
    for x in h1:
        f = fgmap.get(x["g"]["id"])
        if f:
            h1_scaled.append(dict(x, m=0.5 * f["m"], t=0.474 * f["t"]))   # 0.474 = 2024-25 dev 1H share (regulation games)
    sig_h1 = rolling_sigma(out["v2_h1"], target="h1")
    for x in h1_scaled:
        x["p"] = c.win_prob(x["m"], sig_h1[x["g"]["id"]])   # same sigma source as independent 1H (prior residuals)
    for sk, f in seg.items():
        res[sk] = {n: summarize([x for x in tabs[n] if f(x["g"])]) for n in ("v0", "v1", "v2", "v2.1")}
        res[sk]["v2_variance_alternatives"] = {k: summarize([x for x in v if f(x["g"])]).get("win") for k, v in alt_tabs.items()}
        res[sk]["h1_independent"] = summarize([x for x in h1 if f(x["g"])])
        res[sk]["h1_fg_scaled"] = summarize([x for x in h1_scaled if f(x["g"])])
        res[sk]["bias_v2"] = bias_tables([x for x in tabs["v2"] if f(x["g"])])
        res[sk]["market"] = {b: market([x for x in tabs["v2"] if f(x["g"])], b) for b in ("DraftKings", "ESPN BET")}
        res[sk]["market_v2.1"] = {b: market([x for x in tabs["v2.1"] if f(x["g"])], b) for b in ("DraftKings", "ESPN BET")}
        res[sk]["bias_v2.1"] = bias_tables([x for x in tabs["v2.1"] if f(x["g"])])
        res[sk]["market_v1"] = {b: market([x for x in tabs["v1"] if f(x["g"])], b) for b in ("DraftKings", "ESPN BET")}
        # paired day-block bootstrap: v2 - v1 Brier and margin abs err
        v1m = {x["g"]["id"]: x for x in tabs["v1"] if f(x["g"])}
        db, dm = collections.defaultdict(list), collections.defaultdict(list)
        for x in tabs["v2.1"]:
            if f(x["g"]) and x["g"]["id"] in v1m and x["am"] != 0:
                y = 1.0 if x["am"] > 0 else 0.0; w = v1m[x["g"]["id"]]
                db[x["g"]["d"]].append((x["p"] - y) ** 2 - (w["p"] - y) ** 2)
                dm[x["g"]["d"]].append(abs(x["m"] - x["am"]) - abs(w["m"] - w["am"]))
        if db:
            res[sk]["v2.1_minus_v1"] = dict(n=sum(len(v) for v in db.values()), days=len(db),
                                         brier_diff=float(np.mean([z for v in db.values() for z in v])), brier_ci95=block_bootstrap(db),
                                         margin_mae_diff=float(np.mean([z for v in dm.values() for z in v])), margin_mae_ci95=block_bootstrap(dm))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("data"); ap.add_argument("--out", required=True)
    ap.add_argument("--final-holdout", action="store_true", help="evaluate untouched 2026-27 holdout (run once)")
    a = ap.parse_args()
    r = run(a.data, a.final_holdout)
    json.dump(r, open(a.out, "w"), indent=1, default=str)
    print("wrote", a.out)
