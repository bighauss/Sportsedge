"""Out-of-sample read of the possession simulator against a plain ratings baseline and DraftKings. PAPER / 0u.

python evaluate_game.py --data DIR --params params.json --seasons 2026 --rows ROWS.parquet --out OUT.json [--dk DK_PRIVATE.parquet]

PLAIN: the same point-in-time efficiency ridge and pace rating, no components, no simulation: margin
and total are linear in expected margin (with a home term) and total, fitted on 2023-2025, one normal sd each, team
scores follow from both, and P(overtime) is the 2023-2025 rate.
Differences are SIM minus PLAIN on the same games (negative = SIM better), resampled by whole date.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import calibrate as C
import matchup as MU
import score as SC
from sportsedge.sim.evaluate import _ll, holm, score_binary, score_numeric
from research.shared_bootstrap import mean_difference

PRIMARY = ("win_log_loss", "FG_margin_crps", "FG_total_crps", "ot_log_loss")


def plain(games, rates, tune):
    """Baseline rows for every game, fitted on the games flagged in `tune`."""
    x = rates["ppp"] * rates["pace"].mean(1, keepdims=True)
    m, t, site = x[:, 0] - x[:, 1], x.sum(1), np.where(games.neutral, 0., 1.)
    y = SC.actuals(games)
    means, sds = {}, {}
    for k in SC.QUANTITIES:
        one = np.ones(len(games))
        A = np.c_[one, m, site] if k.endswith("margin") else np.c_[one, t] if k.endswith("total") else np.c_[one, m, t, site]
        b = np.linalg.lstsq(A[tune], y[k][tune], rcond=None)[0]
        means[k], sds[k] = A @ b, float((y[k][tune] - A[tune] @ b).std())
    d = SC.normal_rows(means, sds, games)
    d["p_ot"] = float((games.n_ot[tune] > 0).mean())
    return d


def boot(diff, dates, reps=4000):
    """Date-clustered mean difference with 95% CI and a two-sided normal p-value from the cluster spread."""
    by = {}
    for d, v in zip(dates, diff):
        by.setdefault(str(d)[:10], []).append(float(v))
    r = mean_difference(by, reps=reps, block_unit="date")
    s, n = np.array([sum(v) for v in by.values()]), np.array([len(v) for v in by.values()])
    k = len(n)
    se = math.sqrt(((s - r["mean"] * n) ** 2).sum() * k / max(k - 1, 1)) / n.sum()
    return {"mean": r["mean"], "ci95": r["ci95"], "blocks": k, "p": math.erfc(abs(r["mean"]) / se / math.sqrt(2)) if se else 1.}


def losses(d, games):
    y = SC.actuals(games)
    out = {k + "_crps": d[k + "_crps"].to_numpy() for k in SC.QUANTITIES}
    out |= {k + "_mae": np.abs(d[k + "_mean"].to_numpy() - y[k]) for k in SC.QUANTITIES}
    lo = 1 / 4000
    out["win_log_loss"] = np.array([_ll(min(max(p, lo), 1 - lo), w) for p, w in zip(d.p_home, y["FG_margin"] > 0)])
    out["ot_log_loss"] = np.array([_ll(min(max(p, lo), 1 - lo), w) for p, w in zip(d.p_ot, games.n_ot > 0)])
    return out


def summary(d, games):
    y = SC.actuals(games)
    out = {"n": len(games), "p_ot": float(d.p_ot.mean()), "ot_rate": float((games.n_ot > 0).mean())}
    for k in SC.QUANTITIES:
        e = d[k + "_mean"].to_numpy() - y[k]
        out[k] = {"mae": float(np.abs(e).mean()), "bias": float(e.mean()), "resid_sd": float(e.std()),
                  "sim_sd": float(np.sqrt((d[k + "_sd"] ** 2).mean())), "slope": float(np.polyfit(d[k + "_mean"], y[k], 1)[0]),
                  **{f"cover{int(100 * v)}": SC.coverage(d, k, v) for v in (.5, .8, .95)}}
    return out


def compare(a, b, games, keys):
    la, lb = losses(a, games), losses(b, games)
    return {k: {"a": float(la[k].mean()), "b": float(lb[k].mean()), **boot(la[k] - lb[k], games.date)} for k in keys}


def dk_block(d, base, games, dk):
    """SIM and PLAIN against the DraftKings main lines on the games that have them."""
    i = pd.Series(np.arange(len(games)), index=games.game_id)
    y = SC.actuals(games)
    out = {}
    spec = {"Spread FG": "FG_margin", "Total FG": "FG_total", "Spread 1H": "1H_margin", "Total 1H": "1H_total",
            "Team Total FG HOME": "FG_home", "Team Total FG AWAY": "FG_away"}
    lab = dk.market + " " + dk.period + (" " + dk.subject).where(dk.market.eq("Team Total"), "")
    for name, q in spec.items():
        z = dk[(lab == name) & dk.game_id.isin(i.index)].drop_duplicates("game_id", keep="last")
        j = i[z.game_id].to_numpy()
        line = (-z.line if "Spread" in name else z.line).to_numpy(float)
        for who, r in (("sim", d), ("plain", base)):
            rows = [{"pred": p, "actual": a, "dk": l, "date": str(t)[:10]} for p, a, l, t in
                    zip(r[q + "_mean"].to_numpy()[j], y[q][j], line, games.date.to_numpy()[j])]
            out[f"{name} | {who}"] = score_numeric(rows, block="date")
    z = dk[(lab == "Moneyline FG") & dk.p_dk.notna() & dk.game_id.isin(i.index)].drop_duplicates("game_id", keep="last")
    j = i[z.game_id].to_numpy()
    for who, r in (("sim", d), ("plain", base)):
        rows = [{"p": float(np.clip(p, 1 / 4000, 1 - 1 / 4000)), "won": bool(w > 0), "p_dk": float(q), "date": str(t)[:10]}
                for p, w, q, t in zip(r.p_home.to_numpy()[j], y["FG_margin"][j], z.p_dk, games.date.to_numpy()[j])]
        out[f"Moneyline FG | {who}"] = {k: v for k, v in score_binary(rows, block="date").items() if k != "calibration"}
    return out


def main(a):
    params = json.load(open(a.params))
    g, rates = C.load(a.data)
    tune = g.season.between(*C.TUNE).to_numpy()
    base = plain(g, rates, tune)
    keep = g.season.isin(a.seasons).to_numpy().copy()
    if a.sample:
        keep &= np.random.default_rng(1).random(len(g)) < a.sample / keep.sum()
    games = g[keep].reset_index(drop=True)
    inp = MU.inputs({k: v[keep] for k, v in rates.items()}, params, params["cal"], games[["gp_home", "gp_away"]].min(axis=1).to_numpy(), games.neutral)
    base = base[keep].reset_index(drop=True)
    if a.from_rows:                                             # the same draws, already reduced: rescore only
        r = pd.read_parquet(a.from_rows).set_index("game_id").loc[games.game_id].reset_index()
        d = r[[c for c in r if c.startswith("sim_")]].rename(columns=lambda c: c[4:])
    else:
        d = SC.run(inp, params, games, n=a.draws)
    keys = PRIMARY + tuple(f"{k}_{m}" for m in ("mae", "crps") for k in SC.QUANTITIES if f"{k}_{m}" not in PRIMARY)
    vs = compare(d, base, games, keys)
    for k, p in zip(PRIMARY, holm([vs[k]["p"] for k in PRIMARY])):
        vs[k]["holm_p"] = p
    out = {"status": "PAPER_0U_UNVALIDATED", "seasons": a.seasons, "draws": a.draws, "sim": summary(d, games),
           "plain": summary(base, games), "sim_minus_plain": vs}
    if a.dk:
        out["vs_dk"] = dk_block(d, base, games, pd.read_parquet(a.dk))
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
    if a.rows:
        rows = games[["game_id", "season", "date", "home_name", "away_name", "neutral", "home_score", "away_score",
                      "home_1h", "away_1h", "n_ot"]].join(d.add_prefix("sim_")).join(base.add_prefix("plain_"))
        rows.to_parquet(a.rows)
    f = lambda x: {k: (round(v, 3) if isinstance(v, float) else v) for k, v in x.items()}
    for who in ("sim", "plain"):
        print(who, out[who]["n"], "ot", round(out[who]["p_ot"], 4), round(out[who]["ot_rate"], 4))
        for k in SC.QUANTITIES:
            print("  ", k, f(out[who][k]))
    for k, v in vs.items():
        print(k, round(v["a"], 4), round(v["b"], 4), "diff", round(v["mean"], 4), np.round(v["ci95"], 4).tolist(), "p", round(v["p"], 4), v.get("holm_p"))
    for k, v in out.get("vs_dk", {}).items():
        print(k, json.dumps(v.get("vs_dk")))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--params", required=True)
    p.add_argument("--seasons", type=int, nargs="+", required=True)
    p.add_argument("--draws", type=int, default=2000)
    p.add_argument("--sample", type=int, default=0)
    p.add_argument("--rows")
    p.add_argument("--out")
    p.add_argument("--dk")
    p.add_argument("--from-rows")
    main(p.parse_args())
