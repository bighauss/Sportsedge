"""Core evaluation: point accuracy, probability quality, betting/CLV, with day-block CIs and standard breakdowns."""
import collections
import numpy as np
from . import metrics as M, buckets as B
from .bootstrap import DayBlock, ci, enough_days
from .records import validate, provenance_summary
from .guard import assert_no_spent_holdout


def check(records):
    for r in records: validate(r)
    for sport in {r["sport"] for r in records}:
        assert_no_spent_holdout(sport, [r["date"] for r in records if r["sport"] == sport], "(evaluate)")
    return records


def point_block(R, arms, nd=4, min_ci=30):
    """MAE of each arm and of the market line, with CI of (arm - market)."""
    if not R: return dict(n=0)
    act = np.array([r["actual"] for r in R], float)
    err = {"market": M.mae([r["line"] for r in R], act)}
    for a in arms: err[a] = M.mae([r["point"][a] for r in R], act)
    out = dict(n=len(R))
    bs = DayBlock([r["date"] for r in R]) if len(R) >= min_ci and enough_days([r["date"] for r in R]) else None
    for k, e in err.items():
        out[f"{k}_mae"] = round(float(e.mean()), nd)
        if k != "market" and bs is not None:
            out[f"{k}_minus_market_ci95"] = ci(bs.mean(e - err["market"]), nd)
    return out


def prob_rows(R):
    """rows with both prices and a decided outcome vs the line; adds y and market no-vig q."""
    out = []
    for r in R:
        if r.get("price_a") is None or r.get("price_b") is None: continue
        if r["market"] == "moneyline" or r.get("line") is None:
            y = float(r["actual"])
        else:
            if r["actual"] == r["line"]: continue
            y = 1.0 if r["actual"] > r["line"] else 0.0
        out.append(dict(r, y=y, q=M.novig(r["price_a"], r["price_b"])))
    return out


def prob_block(P, arms, eps=1e-4, nd=5, ref="q", pairs=(), min_ci=30):
    """Brier / log loss / ECE / TCE / price gap vs market for each arm (+ the market q itself)."""
    if not P: return dict(n=0)
    y = np.array([r["y"] for r in P])
    pr = {"q": np.array([r["q"] for r in P])}
    for a in arms: pr[a] = np.array([r["prob"][a] for r in P])
    out = dict(n=len(P), base_rate=round(float(y.mean()), 4))
    LL = {k: M.logloss(v, y, eps) for k, v in pr.items()}; BR = {k: M.brier(v, y) for k, v in pr.items()}
    bs = DayBlock([r["date"] for r in P]) if len(P) >= min_ci and enough_days([r["date"] for r in P]) else None
    for k in pr:
        out[f"{k}_logloss"] = round(float(LL[k].mean()), nd); out[f"{k}_brier"] = round(float(BR[k].mean()), nd)
        out[f"{k}_ece10"] = M.calibration(pr[k], y)["ece"]
        if k != "q":
            out[f"{k}_price_mae_vs_market"] = round(float(np.abs(pr[k] - pr["q"]).mean()), 4)
            if all(k in r.get("pit", {}) for r in P):
                out[f"{k}_tce"] = round(M.tce([r["pit"][k] for r in P]), 4)
    if bs is not None:
        for a, b in list(pairs) + [(a, ref) for a in arms]:
            out[f"{a}_minus_{b}_logloss_ci95"] = ci(bs.mean(LL[a] - LL[b]), nd)
            out[f"{a}_minus_{b}_brier_ci95"] = ci(bs.mean(BR[a] - BR[b]), nd)
    return out


def plays(P, arm, phase_key="phase"):
    """every side with positive EV for `arm` at the evaluated price (bet_price_* if present, else the close)."""
    out = []
    for r in P:
        p = r["prob"][arm]
        for side, sp, sq, won in (("a", p, r["q"], r["y"] == 1), ("b", 1 - p, 1 - r["q"], r["y"] == 0)):
            price = r.get(f"bet_price_{side}") or r[f"price_{side}"]
            e = M.ev(sp, price)
            if e <= 0: continue
            fav = r.get(f"fav_{side}")
            out.append(dict(date=r["date"], phase=r[phase_key], p=sp, q=sq, ev=e, price=price, won=float(won), ret=M.payout(price) if won else -1.0,
                            fav=(sq >= 0.5) if fav is None else fav, side=side, clv=M.clv(price, sq), absline=abs(r["line"]) if r.get("line") is not None else None))
    return out


def roi_block(Bs, nd=4, min_ci=20, with_q=True):
    if not Bs: return dict(n=0)
    ret = np.array([b["ret"] for b in Bs])
    o = dict(n=len(Bs), win_rate=round(float(np.mean([b["won"] for b in Bs])), 4), roi=round(float(ret.mean()), 4),
             roi_ci95=ci(DayBlock([b["date"] for b in Bs]).mean(ret), nd) if len(Bs) >= min_ci and enough_days([b["date"] for b in Bs]) else None,
             model_p=round(float(np.mean([b["p"] for b in Bs])), 4),
             market_novig_p=round(float(np.mean([b["q"] for b in Bs])), 4) if with_q else None,
             mean_claimed_ev=round(float(np.mean([b["ev"] for b in Bs])), 4), mean_clv=round(float(np.mean([b["clv"] for b in Bs])), 4))
    return o


def betting_breakdowns(Bs, with_q=True):
    rb = lambda L: roi_block(L, with_q=with_q)
    out = dict(all=rb(Bs),
               by_ev={b: rb([z for z in Bs if B.ev_bucket(z["ev"]) == b]) for b in B.EV_BUCKETS},
               fav_dog={k: rb([z for z in Bs if z["fav"] == f]) for k, f in (("favorite", True), ("underdog", False))},
               by_odds={k: rb([z for z in Bs if B.odds_bucket(z["price"]) == k]) for k in B.ODDS_BUCKETS},
               by_phase={p: rb([z for z in Bs if z["phase"] == p]) for p in sorted({z["phase"] for z in Bs})},
               by_model_prob={k: rb([z for z in Bs if B.prob_bucket(z["p"]) == k]) for k in sorted({B.prob_bucket(z["p"]) for z in Bs}, key=lambda s: int(s.split("-")[0]))})
    return out


def evaluate_market(R, point_arms=(), prob_arms=(), bet_arms=(), eps=1e-4):
    """Full standard report for one market x book segment."""
    R = check(list(R))
    out = dict(provenance=provenance_summary(R), n_day_clusters=len({r["date"] for r in R}))
    if point_arms:
        PR = [r for r in R if r.get("line") is not None and all(a in r.get("point", {}) for a in point_arms)]
        out["point"] = dict(all=point_block(PR, point_arms),
                            by_phase={p: point_block([r for r in PR if r["phase"] == p], point_arms) for p in sorted({r["phase"] for r in PR})})
    P = prob_rows([r for r in R if all(a in r.get("prob", {}) for a in set(prob_arms) | set(bet_arms))])
    if prob_arms:
        out["prob"] = dict(all=prob_block(P, prob_arms, eps), by_phase={p: prob_block([r for r in P if r["phase"] == p], prob_arms, eps) for p in sorted({r["phase"] for r in P})},
                           calibration={a: M.calibration([r["prob"][a] for r in P], [r["y"] for r in P]) for a in prob_arms})
    for a in bet_arms:
        out[f"betting_{a}"] = betting_breakdowns(plays(P, a))
    return out
