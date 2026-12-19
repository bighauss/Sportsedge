"""Fit CP1 on season 2025 (2024-25), evaluate on 2026 (2025-26) and 2027 (2026-27 to date).

python research/cbb_player_props/cp1_fit_eval.py --data CAPTURE_DIR --freeze-utc 2026-12-13T18:00:00Z \
    --params-out research/cbb_player_props/params.json --report-out research/cbb_player_props/holdout_report.json

Writes aggregate numbers only (no player rows, no names). PAPER / 0u.
"""
import argparse
import copy
import json
import math
import random
import sys
from collections import defaultdict, deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cbb_props as C  # noqa: E402

FIT, HOLD = (2025,), (2026, 2027)
MIN_PROJ = 10.0
R_GRID = [1.0, 1.5, 2, 3, 4, 5, 6, 8, 10, 13, 16, 20, 30, 50, 100, 1e6]


def walk(rows, params, score_seasons, keep_trailing=False):
    """Project each participated player-game from strictly earlier slate days, then update."""
    e = C.Engine(params)
    trail = defaultdict(lambda: deque(maxlen=5))
    out = []
    for day, day_rows in C.by_day(rows):
        if day_rows[0]["season"] in score_seasons:
            if day_rows[0]["season"] != e.season:
                e._new_season(day_rows[0]["season"])
            for r in day_rows:
                try:
                    pr = e.project(r["pid"], r["opp_id"])
                except C.NoData:
                    continue
                if pr["min"] < MIN_PROJ:
                    continue
                rec = {"season": r["season"], "game_id": r["game_id"], "pr": pr,
                       "act": {k: r[k] for k in C.BASE}, "nmin": r["min"] * 40 / r["gm"]}
                for c, parts in C.COMBOS.items():
                    rec["act"][c] = sum(r[x] for x in parts)
                if keep_trailing:
                    rec["trail"] = list(trail[r["pid"]])
                out.append(rec)
        e.update(day_rows)
        if keep_trailing:
            for r in day_rows:
                a = {k: r[k] for k in C.BASE}
                for c, parts in C.COMBOS.items():
                    a[c] = sum(r[x] for x in parts)
                if trail[r["pid"]] and trail[r["pid"]][-1]["season"] != r["season"]:
                    trail[r["pid"]].clear()
                a["season"] = r["season"]
                trail[r["pid"]].append(a)
    return out


def league_priors(rows, params):
    p = copy.deepcopy(params)
    paces = [r["pace"] for r in rows if r["pace"]]
    p["pace"] = round(sum(paces) / len(paces), 3)
    adj = sum(r["min"] * ((r["pace"] or p["pace"]) / p["pace"]) for r in rows)
    p["prior"] = {k: round(sum(r[k] for r in rows) / adj, 5) for k in C.BASE}
    return p


def deviance(recs):
    d = 0.0
    for x in recs:
        d += (x["pr"]["min"] - x["nmin"]) ** 2 / 25.0
        for k in C.BASE:
            y, m = x["act"][k], max(x["pr"]["mu"][k], 1e-9)
            d += 2 * ((y * math.log(y / m) if y > 0 else 0) - (y - m))
    return d / max(len(recs), 1)


def fit(rows):
    fit_rows = [r for r in rows if r["season"] in FIT]
    p = league_priors(fit_rows, C.DEFAULT)
    best = None
    grid = []
    for lm in (0.7, 0.8, 0.85, 0.9, 0.95):
        for lr in (0.85, 0.9, 0.95, 0.98):
            q = dict(p, lam_min=lm, lam_rate=lr)
            dv = deviance(walk(fit_rows, q, FIT))
            grid.append({"lam_min": lm, "lam_rate": lr, "deviance": round(dv, 5)})
            if best is None or dv < best[0]:
                best = (dv, q)
    p = best[1]
    recs = walk(fit_rows, p, FIT)
    p["r"] = {}
    for m in C.MARKETS:
        ll = {r: sum(C.nb_logpmf(x["act"][m], x["pr"]["mu"][m], r) for x in recs) for r in R_GRID}
        p["r"][m] = max(ll, key=ll.get)
    ratios = [x["nmin"] / x["pr"]["min"] for x in recs]
    mean = sum(ratios) / len(ratios)
    var = sum((v - mean) ** 2 for v in ratios) / len(ratios)
    p["k_min"] = round(1.0 / var, 3)
    p["fit_n"] = len(recs)
    p["grid"] = grid
    return p


def pit(x, mu, r, u):
    lo = C.nb_cdf(x - 1, mu, r)
    hi = C.nb_cdf(x, mu, r)
    return lo + u * (hi - lo)


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def game_bias(rows):
    """Descriptive row-mean prediction minus outcome, resampling whole games."""
    groups = defaultdict(list)
    for game, error in rows:
        if game is None or not math.isfinite(error):
            raise ValueError("Expected game ID and finite error")
        groups[game].append(error)
    pairs = [(sum(groups[g]), len(groups[g])) for g in sorted(groups)]
    n = sum(count for _, count in pairs)
    out = {"games": len(pairs), "rows": n, "ci95": None,
           "bias": sum(total for total, _ in pairs) / n if n else None}
    if len(pairs) >= 2:
        rng = random.Random(20261213)
        draws = []
        for _ in range(1000):
            totals, counts = zip(*rng.choices(pairs, k=len(pairs)))
            draws.append(sum(totals) / sum(counts))
        draws.sort()
        out["ci95"] = [draws[24], draws[974]]
    return out


def evaluate(recs, p, label_seasons, dd_sample=6000):
    rng = random.Random(20261213)
    rep = {}
    pts_coverage = []
    for m in C.MARKETS:
        r = p["r"][m]
        n = sp = so = c50 = c80 = 0
        hist = [0] * 10
        lm = lb = 0.0
        npair = 0
        for x in recs:
            if x["season"] not in label_seasons:
                continue
            mu, y = x["pr"]["mu"][m], x["act"][m]
            u = pit(y, mu, r, rng.random())
            n += 1; sp += mu; so += y
            c50 += 0.25 <= u <= 0.75; c80 += 0.1 <= u <= 0.9
            if m == "pts":
                pts_coverage.append(0.1 <= u <= 0.9)
            hist[min(int(u * 10), 9)] += 1
            t = [a[m] for a in x.get("trail", [])]
            if len(t) >= 3:
                line = math.floor(sum(t) / len(t)) + 0.5
                po = C.p_over(line, mu, r)[0]
                pb = (sum(v > line for v in t) + 0.5) / (len(t) + 1)
                lm += ll(po, y > line); lb += ll(pb, y > line); npair += 1
        if n:
            rep[m] = {"n": n, "mean_pred": round(sp / n, 3), "mean_obs": round(so / n, 3),
                      "coverage50": round(c50 / n, 4), "coverage80": round(c80 / n, 4),
                      "pit_deciles": [round(h / n, 4) for h in hist],
                      "proxy_line_n": npair,
                      "proxy_logloss_model": round(lm / npair, 5) if npair else None,
                      "proxy_logloss_trailing5": round(lb / npair, 5) if npair else None}
    pool = [x for x in recs if x["season"] in label_seasons]
    if pool:
        rep["pts"]["game_bootstrap"] = game_bias(
            (x["game_id"], x["pr"]["mu"]["pts"] - x["act"]["pts"]) for x in pool)
        rep["pts"]["coverage80_game_bootstrap"] = game_bias(
            (x["game_id"], covered - 0.8) for x, covered in zip(pool, pts_coverage))
    sample = rng.sample(pool, min(dd_sample, len(pool)))
    for i, b in enumerate(C.BINARY):
        errors = []
        bins = defaultdict(lambda: [0, 0.0, 0])
        n = sp = so = lmod = lbase = 0.0
        base = sum(1 for x in pool if _tens(x["act"]) >= 2 + i) / max(len(pool), 1)
        for j, x in enumerate(sample):
            pr = C.joint_binary(x["pr"]["mu"], p, sims=600, seed=j)[i]
            y = _tens(x["act"]) >= 2 + i
            errors.append((x["game_id"], pr - y))
            n += 1; sp += pr; so += y
            lmod += ll(pr, y); lbase += ll(base, y)
            bk = f"{min(int(pr * 10), 9) / 10:.1f}"
            bins[bk][0] += 1; bins[bk][1] += pr; bins[bk][2] += y
        if n:
            rep[b] = {"game_bootstrap": game_bias(errors), "n_sampled": int(n), "mean_pred": round(sp / n, 4), "rate": round(so / n, 4),
                      "logloss_model": round(lmod / n, 5),
                      "logloss_constant_pool_rate": round(lbase / n, 5),
                      "constant_rate_note": "in-sample pooled holdout rate (favours the baseline)",
                      "reliability": [{"bin": k, "n": v[0], "pred": round(v[1] / v[0], 4),
                                       "obs": round(v[2] / v[0], 4)} for k, v in sorted(bins.items())]}
    return rep


def _tens(a):
    return sum(a[s] >= 10 for s in C.DD_STATS)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--freeze-utc", required=True)
    ap.add_argument("--params-out", required=True)
    ap.add_argument("--report-out", required=True)
    a = ap.parse_args(argv)
    rows, census = C.load(a.data, a.freeze_utc)
    p = fit(rows)
    recs = walk(rows, p, FIT + HOLD, keep_trailing=True)
    hold = [x for x in recs if x["season"] in HOLD]
    report = {"status": C.STATUS, "freeze_utc": a.freeze_utc, "load_census": census,
              "eligibility": f"participated (minutes > 0), >= 3 prior games this season, projected minutes >= {MIN_PROJ}",
              "seasons": {"fit": list(FIT), "holdout": list(HOLD)},
              "holdout_games": len({x["game_id"] for x in hold}), "holdout_player_games": len(hold),
              "pooled": evaluate(recs, p, HOLD),
              "by_season": {str(s): evaluate(recs, p, (s,), dd_sample=3000) for s in HOLD},
              "dk_comparison": "NO_DATA: no DraftKings CBB player-prop history in the repo",
              "first_half_player_props": C.NO_MODEL["first_half"]}
    Path(a.params_out).write_text(json.dumps(p, indent=1, sort_keys=True) + "\n")
    Path(a.report_out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: report["pooled"][k] for k in report["pooled"]}, indent=0)[:4000])


if __name__ == "__main__":
    main()
