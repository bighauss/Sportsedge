"""T4 research-only ML suppression / shrink rule R (see PREREGISTRATION.md). Dev only; PAPER / 0u / NON_COUNTED; no production change.
Candidate set = sides the frozen v2.2 model would play (raw EV > 0 at the closing price). Rule R then retains or suppresses each."""
import os, sys, json, math, pickle, collections
from datetime import date
import numpy as np
H = os.path.dirname(os.path.abspath(__file__))
for p in ("cbb_challenger_v22", "cbb_calibration_audit"):
    sys.path.insert(0, os.path.join(H, "..", p))
import evaluate_v22 as e22, challenger_v2 as c2

GAP, QMIN, MIN_N, REPS = 0.50, 0.15, 300, 2000
BOOK = {2025: "ESPN BET", 2026: "DraftKings"}
lg = lambda p: math.log(max(min(p, 1 - 1e-9), 1e-9) / (1 - max(min(p, 1 - 1e-9), 1e-9)))
sg = lambda z: 1 / (1 + math.exp(-z))


def fit_logit(X, y, iters=50, l2=1e-6):
    """IRLS logistic regression with intercept; X n x k."""
    X = np.column_stack([np.ones(len(X)), X]); w = np.zeros(X.shape[1])
    for _ in range(iters):
        mu = 1 / (1 + np.exp(-X @ w)); W = mu * (1 - mu)
        g = X.T @ (y - mu) - l2 * w; Hm = (X * W[:, None]).T @ X + l2 * np.eye(len(w))
        step = np.linalg.solve(Hm, g); w += step
        if np.max(np.abs(step)) < 1e-10: break
    return w  # a, b, c


def apply_rule(games):
    """games chronological dicts(d,p,q,y,...). Monthly refit on 1st of month using ALL prior graded games. Returns p_used per game."""
    out = []; hist = []; cur_month = None; w = None
    for g in games:
        m = (g["d"].year, g["d"].month)
        if m != cur_month:
            cur_month = m
            prior = [h for h in hist if h["d"] < date(m[0], m[1], 1)]
            w = fit_logit(np.array([[lg(h["q"]), lg(h["p"]) - lg(h["q"])] for h in prior]), np.array([h["y"] for h in prior])) if len(prior) >= MIN_N else None
        if w is None: pu = g["q"]; coef = None
        else: pu = sg(w[0] + w[1] * lg(g["q"]) + w[2] * (lg(g["p"]) - lg(g["q"]))); coef = [float(v) for v in w]
        out.append(dict(g, p_used=pu, coef=coef)); hist.append(g)
    return out


def decide(p, q, pu, price):
    """returns (retained: bool, reason, shrunk_ev). p,q,pu are for this side."""
    ev = pu * e22.payout(price) - (1 - pu)
    if abs(lg(p) - lg(q)) > GAP: return False, "gap", ev
    if q < QMIN: return False, "longshot", ev
    if ev <= 0: return False, "shrunk_ev<=0", ev
    return True, "retained", ev


def build(tab):
    """-> (G games with p_used, segs, {segment: (games, plays)}); used by main() and research/eval_harness."""
    G = []
    for x in sorted(tab, key=lambda x: (x["g"]["utc"], x["g"]["id"])):
        g = x["g"]; o = g.get("odds", {}).get(BOOK[g["season"]])
        if not o or x["am"] == 0: continue
        cl = o["close"]
        if cl.get("ml_home") is None or cl.get("ml_away") is None: continue
        G.append(dict(d=g["d"], season=g["season"], id=g["id"], p=float(x["p"]), q=c2.novig(cl["ml_home"], cl["ml_away"]), y=1.0 if x["am"] > 0 else 0.0,
                      ph=cl["ml_home"], pa=cl["ml_away"]))
    G = apply_rule(G)
    segs = {"S1_2526_DK_dec15+": lambda g: g["season"] == 2026 and g["d"] >= date(2025, 12, 15),
            "S2_2526_DK_early": lambda g: g["season"] == 2026 and g["d"] < date(2025, 12, 15),
            "S3_2425_ESPNBET_jan1+": lambda g: g["season"] == 2025 and g["d"] >= date(2025, 1, 1)}
    built = {}
    for sname, f in segs.items():
        S = [g for g in G if f(g)]; plays = []
        for g in S:
            for p, q, pu, price, won in ((g["p"], g["q"], g["p_used"], g["ph"], g["y"] == 1), (1 - g["p"], 1 - g["q"], 1 - g["p_used"], g["pa"], g["y"] == 0)):
                raw_ev = p * e22.payout(price) - (1 - p)
                if raw_ev <= 0: continue
                keep, why, sev = decide(p, q, pu, price)
                plays.append(dict(d=g["d"], q=q, raw_ev=raw_ev, shrunk_ev=sev, keep=keep, why=why, won=float(won), ret=e22.payout(price) if won else -1.0, price=price, p=p, pu=pu))
        built[sname] = (S, plays)
    return G, segs, built


def main(cache, outp):
    tab = pickle.load(open(cache, "rb")); assert all(x["g"]["season"] in (2025, 2026) for x in tab)
    G, segs, built = build(tab)
    res = dict(coef_by_month={}, rule=dict(GAP=GAP, QMIN=QMIN, MIN_N=MIN_N))
    for g in G: res["coef_by_month"][g["d"].strftime("%Y-%m")] = g["coef"]

    def boot(L, f):
        by = collections.defaultdict(list)
        for z in L: by[z["d"]].append(z)
        days = sorted(by); rng = np.random.default_rng(20261202); v = []
        for _ in range(REPS):
            Z = [z for j in rng.integers(0, len(days), len(days)) for z in by[days[j]]]; v.append(f(Z))
        return [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]

    def blk(B, evk):
        if not B: return dict(n=0)
        return dict(n=len(B), mean_claimed_ev=round(float(np.mean([b[evk] for b in B])), 4), win_rate=round(float(np.mean([b["won"] for b in B])), 4),
                    market_novig_p=round(float(np.mean([b["q"] for b in B])), 4), roi=round(float(np.mean([b["ret"] for b in B])), 4),
                    roi_ci95=boot(B, lambda Z: np.mean([z["ret"] for z in Z])) if len(B) >= 20 else None)
    LL = lambda p, y: -(y * math.log(max(p, 1e-12)) + (1 - y) * math.log(max(1 - p, 1e-12)))
    for sname, (S, plays) in built.items():
        R = [b for b in plays if b["keep"]]; Sp = [b for b in plays if not b["keep"]]
        o = dict(n_games=len(S), months_with_c0=sorted({g["d"].strftime("%Y-%m") for g in S if g["coef"] is None}),
                 raw_claimed_ev20_count=sum(b["raw_ev"] >= 0.20 for b in plays), retained_claimed_ev20_count=sum(b["shrunk_ev"] >= 0.20 for b in R),
                 raw_plays=blk(plays, "raw_ev"), retained=blk(R, "shrunk_ev"), suppressed=blk(Sp, "raw_ev"),
                 suppressed_by_reason=dict(collections.Counter(b["why"] for b in Sp)),
                 suppressed_raw_ev20=blk([b for b in Sp if b["raw_ev"] >= 0.20], "raw_ev"))
        for k in ("p", "p_used", "q"):
            o[f"{k}_logloss"] = round(float(np.mean([LL(g[k], g["y"]) for g in S])), 5)
            o[f"{k}_brier"] = round(float(np.mean([(g[k] - g["y"]) ** 2 for g in S])), 5)
        o["p_used_minus_q_logloss_ci95"] = boot(S, lambda Z: np.mean([LL(z["p_used"], z["y"]) - LL(z["q"], z["y"]) for z in Z]))
        o["p_minus_q_logloss_ci95"] = boot(S, lambda Z: np.mean([LL(z["p"], z["y"]) - LL(z["q"], z["y"]) for z in Z]))
        res[sname] = o
    s1 = res["S1_2526_DK_dec15+"]
    crit = {"i_no_retained_ev20": all(res[s]["retained_claimed_ev20_count"] == 0 for s in segs),
            "ii_suppressed_roi_ci_upper_lt0_S1": bool(s1["suppressed"].get("roi_ci95") and s1["suppressed"]["roi_ci95"][1] < 0),
            "iii_p_used_not_sig_worse_than_q": all(res[s]["p_used_minus_q_logloss_ci95"][0] <= 0 for s in segs)}
    res["criteria"] = crit; res["T4_verdict"] = "SAFETY RULE PASSES (research only)" if all(crit.values()) else "SAFETY RULE FAILS"
    json.dump(res, open(outp, "w"), indent=1, default=str)
    return res


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2])
    print(json.dumps({k: v for k, v in r.items() if k != "coef_by_month"}, indent=1, default=str))
