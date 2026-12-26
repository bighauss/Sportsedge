"""Fit WL3 on nflverse 2023-2025 REG box scores (no prices).

python -m research.nfl_props_wl3.fit <dir with stats_player_week_2023..2025.csv and games.csv> [--out params.json]

Stages (each a grid search on squared error, every input strictly before the target week):
  1 team volume (decay, shrink m, opponent beta; winsor bounds = 2.5/97.5% of fit team-games)
  2 shares (decay, m, gamma, C; role priors = mean share in played games); target = actual player
    volume given the actual team total, so shares are fitted apart from team volume
  3 rate shrinkage K per rate;  4 QB rushing per start (decay, m)
  5 mean calibration a + b*raw per market, then dispersion on the calibrated means.
Starter QB = nflverse games.csv starting QB; outs = roster-proxy players absent from the target box
score (disclosed oracle proxies, as in WL2's fit).
"""
import json
import math
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.nfl_props_wl2 import fit as F2
from research.nfl_props_wl3 import model as M
from research.nfl_usage_props.opportunity_pool import GSIS, PoolError

FIT_SEASONS = (2023, 2024, 2025)
DECAYS = [round(0.5 + 0.05 * i, 2) for i in range(11)]
TEAM_M = [0, 0.5, 1, 2, 3, 4, 6, 8, 12, 16]
BETAS = [round(0.1 * i, 1) for i in range(16)]
SHARE_DECAYS = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
SHARE_M = [0, 0.25, 0.5, 1, 2, 3, 4, 6]
GAMMAS = [0, 0.25, 0.5, 0.75, 1.0]
COVER = [0.85, 0.9, 0.95, 1.0]
K_GRID = [0, 2, 5, 10, 20, 40, 80, 160, 320, 640, 1280]
QB_M = [0, 0.5, 1, 2, 3, 4, 6, 8, 12]
CAL_FLOOR = {"Receptions": 1.0, "Receiving Yards": 8, "Rushing Yards": 8, "Rush + Rec Yards": 10,
             "Passing Yards": 100, "Pass Attempts": 15, "Completions": 10, "Passing TDs": .5, M.QB_RUSH: None}
STAT = dict(F2.STAT, **{M.QB_RUSH: lambda r: r["rushyd"]})
N_Q = 200


def schedule(path):
    """WL2 schedule plus the opponent (from the game id)."""
    out = F2.schedule(path)
    for (s, w, t), v in out.items():
        a, h = v["game"].split("_")[2:4]
        v["opp"] = h if t == a else a
    return out


def targets(D, sched, seasons):
    """(season, team, week, starter, opp) for fit team-games with >= 4 prior games and a listed starter."""
    out = []
    for (s, t, w) in sorted(D.tg):
        if s not in seasons or len(D.team_weeks(t, (s, w))) < M.MIN_TEAM_GAMES:
            continue
        sc = sched.get((s, w, t))
        if sc and sc["starter"] and GSIS.fullmatch(sc["starter"]):
            out.append((s, t, w, sc["starter"], sc["opp"]))
    return out


def roster(D, team, target, actual):
    roles = {}
    for w in D.team_weeks(team, target)[-3:]:
        for r in D.by_team[target[0], team][w]:
            if GSIS.fullmatch(r["pid"]):
                roles[r["pid"]] = r["role"]
    return roles, {p for p in roles if p not in actual}


def _ew_sums(vals, d, lo=-math.inf, hi=math.inf):
    return (sum(d ** i * min(max(x, lo), hi) for i, x in enumerate(vals)), sum(d ** i for i in range(len(vals))))


def fit_team(D, tg_list, seasons):
    out, report = {}, {}
    for k in M.TEAM_FIELDS:
        vals = [v[k] for (s, t, w), v in D.tg.items() if s in seasons]
        lo, hi = (float(x) for x in np.percentile(vals, [2.5, 97.5]))
        data = []
        for s, t, w, _, opp in tg_list:
            own = [D.tg[s, t, x][k] for x in reversed(D.team_weeks(t, (s, w)))]
            ow = sorted(x for x in range(1, w) if (s, opp, x) in D.allowed)
            data.append((own, [D.allowed[s, opp, x][k] for x in reversed(ow)], D.league((s, w))[0][k], D.tg[s, t, w][k]))
        L = np.array([d[2] for d in data]); y = np.array([d[3] for d in data])
        best = None
        for dc in DECAYS:
            on, od = map(np.array, zip(*(_ew_sums(d[0], dc, lo, hi) for d in data)))
            an, ad = map(np.array, zip(*(_ew_sums(d[1], dc, lo, hi) if d[1] else (0.0, 0.0) for d in data)))
            for m in TEAM_M:
                own = (on + m * L) / np.maximum(od + m, 1e-12)
                al = np.where(ad + m > 0, (an + m * L) / np.maximum(ad + m, 1e-12), L)
                for b in BETAS:
                    pred = own * np.maximum(0.5, 1 + b * (al / L - 1))
                    sse = float(((pred - y) ** 2).mean())
                    if best is None or sse < best[0]:
                        best = (sse, dc, m, b)
        plain = float(np.mean([(np.mean(d[0][:8]) - d[3]) ** 2 for d in data]))  # WL2's 8-game mean
        out[k] = dict(decay=best[1], m=best[2], beta=best[3], lo=lo, hi=hi, league_fallback=float(np.mean(vals)))
        report[k] = dict(mse_wl3=round(best[0], 3), mse_plain_last8=round(plain, 3), n=len(data))
    return out, report


def share_data(D, tg_list, k, seasons):
    num_f, den_f = M.SHARE_FIELDS[k]
    rows, prior = [], defaultdict(list)
    for (s, t, w), v in D.tg.items():
        if s in seasons and v[den_f] > 0:
            for r in D.by_team[s, t][w]:
                if r["role"] != "QB":
                    prior[r["role"]].append(r[num_f] / v[den_f])
    prior = {r: float(np.mean(x)) for r, x in prior.items()}
    for g, (s, t, w, *_r) in enumerate(tg_list):
        actual = {r["pid"]: r for r in D.by_team[s, t][w]}
        roles, outs = roster(D, t, (s, w), actual)
        hist = M.share_history(D, t, (s, w), k)
        total = D.tg[s, t, w][den_f]
        for p, role in roles.items():
            if role == "QB" or p in outs:
                continue
            rows.append((g, hist.get(p, []), prior.get(role, 0.0), actual[p][num_f], total))
    return rows, prior


def fit_shares(D, tg_list, seasons):
    out, report = {}, {}
    for k in M.SHARE_FIELDS:
        rows, prior = share_data(D, tg_list, k, seasons)
        grp = np.array([r[0] for r in rows]); pr = np.array([r[2] for r in rows])
        y = np.array([r[3] for r in rows]); tot = np.array([r[4] for r in rows])
        has = np.array([bool(r[1]) for r in rows])
        best = None
        for dc in SHARE_DECAYS:
            sn, sd = map(np.array, zip(*(_ew_sums(r[1], dc) for r in rows)))
            for m in SHARE_M:
                raw = np.where(has | (m > 0), (sn + m * pr) / np.maximum(sd + m, 1e-12), 0.0)
                S = np.bincount(grp, raw, minlength=grp.max() + 1)
                for ga in GAMMAS:
                    for C in COVER:
                        with np.errstate(divide="ignore", invalid="ignore"):
                            sc = np.where(S > 0, (C / S) ** ga, 0.0)
                            sc = np.where(S * sc > 1, 1 / S, sc)
                        pred = tot * raw * sc[grp]
                        sse = float(((pred - y) ** 2).mean())
                        if best is None or sse < best[0]:
                            best = (sse, dc, m, ga, C)
        out[k] = dict(decay=best[1], m=best[2], gamma=best[3], C=best[4], prior=prior)
        report[k] = dict(mse=round(best[0], 4), n=len(rows))
    return out, report


def fit_K(D, tg_list):
    data = defaultdict(list)
    for s, t, w, starter, _ in tg_list:
        actual = {r["pid"]: r for r in D.by_team[s, t][w]}
        roles, outs = roster(D, t, (s, w), actual)
        lg = D.league((s, w))[1]
        for p, role in list(roles.items()) + [(starter, "QB")]:
            if p in outs or p not in actual or (role == "QB" and p != starter):
                continue
            mine = [r for r in D.by_pid[s, p] if r["week"] < w]
            rl = mine[-1]["role"] if mine else role
            names = ("comp", "ypa", "tdr") if p == starter else ("catch", "ypt", "ypc")
            for name in names:
                num, den = M.RATE[name]
                L = lg[rl][num] / max(lg[rl][den], 1e-9)
                data[name].append((sum(r[num] for r in mine), sum(r[den] for r in mine), L,
                                   actual[p][num], actual[p][den]))
    out, report = {}, {}
    for name, rows in data.items():
        a = np.array(rows, dtype=float)
        sse = {K: float((((a[:, 0] + K * a[:, 2]) / np.maximum(a[:, 1] + K, 1e-9) * a[:, 4] - a[:, 3]) ** 2).mean())
               for K in K_GRID}
        out[name] = min(sse, key=sse.get)
        report[name] = dict(K=out[name], mse=round(sse[out[name]], 3), mse_K20=round(sse[20], 3), n=len(rows))
    return out, report


def fit_qb_rush(D, tg_list):
    rows = []
    for s, t, w, starter, _ in tg_list:
        actual = {r["pid"]: r for r in D.by_team[s, t][w]}
        if starter not in actual:
            continue
        starts = sorted((r for r in D.by_pid[s, starter] if r["week"] < w
                         and D.tg[s, r["team"], r["week"]]["qb"] == starter), key=lambda r: -r["week"])
        rows.append(([r["rushyd"] for r in starts], D.league((s, w))[2], actual[starter]["rushyd"]))
    L = np.array([r[1] for r in rows]); y = np.array([r[2] for r in rows])
    best = None
    for dc in DECAYS:
        sn, sd = map(np.array, zip(*(_ew_sums(r[0], dc) for r in rows)))
        for m in QB_M:
            pred = (sn + m * L) / np.maximum(sd + m, 1e-12)
            pred = np.where(sd + m > 0, pred, L)
            sse = float(((pred - y) ** 2).mean())
            if best is None or sse < best[0]:
                best = (sse, dc, m)
    return (dict(decay=best[1], m=best[2], league_fallback=float(y.mean())),
            dict(mse=round(best[0], 2), mse_league_mean=round(float(((L - y) ** 2).mean()), 2), n=len(rows)))


def samples(D, tg_list, params, raw):
    """(market, mean, actual, season, game) for played roster players and the starter."""
    out, counts = [], defaultdict(int)
    for s, t, w, starter, opp in tg_list:
        actual = {r["pid"]: r for r in D.by_team[s, t][w]}
        _, outs = roster(D, t, (s, w), actual)
        try:
            proj, _ = M.project(D, t, (s, w), starter, outs=outs, params=params, opp=opp, raw=raw)
        except PoolError as e:
            counts["pool_" + str(e)] += 1
            continue
        counts["team_games"] += 1
        for p, v in proj.items():
            if p not in actual:
                continue
            for mk, mu in (v["raw"] if raw else v["means"]).items():
                out.append((mk, mu, STAT[mk](actual[p]), s, D.tg[s, t, w]["game"]))
    return out, dict(counts)


def fit_calibration(smp):
    by = defaultdict(list)
    for mk, raw, y, *_ in smp:
        if CAL_FLOOR[mk] is None or raw >= CAL_FLOOR[mk]:
            by[mk].append((raw, y))
    out = {}
    for mk, xs in sorted(by.items()):
        a = np.array(xs)
        b, c = np.polyfit(a[:, 0], a[:, 1], 1)
        out[mk] = dict(a=round(float(c), 5), b=round(float(b), 5), floor=CAL_FLOOR[mk], n=len(xs),
                       mean_raw=round(float(a[:, 0].mean()), 3), mean_actual=round(float(a[:, 1].mean()), 3))
    return out


def additive(xs, bins=3):
    xs = sorted(xs)
    size = len(xs) / bins
    parts = [xs[round(i * size):round((i + 1) * size)] for i in range(bins)]
    qs = []
    for b in parts:
        z = sorted(x - mu for mu, x in b)
        qs.append([round(z[min(len(z) - 1, round(j * (len(z) - 1) / N_Q))], 3) for j in range(N_Q + 1)])
    return dict(dist="empirical_additive", edges=[round(b[0][0], 3) for b in parts[1:]], q=qs, n=len(xs),
                n_per_bin=[len(b) for b in parts])


def fit_dispersion(smp):
    by = defaultdict(list)
    for mk, mu, x, *_ in smp:
        if CAL_FLOOR[mk] is None or mu >= CAL_FLOOR[mk]:
            by[mk].append((mu, x))
    out = {}
    for mk, xs in sorted(by.items()):
        if mk == M.QB_RUSH:
            out[mk] = additive(xs)
        elif mk in M.COUNT:
            best = max(F2.R_GRID, key=lambda r: F2.nb_ll(xs, r))
            out[mk] = dict(dist="negbin" if best else "poisson", r=best, n=len(xs),
                           at_grid_edge=best in (F2.R_GRID[1], F2.R_GRID[-1]))
        else:
            out[mk] = F2.empirical(xs)
    return out


def fit(rows, sched, seasons):
    D = M.Data(rows)
    tgl = targets(D, sched, seasons)
    params, rep = {}, {}
    params["team"], rep["team"] = fit_team(D, tgl, seasons)
    params["share"], rep["share"] = fit_shares(D, tgl, seasons)
    params["K"], rep["K"] = fit_K(D, tgl)
    params["qb_rush"], rep["qb_rush"] = fit_qb_rush(D, tgl)
    smp_raw, counts = samples(D, tgl, params, raw=True)
    params["calibration"] = fit_calibration(smp_raw)
    smp, _ = samples(D, tgl, params, raw=False)
    params["dispersion"] = fit_dispersion(smp)
    rep["sample_counts"] = counts
    return params, rep


def main(folder, out_path, seasons=FIT_SEASONS):
    folder = Path(folder)
    files = [folder / f"stats_player_week_{s}.csv" for s in seasons]
    rows = M.load(files)
    sched = schedule(folder / "games.csv")
    params, rep = fit(rows, sched, tuple(seasons))
    params["meta"] = dict(label="WL3_PARAMS_PAPER_0U", fit_seasons=list(seasons), price_data_used=False,
                          sources={p.name: sha256(p.read_bytes()).hexdigest() for p in files + [folder / "games.csv"]},
                          fit_report=rep)
    Path(out_path).write_text(json.dumps(params, indent=1, sort_keys=True) + "\n")
    print(json.dumps(rep, indent=1))
    return params


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("folder"); ap.add_argument("--out", default=str(Path(__file__).with_name("params.json")))
    ap.add_argument("--seasons", default=",".join(map(str, FIT_SEASONS)), help="development fits only, e.g. 2023,2024")
    a = ap.parse_args()
    seasons = tuple(int(x) for x in a.seasons.split(","))
    if not set(seasons) <= set(FIT_SEASONS):
        raise SystemExit("WL3 fits only on 2023-2025")
    main(a.folder, a.out, seasons)
