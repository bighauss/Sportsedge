"""Simulate one season day by day and score it against the baselines. PAPER / 0u, research only.

    python -m research.mlb_pa_sim.run --data DIR --out DIR --season 2024 --n 2000 [--no-statcast]

Everything fitted (move tables, hazards, reliever choice, Statcast coefficients) comes from seasons before
--season; rates and features come from days before each game. Holdout seasons (see PREREGISTRATION.md) need
--holdout, which refuses to overwrite an existing result.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
from multiprocessing import Pool
import os
import pickle
import time

import numpy as np

from . import baselines, fit, forecast, frame, quality, score

HERE = os.path.dirname(os.path.abspath(__file__))
HOLDOUT = (2025, 2026)


def prepare(data, season, statcast=True):
    fr = frame.load(data, range(2021, season + 1))
    cfg = json.load(open(os.path.join(HERE, "rates_config.json")))
    tables, beta = forecast.fitted_parts(fr, season, fit.usage_pass(fr.pa, fr.games))
    kw = dict(rate_cfg=cfg["cfg"], league_tau=cfg["league_tau"])
    daily = coef = None
    if statcast:
        daily = quality.load_daily(data, range(2021, season + 1), fr.code["player"])
        walked = forecast.pa_walk(fr, daily, **kw)
        coef = forecast.residual_coef(walked, season)
        tables = replace(tables, form=forecast.spread(walked, coef, season))
    inputs = list(forecast.build_inputs(fr, [season], tables, beta, daily=daily, coef=coef, **kw))
    return fr, tables, inputs


def _part(a):
    inputs, tables, n = a
    return forecast.run_season(inputs, tables, n=n, batch=8)


def simulate(inputs, tables, n, procs=2):
    k = -(-len(inputs) // (procs * 4))
    with Pool(procs) as p:
        o = p.map(_part, [(inputs[i:i + k], tables, n) for i in range(0, len(inputs), k)], chunksize=1)
    return forecast.cat_parts(o)


def intervals(fr, ids, sim):
    gl, g = baselines.game_lines(fr), [x[0] for x in ids]
    _, pl = baselines.player_lines(fr)
    pl = pl.set_index(["game_pk", "top"])
    a = gl["FG"].loc[g].to_numpy()
    out = {"TEAM_RUNS": score.coverage(sim["runs"], a), "TOTAL": score.coverage(sim["total"], a.sum(1))}
    for k in ("PITCHER_K", "PITCHER_OUTS", "PITCHER_ER"):
        out[k] = score.coverage(sim[k], np.array([[pl.loc[(x, t), k] for t in (False, True)] for x in g]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--no-statcast", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    a = ap.parse_args()
    tag = f"{a.season}{'_nostatcast' if a.no_statcast else ''}"
    dst = os.path.join(a.out, f"summary_{tag}.json")
    if (a.season in HOLDOUT) != a.holdout or (a.holdout and os.path.exists(dst)):
        raise SystemExit("HOLDOUT_GUARD")
    t = time.time()
    fr, tables, inputs = prepare(a.data, a.season, not a.no_statcast)
    print("inputs", len(inputs), round(time.time() - t), flush=True)
    sim = simulate([x[1] for x in inputs], tables, a.n)
    ids = [(x[2], x[1].lineup) for x in inputs]
    os.makedirs(a.out, exist_ok=True)
    pickle.dump((ids, [x[1].starters for x in inputs], sim), open(os.path.join(a.out, f"sim_{tag}.pkl"), "wb"))
    print("sim", round(time.time() - t), flush=True)
    nine = forecast.starting_nine(fr.pa)
    sps = fr.pa.groupby(["game_pk", "top"]).pitcher.first().to_dict()
    B, N = score.rows(fr, ids, sim, baselines.walk(fr, [a.season], nine, sps))
    tb = score.table(B, N)
    pickle.dump((B, N), open(os.path.join(a.out, f"rows_{tag}.pkl"), "wb"))
    json.dump({"season": a.season, "n_draws": a.n, "statcast": not a.no_statcast, "games": len(ids),
               "markets": tb, "interval_80": intervals(fr, ids, sim)}, open(dst, "w"), indent=1, default=float)
    score.show(tb)
    print(json.dumps(intervals(fr, ids, sim)), round(time.time() - t))


if __name__ == "__main__":
    main()
