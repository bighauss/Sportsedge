"""Why do v2.2 'model EV 20%+' moneyline plays lose ~18-20%? DEV SEASONS ONLY (2024-25, 2025-26).
The 2026-11-10..12-01 holdout is spent and is NOT loaded. PAPER / 0u / NON_COUNTED.
Every bet = side with model EV > 0 at the closing price (same rule as evaluate_v22.market_block)."""
import sys, os, json, math, collections, pickle
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22")); sys.path.insert(0, os.path.join(H, "..", "cbb_calibration_audit"))
import evaluate_v22 as e22, challenger_v22 as v, challenger_v2 as c2

lg = lambda p: math.log(min(max(p, 1e-6), 1 - 1e-6) / (1 - min(max(p, 1e-6), 1 - 1e-6)))
sg = lambda z: 1 / (1 + math.exp(-z))


def ev_of(p, price):
    return p * e22.payout(price) - (1 - p)


def bets(tab, book, prob=lambda x, q: x["p"]):
    """one row per positive-EV side; prob(x, q_home) returns the HOME win probability used for EV."""
    out = []
    for x in tab:
        o = x["g"].get("odds", {}).get(book)
        if not o:
            continue
        cl = o["close"]
        if not e22.consistent(cl) or cl["ml_home"] is None or cl["ml_away"] is None or x["am"] == 0:
            continue
        q = c2.novig(cl["ml_home"], cl["ml_away"]); p = prob(x, q)
        g = x["g"]
        for side, ps, qs, price, won in (("home", p, q, cl["ml_home"], x["am"] > 0), ("away", 1 - p, 1 - q, cl["ml_away"], x["am"] < 0)):
            e = ev_of(ps, price)
            if e <= 0:
                continue
            gp = min(g.get("gp_home", 0), g.get("gp_away", 0))
            out.append(dict(ev=e, p=ps, q=qs, price=price, won=float(won), ret=e22.payout(price) if won else -1.0,
                            side=side, neutral=bool(g["neutral"]), conf=bool(g.get("conf")), fav=qs >= 0.5,
                            early=g["d"] < date(g["season"] - 1, 12, 15), gp_min=gp, season=g["season"],
                            d1_opp=bool(g.get("d1_home", True)), spread_abs=abs(cl["spread_home"])))
    return out


def summ(L):
    if not L:
        return dict(n=0)
    a = lambda k: float(np.mean([b[k] for b in L]))
    roi = np.array([b["ret"] for b in L])
    return dict(n=len(L), model_p=round(a("p"), 4), market_novig_p=round(a("q"), 4), win_rate=round(a("won"), 4),
                roi=round(float(roi.mean()), 4), roi_se=round(float(roi.std(ddof=1) / math.sqrt(len(L))), 4) if len(L) > 1 else None,
                gap_model_minus_win=round(a("p") - a("won"), 4), gap_market_minus_win=round(a("q") - a("won"), 4))


def decompose(B):
    big = [b for b in B if b["ev"] >= 0.20]
    cuts = {
        "all_20plus": {"all": big},
        "price": {k: [b for b in big if f(b["price"])] for k, f in (("<=+150", lambda x: x <= 150), ("+151..+300", lambda x: 150 < x <= 300),
                                                                    ("+301..+600", lambda x: 300 < x <= 600), (">+600", lambda x: x > 600))},
        "fav_dog": {"market_fav": [b for b in big if b["fav"]], "market_dog": [b for b in big if not b["fav"]]},
        "spread_abs(strength gap)": {k: [b for b in big if lo <= b["spread_abs"] < hi] for k, lo, hi in (("<5", 0, 5), ("5-10", 5, 10), ("10-15", 10, 15), ("15+", 15, 99))},
        "season_phase": {"early(<Dec15)": [b for b in big if b["early"]], "late(>=Dec15)": [b for b in big if not b["early"]]},
        "games_played_min": {k: [b for b in big if lo <= b["gp_min"] < hi] for k, lo, hi in (("0-4", 0, 5), ("5-9", 5, 10), ("10-19", 10, 20), ("20+", 20, 99))},
        "site": {"neutral": [b for b in big if b["neutral"]], "home_side": [b for b in big if not b["neutral"] and b["side"] == "home"],
                 "away_side": [b for b in big if not b["neutral"] and b["side"] == "away"]},
        "conference_game": {"conf": [b for b in big if b["conf"]], "nonconf": [b for b in big if not b["conf"]]},
        "model_minus_market_gap": {k: [b for b in big if lo <= b["p"] - b["q"] < hi] for k, lo, hi in (("<0.05", -1, .05), ("0.05-0.10", .05, .10), ("0.10-0.20", .10, .20), (">=0.20", .20, 2))},
    }
    return {c: {k: summ(L) for k, L in d.items()} for c, d in cuts.items()}


def ev_buckets(B):
    out = {}
    for name, lo, hi in (("0-5%", 0, .05), ("5-10%", .05, .10), ("10-20%", .10, .20), ("20%+", .20, 99)):
        out[name] = summ([b for b in B if lo <= b["ev"] < hi])
    return out


def logit_fit(X, y, iters=50, ridge=1e-6):
    X = np.column_stack([np.ones(len(y)), X]); w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ w)); W = p * (1 - p)
        w -= np.linalg.solve(X.T @ (X * W[:, None]) + ridge * np.eye(X.shape[1]), X.T @ (p - y))
    return w


def games(tab, book):
    G = []
    for x in tab:
        o = x["g"].get("odds", {}).get(book)
        if not o:
            continue
        cl = o["close"]
        if e22.consistent(cl) and cl["ml_home"] is not None and cl["ml_away"] is not None and x["am"] != 0:
            G.append((x, c2.novig(cl["ml_home"], cl["ml_away"]), 1.0 if x["am"] > 0 else 0.0))
    return G


def calibration(G):
    y = np.array([g[2] for g in G]); lp = np.array([lg(g[0]["p"]) for g in G]); lq = np.array([lg(g[1]) for g in G])
    a, b = logit_fit(lp[:, None], y)                    # outcome ~ logit(model): slope<1 = overconfident
    a2, bq, bd = logit_fit(np.column_stack([lq, lp - lq]), y)  # outcome ~ logit(market) + (model - market)
    return dict(n=len(G), model_logit_slope=round(float(b), 3), model_logit_intercept=round(float(a), 3),
                market_slope=round(float(bq), 3), disagreement_coef=round(float(bd), 3),
                mean_abs_logit_model=round(float(np.abs(lp).mean()), 3), mean_abs_logit_market=round(float(np.abs(lq).mean()), 3))


def fit_market_recalibration(G):
    """FIX: probability used for any EV claim = sigmoid(a + b*logit(q_novig) + c*(logit p_model - logit q)).
    Fit on earlier data only; c ~ 0 means the model's disagreement with the market carries no information."""
    a, bq, bd = logit_fit(np.column_stack([[lg(g[1]) for g in G], [lg(g[0]["p"]) - lg(g[1]) for g in G]]), np.array([g[2] for g in G]))
    return (lambda x, q: sg(a + bq * lg(q) + bd * (lg(x["p"]) - lg(q)))), (float(a), float(bq), float(bd))


def main(data, outp, cache):
    if os.path.exists(cache):
        tab = pickle.load(open(cache, "rb"))
    else:
        rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
        assert all(r["season"] != 2027 for r in rows)
        tab = e22.build_table(rows, v.Cfg22(), {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})
        pickle.dump(tab, open(cache, "wb"))
    segs = {"A_2425_dec15+_ESPNBET": ([x for x in tab if x["g"]["season"] == 2025], "ESPN BET"),
            "B_2526_dec15+_DK": ([x for x in tab if x["g"]["season"] == 2026 and x["g"]["d"] >= date(2025, 12, 15)], "DraftKings"),
            "E_2526_early_DK": ([x for x in tab if x["g"]["season"] == 2026 and x["g"]["d"] < date(2025, 12, 15)], "DraftKings")}
    res = {}
    for k, (seg, book) in segs.items():
        B = bets(seg, book)
        res[k] = dict(ev_buckets_raw=ev_buckets(B), decomposition_20plus=decompose(B), calibration=calibration(games(seg, book)))
    # FIX candidate: recalibrate the model probability on 2024-25 ESPN BET only (outcome ~ logit q + c*(logit p - logit q)),
    # then evaluate the frozen mapping on 2025-26 DK. Nothing fitted on 2025-26 or the spent holdout.
    GA = games(segs["A_2425_dec15+_ESPNBET"][0], "ESPN BET")
    fix, (a2, bq, bd) = fit_market_recalibration(GA)
    res["fix_market_recalibrated_fit_2425"] = dict(coef=dict(intercept=float(a2), market=float(bq), disagreement=float(bd)))
    for k in ("B_2526_dec15+_DK", "E_2526_early_DK"):
        seg, book = segs[k]
        Bf = bets(seg, book, prob=fix)
        G = games(seg, book); y = np.array([g[2] for g in G])
        pf = np.array([fix(g[0], g[1]) for g in G]); pq = np.array([g[1] for g in G]); pm = np.array([g[0]["p"] for g in G])
        res["fix_market_recalibrated_fit_2425"][k] = dict(ev_buckets=ev_buckets(Bf), brier=dict(model=float(np.mean((pm - y) ** 2)),
                                                          market=float(np.mean((pq - y) ** 2)), recalibrated=float(np.mean((pf - y) ** 2))))
    json.dump(res, open(outp, "w"), indent=1)
    return res


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2], sys.argv[3])
    print(json.dumps({k: (v_.get("calibration"), v_.get("decomposition_20plus", {}).get("all_20plus")) for k, v_ in r.items() if isinstance(v_, dict) and "calibration" in v_}, indent=1))
