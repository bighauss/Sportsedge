"""Fit D2 on 2019-2024 REG, evaluate on 2025 + 2026 (game_date < 2026-12-13) holdout. PAPER / 0u.

python research/nfl_drive_sim/d2_fit_eval.py --wh WAREHOUSE_DIR --freeze-utc 2026-12-13T03:00:00Z \
    --params-out params.json --report-out holdout_report.json [--sims 2000 --seed 20261213]
Outputs are aggregate numbers only (no prices, no per-game rows).
"""
import argparse
import json
import math
import random
import sys
from collections import Counter
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drive_sim as D  # noqa: E402

TRAIN = (2019, 2024)
TUNE_FROM = 2020
HOLDOUT_END = "2026-12-13"
GRID_M = [25, 50, 100, 200, 400, 800]
GRID_DECAY = [0.25, 0.5, 0.75, 1.0]
MIX = 0.05   # preregistered: sim pmf mixed 95/5 with the baseline pmf before scoring
MARGIN_SUPPORT = range(-80, 81)
TOTAL_SUPPORT = range(0, 131)


def walk(games, params, on_game):
    """Calls on_game(engine, game) for each game, with the engine holding only earlier dates."""
    eng = D.Engine(params)
    for _, grp in groupby(games, key=lambda g: g["date"]):
        grp = list(grp)
        for g in grp:
            on_game(eng, g)
        for g in grp:
            eng.add_game(g)
    return eng


def drive_logloss(games, params, lo, hi):
    tot, n = 0.0, 0

    def f(eng, g):
        nonlocal tot, n
        if not (lo <= g["season"] <= hi) or eng.n_games < 50:
            return
        rates, _ = eng.rates(g["home"], g["away"], g["neutral"], g["season"])
        for d in g["drives"]:
            if d["state"] != "normal" or d["cat"] == "EOH" or d["off"] not in rates:
                continue
            tot -= math.log(max(rates[d["off"]][d["cat"]], 1e-9))
            n += 1
    walk(games, params, f)
    return tot / max(n, 1), n


def tune(games):
    train = [g for g in games if g["season"] <= TRAIN[1]]
    res = []
    for m in GRID_M:
        for dc in GRID_DECAY:
            ll, n = drive_logloss(train, {"shrink_m": m, "season_decay": dc}, TUNE_FROM, TRAIN[1])
            res.append({"shrink_m": m, "season_decay": dc, "drive_logloss": round(ll, 6), "drives": n})
    best = min(res, key=lambda r: r["drive_logloss"])
    return {"shrink_m": best["shrink_m"], "season_decay": best["season_decay"]}, res


def empirical_pmf(vals, support):
    c = Counter(vals)
    n = len(vals) + 0.5 * len(support)
    return {x: (c[x] + 0.5) / n for x in support}


def sim_pmf(vals, support, base):
    c, n = Counter(vals), len(vals)
    return {x: (1 - MIX) * c[x] / n + MIX * base[x] for x in support}


def mid_pit(vals, x):
    n = len(vals)
    below = sum(1 for v in vals if v < x) / n
    eq = sum(1 for v in vals if v == x) / n
    return below + 0.5 * eq


def coverage(pits, levels=(0.5, 0.8, 0.9)):
    return {str(c): round(sum(1 for p in pits if (1 - c) / 2 <= p <= (1 + c) / 2) / len(pits), 4)
            for c in levels}


def boot_ci(diffs, seed, b=2000):
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(b))
    return [round(means[int(0.025 * b)], 5), round(means[int(0.975 * b)], 5)]


def _stat(o, name, k):
    if name == "points":
        return sum(o["pts"][k])
    if name == "total_yards":
        return o["pass_yds"][k] + o["rush_yds"][k]
    if name == "fg_made":
        return o["fgm"][k]
    return o[name][k]


TEAM_STATS = ["points", "pass_yds", "rush_yds", "total_yards", "first_downs", "turnovers",
              "fg_made", "fg_long", "punts"]


def evaluate(games, params, sims, seed):
    train = [g for g in games if TRAIN[0] <= g["season"] <= TRAIN[1]]
    base_m = empirical_pmf([sum(D.actual_outcome(g)["pts"][0]) - sum(D.actual_outcome(g)["pts"][1])
                            for g in train], MARGIN_SUPPORT)
    base_t = empirical_pmf([sum(map(sum, D.actual_outcome(g)["pts"])) for g in train], TOTAL_SUPPORT)
    train_home_win = sum(1 for g in train if sum(D.actual_outcome(g)["pts"][0]) >
                         sum(D.actual_outcome(g)["pts"][1])) / len(train)
    rows = []

    def f(eng, g):
        if g["season"] <= TRAIN[1] or g["date"] >= HOLDOUT_END:
            return
        ctx = eng.context(g["home"], g["away"], g["neutral"], g["season"])
        sm = D.simulate(ctx, sims, D.game_seed(g["game_id"], seed), D.ot_rule(g["season"]))
        rows.append((g, D.actual_outcome(g), sm))
    walk(games, params, f)

    rep = {"holdout_games": len(rows)}
    final_mismatch = sum(1 for g, a, _ in rows if g.get("final") and
                         (sum(a["pts"][0]), sum(a["pts"][1])) != g["final"])
    rep["pbp_vs_schedule_final_mismatch_games"] = final_mismatch
    # full-game margin / total log score vs baseline
    for name, fn, base, sup in (("margin", lambda o: sum(o["pts"][0]) - sum(o["pts"][1]), base_m, MARGIN_SUPPORT),
                                ("total", lambda o: sum(map(sum, o["pts"])), base_t, TOTAL_SUPPORT)):
        ls_sim, ls_base, pits = [], [], []
        for g, a, sm in rows:
            vals = [fn(o) for o in sm]
            x = fn(a)
            p = sim_pmf(vals, sup, base)
            ls_sim.append(-math.log(p.get(x, MIX * 1e-4)))
            ls_base.append(-math.log(base.get(x, 1e-6)))
            pits.append(mid_pit(vals, x))
        diffs = [s - b for s, b in zip(ls_sim, ls_base)]
        rep[name] = {"logscore_sim": round(sum(ls_sim) / len(ls_sim), 5),
                     "logscore_baseline": round(sum(ls_base) / len(ls_base), 5),
                     "diff_sim_minus_baseline": round(sum(diffs) / len(diffs), 5),
                     "diff_ci95_game_bootstrap": boot_ci(diffs, seed),
                     "central_interval_coverage": coverage(pits),
                     "mean_sim": round(sum(sum(fn(o) for o in sm) / len(sm) for _, _, sm in rows) / len(rows), 3),
                     "mean_actual": round(sum(fn(a) for _, a, _ in rows) / len(rows), 3)}
    # home win (ties half) log loss vs baseline home-win rate
    ll_s, ll_b = [], []
    for g, a, sm in rows:
        p = D.price(sm, "moneyline", side="home")
        pw = min(max(p["win"] + 0.5 * p["tie"], 1e-4), 1 - 1e-4)
        y = 1.0 if sum(a["pts"][0]) > sum(a["pts"][1]) else (0.5 if sum(a["pts"][0]) == sum(a["pts"][1]) else 0.0)
        ll_s.append(-(y * math.log(pw) + (1 - y) * math.log(1 - pw)))
        ll_b.append(-(y * math.log(train_home_win) + (1 - y) * math.log(1 - train_home_win)))
    d = [s - b for s, b in zip(ll_s, ll_b)]
    rep["home_win"] = {"logloss_sim": round(sum(ll_s) / len(d), 5), "logloss_baseline": round(sum(ll_b) / len(d), 5),
                       "diff_ci95_game_bootstrap": boot_ci(d, seed + 1)}
    # period scoring shares and period totals
    per = {}
    for pr in ("Q1", "Q2", "Q3", "Q4", "1H", "2H"):
        sim_mean = sum(sum(D.period_points(o, 0, pr) + D.period_points(o, 1, pr) for o in sm) / len(sm)
                       for _, _, sm in rows) / len(rows)
        act_mean = sum(D.period_points(a, 0, pr) + D.period_points(a, 1, pr) for _, a, _ in rows) / len(rows)
        pits = [mid_pit([D.period_points(o, 0, pr) + D.period_points(o, 1, pr) for o in sm],
                        D.period_points(a, 0, pr) + D.period_points(a, 1, pr)) for _, a, sm in rows]
        per[pr] = {"mean_sim_total": round(sim_mean, 3), "mean_actual_total": round(act_mean, 3),
                   "central_interval_coverage": coverage(pits)}
    tot_s = sum(per[q]["mean_sim_total"] for q in ("Q1", "Q2", "Q3", "Q4"))
    tot_a = sum(per[q]["mean_actual_total"] for q in ("Q1", "Q2", "Q3", "Q4"))
    for q in ("Q1", "Q2", "Q3", "Q4"):
        per[q]["share_sim"] = round(per[q]["mean_sim_total"] / tot_s, 4)
        per[q]["share_actual"] = round(per[q]["mean_actual_total"] / tot_a, 4)
    hs = {"sim": D.Counter(), "act": D.Counter()}
    for _, a, sm in rows:
        for kk, v in D.price(sm, "highest_scoring_half").items():
            hs["sim"][kk] += v / len(rows)
        h1 = D.period_points(a, 0, "1H") + D.period_points(a, 1, "1H")
        h2 = D.period_points(a, 0, "2H") + D.period_points(a, 1, "2H")
        hs["act"]["1H" if h1 > h2 else ("2H" if h2 > h1 else "tie")] += 1 / len(rows)
    per["highest_scoring_half"] = {k: {x: round(v, 4) for x, v in c.items()} for k, c in hs.items()}
    rep["periods"] = per
    # team stats: mean bias and 80% coverage
    ts = {}
    for st in TEAM_STATS:
        pits, ms, ma = [], 0.0, 0.0
        for _, a, sm in rows:
            for k in (0, 1):
                vals = [_stat(o, st, k) for o in sm]
                pits.append(mid_pit(vals, _stat(a, st, k)))
                ms += sum(vals) / len(vals)
                ma += _stat(a, st, k)
        ts[st] = {"mean_sim": round(ms / len(pits), 3), "mean_actual": round(ma / len(pits), 3),
                  "central_interval_coverage": coverage(pits)}
    rep["team_stats"] = ts
    rep["overtime"] = {"rate_sim": round(sum(D.price(sm, "overtime")["yes"] for _, _, sm in rows) / len(rows), 4),
                       "rate_actual": round(sum(1 for _, a, _ in rows if a["ot"]) / len(rows), 4)}
    fm_s, fm_a = Counter(), Counter()
    ll_s, ll_b = [], []
    for _, a, sm in rows:
        for kk, v in D.price(sm, "first_score_method").items():
            fm_s[kk] += v / len(rows)
        fm_a[a["first"][1] if a["first"] else "none"] += 1 / len(rows)
        if a["first"]:
            p = D.price(sm, "first_score_team")
            ph = min(max(p["home"] / max(p["home"] + p["away"], 1e-9), 1e-4), 1 - 1e-4)
            y = 1 if a["first"][0] == 0 else 0
            ll_s.append(-(y * math.log(ph) + (1 - y) * math.log(1 - ph)))
            ll_b.append(math.log(2))
    rep["first_score"] = {"method_sim": {k: round(v, 4) for k, v in fm_s.items()},
                          "method_actual": {k: round(v, 4) for k, v in fm_a.items()},
                          "team_logloss_sim": round(sum(ll_s) / len(ll_s), 5),
                          "team_logloss_coinflip": round(math.log(2), 5)}
    return rep


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--wh", required=True)
    a.add_argument("--freeze-utc", required=True)
    a.add_argument("--params-out", required=True)
    a.add_argument("--report-out", required=True)
    a.add_argument("--sims", type=int, default=2000)
    a.add_argument("--seed", type=int, default=20261213)
    x = a.parse_args(argv)
    games = D.load_games(x.wh, x.freeze_utc, range(2019, 2027))
    games = [g for g in games if g["date"] < HOLDOUT_END]
    best, grid = tune(games)
    params = dict(D.DEFAULT, **best)
    Path(x.params_out).write_text(json.dumps({"model": "D2", "params": params, "tuning_grid": grid,
                                              "tune_seasons": [TUNE_FROM, TRAIN[1]], "freeze_utc": x.freeze_utc,
                                              "status": "PAPER / 0u"}, indent=1, sort_keys=True) + "\n")
    rep = evaluate(games, params, x.sims, x.seed)
    rep.update({"model": "D2", "freeze_utc": x.freeze_utc, "sims_per_game": x.sims, "seed": x.seed,
                "holdout": "2025 REG + 2026 REG game_date < 2026-12-13", "status": "PAPER / 0u",
                "note": "pbp-derived stats; no sportsbook prices; no edge claim"})
    Path(x.report_out).write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: rep[k] for k in ("holdout_games", "margin", "total", "home_win")}, indent=1))


if __name__ == "__main__":
    main()
