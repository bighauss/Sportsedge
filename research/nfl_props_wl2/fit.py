"""Fit WL2 mean bias, dispersion and the GT team-volume factor on nflverse 2023-2025 REG box scores.

python -m research.nfl_props_wl2.fit <dir with stats_player_week_2023..2025.csv and games.csv> [--out params.json]

No DraftKings or other price data is read. Starter QB in the fit = the nflverse games.csv
starting QB (stands in for the pregame designation). Outs in the fit = roster-proxy players
absent from the target game's box score (stands in for the pregame inactive list). Both are
disclosed proxies; every rate, share and team volume uses weeks strictly before the target.
"""
import csv
import json
import math
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from research.nfl_props_wl2 import model as M
from research.nfl_usage_props.opportunity_pool import PoolError

FIT_SEASONS = (2023, 2024, 2025)
# Prop-relevant floors on the unbiased mean (DK posts lines for these players).
FLOOR = {"Receptions": 1.5, "Receiving Yards": 15, "Rushing Yards": 15, "Rush + Rec Yards": 20,
         "Passing Yards": 100, "Pass Attempts": 15, "Completions": 10, "Passing TDs": .5}
STAT = {"Receptions": lambda r: r["rec"], "Receiving Yards": lambda r: r["recyd"],
        "Rushing Yards": lambda r: r["rushyd"], "Rush + Rec Yards": lambda r: r["rushyd"] + r["recyd"],
        "Passing Yards": lambda r: r["passyd"], "Pass Attempts": lambda r: r["att"],
        "Completions": lambda r: r["comp"], "Passing TDs": lambda r: r["passtd"]}
R_GRID = [None] + [round(1.15 ** i, 4) for i in range(0, 60)]
S0_GRID = [round(0.4 * 1.06 ** i, 4) for i in range(0, 60)]
S1_GRID = [i / 10 for i in range(-10, 21)]
N_BINS, N_Q = 6, 200


def schedule(path):
    """(season, week, team) -> dict(starter, margin, total, game) from nflverse games.csv."""
    out = {}
    with Path(path).open(encoding="utf8", newline="") as f:
        for g in csv.DictReader(f):
            if g["game_type"] != "REG":
                continue
            s, w = int(g["season"]), int(g["week"])
            sp = float(g["spread_line"]) if g["spread_line"] else None
            tl = float(g["total_line"]) if g["total_line"] else None
            for side, opp, sign in (("home", "away", 1), ("away", "home", -1)):
                out[s, w, g[f"{side}_team"]] = dict(starter=g[f"{side}_qb_id"], game=g["game_id"],
                                                    margin=None if sp is None else sign * sp, total=tl,
                                                    gameday=g["gameday"], gametime=g["gametime"])
    return out


def samples(rows, sched, seasons, params=None, gt=False):
    """Yield (market, mu, actual, season, game) for prop-relevant played player-games."""
    by_team, by_season = M.index(rows)
    out, counts = [], defaultdict(int)
    for (season, team), weeks in sorted(by_team.items()):
        if season not in seasons:
            continue
        for week in sorted(weeks):
            s = sched.get((season, week, team))
            if not s or not s["starter"]:
                counts["no_schedule_starter"] += 1
                continue
            actual = {r["pid"]: r for r in weeks[week]}
            tv = M.team_volume(by_team, team, (season, week))
            if tv is None:
                counts["fewer_than_4"] += 1
                continue
            roles = {r["pid"] for g in tv[0][-3:] for r in g}
            outs = {p for p in roles if p not in actual}
            g = (s["margin"], s["total"]) if gt and s["margin"] is not None and s["total"] is not None else None
            if gt and g is None:
                counts["gt_missing_line"] += 1
                continue
            try:
                proj, _ = M.project(by_team, by_season, team, (season, week), s["starter"], outs=outs,
                                    params=params, gt=g)
            except PoolError as e:
                counts["pool_" + str(e)] += 1
                continue
            counts["team_games"] += 1
            for pid, v in proj.items():
                if pid not in actual:
                    continue
                for mk, mu in v["means"].items():
                    raw = mu / (params or {}).get("bias", {}).get(mk, 1.0)
                    if raw >= FLOOR[mk]:
                        out.append((mk, mu, STAT[mk](actual[pid]), season, s["game"]))
    return out, dict(counts)


def gt_rows(rows, sched, seasons):
    by_team, _ = M.index(rows)
    data = []
    for (season, team), weeks in by_team.items():
        if season not in seasons:
            continue
        for week in weeks:
            s = sched.get((season, week, team))
            tv = M.team_volume(by_team, team, (season, week))
            if not s or tv is None or s["margin"] is None or s["total"] is None:
                continue
            act = {a: sum(r[a] for r in weeks[week]) for a in ("att", "car")}
            data.append((s["margin"], s["total"], {a: act[a] / tv[2][a] for a in act if tv[2][a]}))
    return data


def fit_gt(data):
    import numpy as np
    mean_total = float(np.mean([d[1] for d in data]))
    out = {"mean_total": mean_total, "n_team_games": len(data), "label": "NOT_POINT_IN_TIME"}
    for k in ("att", "car"):
        X = np.array([[1, d[0], d[1] - mean_total] for d in data if k in d[2]])
        y = np.array([d[2][k] - 1 for d in data if k in d[2]])
        beta = np.linalg.lstsq(X, y, rcond=None)[0]
        out[k] = dict(c=float(beta[0]), a=float(beta[1]), b=float(beta[2]))
    return out


def nb_ll(xs, r):
    return sum(M.nb_logpmf(round(max(x, 0)), mu, r) for mu, x in xs)


def gamma_ll(xs, spec):
    tot = 0.0
    for mu, x in xs:
        a = M.shape_for(spec, mu)
        th = mu / a
        if x <= 0.5:
            tot += math.log(max(M.gamma_cdf(0.5, mu, a), 1e-300))
        else:
            tot += (a - 1) * math.log(x) - x / th - math.lgamma(a) - a * math.log(th)
    return tot


def fit_dispersion(smp):
    by = defaultdict(list)
    for mk, mu, x, *_ in smp:
        by[mk].append((mu, x))
    out = {}
    for mk, xs in sorted(by.items()):
        if mk in M.COUNT:
            best = max(R_GRID, key=lambda r: nb_ll(xs, r))
            out[mk] = dict(dist="negbin" if best else "poisson", r=best, n=len(xs),
                           at_grid_edge=best in (R_GRID[1], R_GRID[-1]))
        else:
            ref = sorted(mu for mu, _ in xs)[len(xs) // 2]
            sub = xs[::max(1, len(xs) // 3000)]  # grid search on a fixed thinning, then refine s0 on all
            best = max(((s0, s1) for s1 in S1_GRID for s0 in S0_GRID[::3]),
                       key=lambda p: gamma_ll(sub, dict(s0=p[0], s1=p[1], ref=ref)))
            s1 = best[1]
            s0 = max(S0_GRID, key=lambda v: gamma_ll(xs, dict(s0=v, s1=s1, ref=ref)))
            gam = dict(dist="gamma", s0=s0, s1=s1, ref=round(ref, 3), n=len(xs),
                       implied_cv_at_ref=round(1 / math.sqrt(s0), 4), at_grid_edge=s1 in (S1_GRID[0], S1_GRID[-1]))
            out[mk] = dict(empirical(xs), gamma_alternative=gam)
    return out


def empirical(xs):
    """Quantiles of actual/mean in N_BINS equal-count bins of the mean (the WL2 yards distribution)."""
    xs = sorted(xs)
    size = len(xs) / N_BINS
    bins = [xs[round(i * size):round((i + 1) * size)] for i in range(N_BINS)]
    edges = [round(b[0][0], 3) for b in bins[1:]]
    qs = []
    for b in bins:
        z = sorted(x / mu for mu, x in b)
        qs.append([round(z[min(len(z) - 1, round(j * (len(z) - 1) / N_Q))], 4) for j in range(N_Q + 1)])
    return dict(dist="empirical_ratio", edges=edges, q=qs, n=len(xs), n_per_bin=[len(b) for b in bins])


def fit_bias(smp):
    s = defaultdict(lambda: [0.0, 0.0, 0])
    for mk, mu, x, *_ in smp:
        s[mk][0] += x; s[mk][1] += mu; s[mk][2] += 1
    return {mk: round(a / b, 4) for mk, (a, b, n) in sorted(s.items())}, {mk: v[2] for mk, v in s.items()}


def holdout(rows, sched):
    """Fit on 2023-2024, score 2025 at synthetic lines floor(mu)+0.5 (box scores only, no prices)."""
    from research.nfl_props_wl1.score import CV, pois_over, ll
    from statistics import NormalDist
    tr, _ = samples(rows, sched, (2023, 2024))
    bias, _ = fit_bias(tr)
    p = dict(bias=bias)
    tr2, _ = samples(rows, sched, (2023, 2024), params=p)
    p["dispersion"] = fit_dispersion(tr2)
    te, _ = samples(rows, sched, (2025,), params=p)
    out = defaultdict(lambda: dict(n=0, ll_wl1=0.0, ll_wl2=0.0, p_wl2=0.0, y=0.0))
    for mk, mu, x, *_ in te:
        raw = mu / bias[mk]
        line = math.floor(raw) + 0.5
        y = 1.0 if x > line else 0.0
        if mk in M.COUNT:
            p1 = pois_over(raw, line)
        else:
            p1 = 1 - NormalDist(raw, CV[mk] * raw).cdf(line)
        p1 = min(max(p1, .01), .99)
        p2 = M.p_over(mk, mu, line, p)
        o = out[mk]
        if mk in M.YARDS:
            pg = M.p_over(mk, mu, line, dict(dispersion={mk: p["dispersion"][mk]["gamma_alternative"]}))
            o["ll_gamma"] = o.get("ll_gamma", 0.0) + ll(pg, y)
        o["n"] += 1; o["ll_wl1"] += ll(p1, y); o["ll_wl2"] += ll(p2, y); o["p_wl2"] += p2; o["y"] += y
    return {mk: dict(n=o["n"], logloss_wl1_dist=round(o["ll_wl1"] / o["n"], 4),
                     logloss_wl2_dist=round(o["ll_wl2"] / o["n"], 4),
                     logloss_gamma_alternative=round(o["ll_gamma"] / o["n"], 4) if "ll_gamma" in o else None,
                     mean_p_over_wl2=round(o["p_wl2"] / o["n"], 4), freq_over=round(o["y"] / o["n"], 4))
            for mk, o in sorted(out.items())}


def main(folder, out_path):
    folder = Path(folder)
    files = [folder / f"stats_player_week_{s}.csv" for s in FIT_SEASONS]
    rows = M.load(files)
    sched = schedule(folder / "games.csv")
    smp0, counts = samples(rows, sched, FIT_SEASONS)
    bias, n_bias = fit_bias(smp0)
    params = dict(bias=bias)
    smp, _ = samples(rows, sched, FIT_SEASONS, params=params)
    params["dispersion"] = fit_dispersion(smp)
    params["gt"] = fit_gt(gt_rows(rows, sched, FIT_SEASONS))
    params["meta"] = dict(label="WL2_PARAMS_PAPER_0U", fit_seasons=list(FIT_SEASONS), price_data_used=False,
                          sources={p.name: sha256(p.read_bytes()).hexdigest() for p in files + [folder / "games.csv"]},
                          sample_counts=counts, n_by_market=n_bias, floors=FLOOR)
    Path(out_path).write_text(json.dumps(params, indent=1, sort_keys=True) + "\n")
    report = dict(holdout_2025_fit_2023_2024=holdout(rows, sched))
    print(json.dumps(dict(params=params, report=report), indent=1))
    return params, report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("folder"); ap.add_argument("--out", default=str(Path(__file__).with_name("params.json")))
    ap.add_argument("--report")
    a = ap.parse_args()
    _, rep = main(a.folder, a.out)
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=1) + "\n")
