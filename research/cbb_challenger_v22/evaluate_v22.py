"""v2.2 dev evaluation: independent model vs market-only vs market-anchored; EV-bucket audit; team totals; 1H.
Dev seasons only (2024-25 ESPN BET lines, 2025-26 DraftKings + ESPN BET). The 2026-11-10..12-01 holdout is SPENT and
is NOT evaluated here. PAPER / 0u / NON_COUNTED."""
import json, sys, os, math, collections, hashlib
from datetime import date
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cbb_calibration_audit"))
import challenger_v2 as c2, evaluate_v2 as ev, challenger_v22 as v

FROZEN = v.Cfg22()   # v2.2 = v2.1 ratings + group recalibration; NO extra features (all failed ablation)


def config_hash(cfg=FROZEN):
    d = dict(v.asdict(cfg), EARLY_GP=v.EARLY_GP, recal=dict(W=1500, min_n=300, min_group=150, kg=300, kn=50), sigma_window=ev.SIG_W)
    s = json.dumps(d, sort_keys=True, default=str)
    return hashlib.sha256(s.encode()).hexdigest(), s


def consistent(cl):
    """DEFECT D5 guard: drop rows where spread favourite and moneyline favourite disagree, or prices missing."""
    if cl.get("spread_home") is None:
        return False
    if cl.get("ml_home") is not None and cl.get("ml_away") is not None and cl["spread_home"] != 0:
        if (cl["spread_home"] < 0) != (cl["ml_home"] < cl["ml_away"]):
            return False
    return True


def anchored_prob(p_model, p_market, w):
    """D9 guard: EV must be computed from a market-anchored probability (logit blend, weight w on the model).
    With the dev-chosen w=0.0 the model contributes nothing, so no positive-EV play can be emitted."""
    lg = lambda p: math.log(min(max(p, 1e-6), 1 - 1e-6) / (1 - min(max(p, 1e-6), 1 - 1e-6)))
    return 1 / (1 + math.exp(-(lg(p_market) + w * (lg(p_model) - lg(p_market)))))


def payout(price):
    return price / 100 if price > 0 else 100 / -price


def market_block(rows, book, w_anchor=None):
    out = {"book": book}
    M = [(x, x["g"]["odds"][book]["close"]) for x in rows if book in x["g"].get("odds", {})]
    n_all = len(M); M = [(x, cl) for x, cl in M if consistent(cl)]
    out["n_with_book"] = n_all; out["n_after_D5_guard"] = len(M)
    if not M:
        return out
    am = np.array([x["am"] for x, _ in M]); at = np.array([x["at"] for x, _ in M])
    mm = np.array([x["m"] for x, _ in M]); mt = np.array([x["t"] for x, _ in M])
    km = np.array([-cl["spread_home"] for _, cl in M])
    kt = np.array([cl["total"] if cl["total"] is not None else np.nan for _, cl in M])
    ok = ~np.isnan(kt)
    out["margin"] = {"independent": c2.point_metrics(mm, am), "market_only": c2.point_metrics(km, am)}
    out["total"] = {"independent": c2.point_metrics(mt[ok], at[ok]), "market_only": c2.point_metrics(kt[ok], at[ok])}
    # team totals: market-implied (T -/+ S)/2 from the same pregame close vs model team points
    hp_m = (mt + mm) / 2; ap_m = (mt - mm) / 2; hp_k = (kt + km) / 2; ap_k = (kt - km) / 2
    hs = (at + am) / 2; as_ = (at - am) / 2
    out["team_total"] = {"independent": c2.point_metrics(np.r_[hp_m[ok], ap_m[ok]], np.r_[hs[ok], as_[ok]]),
                         "market_implied": c2.point_metrics(np.r_[hp_k[ok], ap_k[ok]], np.r_[hs[ok], as_[ok]])}
    if w_anchor is not None:
        an = km + w_anchor * (mm - km); at_ = kt + w_anchor * (mt - kt)
        out["margin"][f"anchored_w{w_anchor}"] = c2.point_metrics(an, am)
        out["total"][f"anchored_w{w_anchor}"] = c2.point_metrics(at_[ok], at[ok])
    # moneyline probabilities
    ml = [(x, cl) for x, cl in M if cl["ml_home"] is not None and cl["ml_away"] is not None and x["am"] != 0]
    if ml:
        y = np.array([1.0 if x["am"] > 0 else 0.0 for x, _ in ml]); pm = np.array([x["p"] for x, _ in ml])
        pk = np.array([c2.novig(cl["ml_home"], cl["ml_away"]) for _, cl in ml])
        out["moneyline"] = {"n": len(ml), "independent": c2.prob_metrics(pm, y), "market_novig": c2.prob_metrics(pk, y)}
        if w_anchor is not None:
            lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
            pa = 1 / (1 + np.exp(-(lg(pk) + w_anchor * (lg(pm) - lg(pk)))))
            out["moneyline"][f"anchored_w{w_anchor}"] = c2.prob_metrics(pa, y)
        # EV buckets (independent model probability vs actual close price, both sides; best side only)
        B = collections.defaultdict(list)
        for (x, cl), p, q in zip(ml, pm, pk):
            for side_p, price, won, mq in ((p, cl["ml_home"], x["am"] > 0, q), (1 - p, cl["ml_away"], x["am"] < 0, 1 - q)):
                evv = side_p * payout(price) - (1 - side_p)
                if evv <= 0:
                    continue
                b = "0-2%" if evv < .02 else "2-5%" if evv < .05 else "5-10%" if evv < .10 else "10-20%" if evv < .2 else "20%+"
                B[b].append((evv, side_p, mq, 1.0 if won else 0.0, payout(price) if won else -1.0))
        out["ml_ev_buckets"] = {b: dict(n=len(L), mean_model_ev=float(np.mean([z[0] for z in L])), mean_model_p=float(np.mean([z[1] for z in L])),
                                        mean_market_novig_p=float(np.mean([z[2] for z in L])), win_rate=float(np.mean([z[3] for z in L])),
                                        realized_roi=float(np.mean([z[4] for z in L]))) for b, L in sorted(B.items())}
    # spread / total EV buckets with normal margin/total distributions (sigma from prior residuals)
    for name in ("spread", "total"):
        B = collections.defaultdict(list)
        for x, cl in M:
            if name == "spread":
                line, mu, act, sd = -cl["spread_home"], x["m"], x["am"], x["sig_m"]
                pa, pb = cl["spread_home_price"], cl["spread_away_price"]
            else:
                if cl["total"] is None:
                    continue
                line, mu, act, sd = cl["total"], x["t"], x["at"], x["sig_t"]
                pa, pb = cl["over_price"], cl["under_price"]
            if pa is None or pb is None or act == line:
                continue
            p_over = 1 - c2.phi((line - mu) / sd)
            for sp, price, won in ((p_over, pa, act > line), (1 - p_over, pb, act < line)):
                evv = sp * payout(price) - (1 - sp)
                if evv <= 0:
                    continue
                b = "0-2%" if evv < .02 else "2-5%" if evv < .05 else "5-10%" if evv < .10 else "10-20%" if evv < .2 else "20%+"
                B[b].append((evv, sp, 1.0 if won else 0.0, payout(price) if won else -1.0))
        out[f"{name}_ev_buckets"] = {b: dict(n=len(L), mean_model_ev=float(np.mean([z[0] for z in L])), mean_model_p=float(np.mean([z[1] for z in L])),
                                             win_rate=float(np.mean([z[2] for z in L])), realized_roi=float(np.mean([z[3] for z in L]))) for b, L in sorted(B.items())}
    return out


def build_table(rows_in, cfg, starts):
    out = v.walk_forward(rows_in, cfg, starts)
    rc = v.recalibrated(out, cfg)
    sm = ev.rolling_sigma(rc); st = ev.rolling_sigma(rc, kind="total")
    tab = ev.table(rc, sig=sm)
    for x in tab:
        x["sig_m"] = sm[x["g"]["id"]]; x["sig_t"] = st[x["g"]["id"]]
    return tab


def anchor_weight(tab, book, grid=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0)):
    """choose w minimizing margin MSE on given rows (used on 2024-25 ESPN BET ONLY)."""
    best = None
    for w in grid:
        e = []
        for x in tab:
            o = x["g"].get("odds", {}).get(book)
            if not o or not consistent(o["close"]):
                continue
            km = -o["close"]["spread_home"]
            e.append((km + w * (x["m"] - km) - x["am"]) ** 2)
        s = float(np.mean(e))
        if best is None or s < best[1]:
            best = (w, s)
    return best


if __name__ == "__main__":
    data = sys.argv[1]; outp = sys.argv[2]
    rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
    tab = build_table(rows, FROZEN, {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})
    A = [x for x in tab if x["g"]["season"] == 2025]
    B = [x for x in tab if x["g"]["season"] == 2026 and x["g"]["d"] >= date(2025, 12, 15)]
    E = [x for x in tab if x["g"]["season"] == 2026 and x["g"]["d"] < date(2025, 12, 15)]
    w, _ = anchor_weight(A, "ESPN BET")
    h, cfgs = config_hash()
    res = dict(config_sha256=h, config=json.loads(cfgs), anchor_weight_chosen_on_2024_25_ESPNBET=w)
    for name, seg in (("A_2425_dec15+", A), ("B_2526_dec15+", B), ("E_2526_nov17-dec14", E)):
        res[name] = dict(summary=ev.summarize(seg), bias=ev.bias_tables(seg),
                         market={b: market_block(seg, b, w_anchor=w) for b in ("DraftKings", "ESPN BET")})
        # residual distribution
        r = np.array([x["m"] - x["am"] for x in seg]); t = np.array([x["t"] - x["at"] for x in seg])
        res[name]["residuals"] = {k: dict(sd=float(z.std()), skew=float(((z - z.mean()) ** 3).mean() / z.std() ** 3),
                                          excess_kurtosis=float(((z - z.mean()) ** 4).mean() / z.std() ** 4 - 3),
                                          frac_abs_gt_2sd=float((abs(z - z.mean()) > 2 * z.std()).mean())) for k, z in (("margin", r), ("total", t))}
    json.dump(res, open(outp, "w"), indent=1, default=str)
    print("config_sha256", h, "anchor w", w)
