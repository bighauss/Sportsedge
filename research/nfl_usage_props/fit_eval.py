"""Fit U1 on 2019-2024 REG weeks, evaluate on the 2025 + 2026 (before 2026-12-13) holdout. PAPER / 0u.

python research/nfl_usage_props/fit_eval.py --wh WAREHOUSE_DIR --freeze-utc 2026-12-13T03:00:00Z \
    --params-out params.json --report-out holdout_report.json
Outputs are aggregate numbers only (no prices, no per-player rows).
"""
import argparse
import copy
import json
import math
import random
import sys
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usage_props as U  # noqa: E402

TRAIN = (2019, 2024)
HOLDOUT_END = "2026-12-13"
R_GRID = [0.5, 1, 2, 3, 5, 8, 12, 20, 35, 60, 100, 1e6]
K_GRID = [0.6, 0.8, 1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 4, 5, 6.5, 8, 10, 13, 17]
LAM_P = [0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0]
LAM_T = [0.7, 0.8, 0.9, 0.95, 1.0]


def eligible(market, m, pos):
    if market.startswith("pass_"):
        return m["att"] >= 15
    if market.startswith("rush_") and market != "rush_rec_yds":
        return m["car"] >= 3
    if market in ("rec_yds", "receptions", "rec_tds"):
        return m["tgt"] >= 2
    if market == "rush_rec_yds":
        return m["car"] + m["tgt"] >= 4 and pos != "QB"
    if market in ("anytime_td", "td_2plus"):
        return pos in ("RB", "WR", "TE", "QB", "FB") and m["rtd"] + m["ctd"] >= 0.05
    return False


def observed(market, r):
    if market in ("anytime_td", "td_2plus"):
        return r["rtd"] + r["ctd"]
    return sum(r[c] for c in U.MARKETS[market][1])


def priors(rows):
    t = defaultdict(float)
    for r in rows:
        if TRAIN[0] <= r["season"] <= TRAIN[1] and r["stype"] == "REG":
            for c in U.STATS:
                t[c] += r[c]
    teams = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r in rows:
        if TRAIN[0] <= r["season"] <= TRAIN[1] and r["stype"] == "REG":
            teams[(r["game_id"], r["team"])] = [r["t_att"], r["t_car"], r["t_rz_car"], r["t_rz_tgt"]]
    n = max(1, len(teams))
    tp = [sum(v[i] for v in teams.values()) / n for i in range(4)]
    return ({"catch": t["rec"] / t["tgt"], "ypt": t["ycd"] / t["tgt"], "ypc": t["ryd"] / t["car"],
             "cmp": t["cmp"] / t["att"], "ypa": t["pyd"] / t["att"], "ptd": t["ptd"] / t["att"],
             "int": t["int"] / t["att"]},
            {"att": tp[0], "car": tp[1], "rz_car": tp[2], "rz_tgt": tp[3]})


def collect(rows, params, train_only=False):
    """One walk; returns records (season, week, game_id, pos, means, feats, obs-row, baseline means)."""
    recs, hist = [], defaultdict(lambda: deque(maxlen=8))

    def on_week(wk, e):
        if wk[0]["stype"] != "REG" or (train_only and wk[0]["season"] > TRAIN[1]):
            return
        for r in wk:
            pr = e.project(r["pid"], r["team"])
            if pr is None:
                continue
            h = hist[r["pid"]]
            base = {c: sum(x[c] for x in h) / len(h) for c in U.STATS} if h else None
            recs.append({"season": r["season"], "week": r["week"], "game_id": r["game_id"],
                         "pos": r["pos"], "m": pr[0], "f": pr[1], "y": r, "base": base})

    e = U.Engine(params)
    for wk in U.by_week(rows):
        if train_only and wk[0]["season"] > TRAIN[1]:
            break
        on_week(wk, e)
        e.update(wk)
        for r in wk:
            hist[r["pid"]].append({c: r[c] for c in U.STATS})
    return recs


def pois_dev(recs, cols):
    d = 0.0
    for x in recs:
        for c in cols:
            mu, y = max(x["m"][c], 1e-6), x["y"][c]
            if x["m"][c] >= 1:
                d += 2 * ((y * math.log(y / mu) if y > 0 else 0) - (y - mu))
    return d


def fit_td(recs, feat_a, feat_b, ycol):
    """Poisson regression y ~ b1*a + b2*b (identity link, no intercept), projected Newton."""
    b = [0.1, 0.01]
    data = [(x["f"][feat_a], x["m"][feat_b], x["y"][ycol]) for x in recs]
    for _ in range(100):
        g, H = [0.0, 0.0], [[0.0, 0.0], [0.0, 0.0]]
        for a, c, y in data:
            mu = max(b[0] * a + b[1] * c, 1e-9)
            g[0] += (y / mu - 1) * a; g[1] += (y / mu - 1) * c
            w = y / mu ** 2
            H[0][0] += w * a * a; H[0][1] += w * a * c; H[1][1] += w * c * c
        det = H[0][0] * H[1][1] - H[0][1] ** 2
        if det <= 0:
            break
        s0 = (H[1][1] * g[0] - H[0][1] * g[1]) / det
        s1 = (H[0][0] * g[1] - H[0][1] * g[0]) / det
        nb = [max(1e-6, b[0] + s0), max(1e-6, b[1] + s1)]
        if abs(nb[0] - b[0]) + abs(nb[1] - b[1]) < 1e-9:
            b = nb; break
        b = nb
    return b


def apply_td(recs, td):
    for x in recs:
        x["m"]["rtd"] = td["b_rz_r"] * x["f"]["rz_car_exp"] + td["b_r"] * x["m"]["car"]
        x["m"]["ctd"] = td["b_rz_c"] * x["f"]["rz_tgt_exp"] + td["b_c"] * x["m"]["tgt"]


def fit_dists(recs, params):
    p = params
    for mk, (kind, _) in U.MARKETS.items():
        sub = [(U.mean_of(mk, x["m"]), observed(mk, x["y"])) for x in recs if eligible(mk, x["m"], x["pos"])]
        sub = [(mu, y) for mu, y in sub if mu > 0]
        if kind in ("count", "td"):
            if mk == "td_2plus":
                continue
            ll = lambda r: sum(math.log(max(U.nb_pmf(int(max(0, y)), mu, r), 1e-300)) for mu, y in sub)  # noqa
            p["r"][mk] = max(R_GRID, key=ll)
        else:
            p["zero"][mk] = logistic([(math.log(mu), 1.0 if y <= 0 else 0.0) for mu, y in sub])
            def gll(k):
                s = 0.0
                for mu, y in sub:
                    if y <= 0:
                        continue
                    th = mu / (1 - U.p_zero(mu, p["zero"][mk])) / k
                    s += (k - 1) * math.log(y) - y / th - k * math.log(th) - math.lgamma(k)
                return s
            p["shape"][mk] = max(K_GRID, key=gll)
    p["r"]["td_2plus"] = p["r"]["anytime_td"]
    return p


def logistic(data):
    """Fit P(zero) = 1/(1+exp(a+b x)) by Newton on the log-likelihood."""
    a, b = 3.0, -1.0
    for _ in range(50):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, z in data:
            q = 1 / (1 + math.exp(max(-50, min(50, a + b * x))))  # P(zero)
            r = (1 - q) - (1 - z)   # derivative wrt (a+bx) of loglik of non-zero logit
            g0 += -r; g1 += -r * x
            w = q * (1 - q)
            h00 += w; h01 += w * x; h11 += w * x * x
        det = h00 * h11 - h01 ** 2
        if det <= 1e-12:
            break
        da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        s = max(1.0, abs(da) + abs(db))   # damped step
        da, db = da / s, db / s
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-9:
            break
    return [a, b]


def cdf(mk, mu, y, p):
    kind = U.MARKETS[mk][0]
    if kind == "yards":
        return U.yard_cdf(y, mu, p["zero"][mk], p["shape"][mk])
    return U.nb_cdf(y, mu, p["r"][mk])


def evaluate(recs, p, seed=20261213):
    rnd = random.Random(seed)
    out = {}
    for mk, (kind, _) in U.MARKETS.items():
        sub = [x for x in recs if eligible(mk, x["m"], x["pos"])]
        if not sub:
            out[mk] = {"n": 0}; continue
        dec, cov50, cov80, ll_m, ll_b, nb_ = [0] * 10, 0, 0, 0.0, 0.0, 0
        sm = so = 0.0
        rel = defaultdict(lambda: [0, 0.0, 0.0])
        for x in sub:
            mu, y = U.mean_of(mk, x["m"]), observed(mk, x["y"])
            sm += mu; so += y
            if kind == "td":
                line = 0.5 if mk == "anytime_td" else 1.5
                po = U.prob_over(mk, x["m"], line, p)[0]
                hit = 1 if y > line else 0
                ll_m += -math.log(min(max(po if hit else 1 - po, 1e-12), 1))
                b = rel[min(9, int(po * 10))]; b[0] += 1; b[1] += po; b[2] += hit
                if x["base"] is not None:
                    bmu = x["base"]["rtd"] + x["base"]["ctd"]
                    pb = 1 - U.nb_cdf(math.floor(line), max(bmu, 1e-6), p["r"][mk])
                    pb = min(max(pb, 1e-6), 1 - 1e-6)
                    ll_b += -math.log(pb if hit else 1 - pb)
                    pm2 = min(max(po, 1e-6), 1 - 1e-6)
                    ll_b_m = -math.log(pm2 if hit else 1 - pm2)
                    x.setdefault("_pair", {})[mk] = ll_b_m
                    nb_ += 1
                continue
            hi = cdf(mk, mu, y, p)
            lo = cdf(mk, mu, y - 1, p) if kind == "count" else (0.0 if y <= 0 else hi)
            if kind == "yards" and y <= 0:
                lo, hi = 0.0, cdf(mk, mu, 0, p)
            u = lo + (hi - lo) * rnd.random()
            dec[min(9, int(u * 10))] += 1
            cov50 += 0.25 <= u <= 0.75
            cov80 += 0.10 <= u <= 0.90
            if x["base"] is not None:  # proxy line from the trailing-8 baseline mean (pre-game, model-free)
                bmu = sum(x["base"][c] for c in U.MARKETS[mk][1])
                line = max(0.5, math.floor(bmu) + 0.5)
                hit = 1 if y > line else 0
                bm = dict(x["m"])
                for c in U.MARKETS[mk][1]:
                    bm[c] = x["base"][c]
                pm = min(max(1 - cdf(mk, mu, line, p), 1e-6), 1 - 1e-6)
                pb = min(max(1 - cdf(mk, max(bmu, 1e-6), line, p), 1e-6), 1 - 1e-6)
                ll_m += -math.log(pm if hit else 1 - pm)
                ll_b += -math.log(pb if hit else 1 - pb)
                nb_ += 1
        n = len(sub)
        r = {"n": n, "mean_pred": round(sm / n, 3), "mean_obs": round(so / n, 3)}
        if kind == "td":
            r["logloss_model"] = round(ll_m / n, 5)
            r["paired_n"] = nb_
            pairs = [x["_pair"][mk] for x in sub if "_pair" in x and mk in x["_pair"]]
            r["paired_logloss_model"] = round(sum(pairs) / max(1, len(pairs)), 5)
            r["paired_logloss_trailing8"] = round(ll_b / max(1, nb_), 5)
            r["reliability"] = [{"bin": f"{k / 10:.1f}", "n": v[0], "pred": round(v[1] / v[0], 4),
                                 "obs": round(v[2] / v[0], 4)} for k, v in sorted(rel.items())]
        else:
            r["pit_deciles"] = [round(d / n, 4) for d in dec]
            r["coverage50"] = round(cov50 / n, 4)
            r["coverage80"] = round(cov80 / n, 4)
            r["proxy_line_n"] = nb_
            r["proxy_line_logloss_model"] = round(ll_m / max(1, nb_), 5)
            r["proxy_line_logloss_trailing8"] = round(ll_b / max(1, nb_), 5)
        out[mk] = r
    return out


def fit(rows, log=print):
    p = copy.deepcopy(U.DEFAULT)
    p["prior"], p["team_prior"] = priors(rows)
    cols = ["tgt", "car", "att"]
    best = None
    for lp in LAM_P:
        p["lam_player"] = lp
        d = pois_dev(collect(rows, p, train_only=True), cols)
        log(f"lam_player={lp} dev={d:.1f}")
        best = (d, lp) if best is None or d < best[0] else best
    p["lam_player"] = best[1]
    best = None
    for lt in LAM_T:
        p["lam_team"] = lt
        d = pois_dev(collect(rows, p, train_only=True), cols)
        log(f"lam_team={lt} dev={d:.1f}")
        best = (d, lt) if best is None or d < best[0] else best
    p["lam_team"] = best[1]
    recs = collect(rows, p)
    train = [x for x in recs if x["season"] <= TRAIN[1]]
    br = fit_td(train, "rz_car_exp", "car", "rtd")
    bc = fit_td(train, "rz_tgt_exp", "tgt", "ctd")
    p["td"] = {"b_rz_r": br[0], "b_r": br[1], "b_rz_c": bc[0], "b_c": bc[1]}
    apply_td(recs, p["td"])
    fit_dists(train, p)
    return p, recs


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--wh", required=True)
    a.add_argument("--freeze-utc", required=True)
    a.add_argument("--params-out", required=True)
    a.add_argument("--report-out", required=True)
    x = a.parse_args(argv)
    rows = U.load_warehouse(x.wh, x.freeze_utc, range(2019, 2027))
    sched = {r["game_id"]: r["gameday"] for r in U.load_schedule(x.wh, x.freeze_utc)}
    p, recs = fit(rows)
    hold = [r for r in recs if r["season"] >= 2025 and sched.get(r["game_id"], "9999") < HOLDOUT_END]
    rep = {"status": U.STATUS, "train": "2019-2024 REG", "holdout": f"2025 REG + 2026 REG games before {HOLDOUT_END}",
           "freeze_utc": x.freeze_utc, "holdout_player_games": len(hold),
           "holdout_games": len({r["game_id"] for r in hold}),
           "by_season": {s: evaluate([r for r in hold if r["season"] == s], p) for s in (2025, 2026)},
           "pooled": evaluate(hold, p),
           "p2s1_overlap": "NO_DATA: no DK two-sided capture for 2025-2026 is in the repo or warehouse; "
                           "P2S-1/frozen prop_row are price-anchored, so no projection exists to compare",
           "no_model": U.NO_MODEL,
           "edge_claim": "NONE: no DraftKings history; proxy lines come from a trailing-8 baseline, not a book"}
    Path(x.params_out).write_text(json.dumps(p, indent=1, sort_keys=True))
    Path(x.report_out).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps(rep["pooled"], indent=1)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
