"""Which rating groups help margin and total out of sample. PAPER / 0u. Rules in PREREG.md.

python ablate_game.py --data DIR --params params.json --seasons 2026 --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

import build as B
import calibrate as C
import evaluate_game as EG
import matchup as MU
import ratings as R
import sim as S


def two_point(data):
    """Point-in-time two-point percentage by matchup, with the rim percentage's penalties; cached."""
    path = os.path.join(data, "two_pct_pre.npy")
    if not os.path.exists(path):
        d = pd.read_parquet(os.path.join(data, "design.parquet"))
        d["two_d"] = d.rim_pct_d + d.mid_pct_d
        d["two"] = (d.rim_pct_n + d.mid_pct_n) / d.two_d
        p, _ = R.walk(d, "two", "two_d", R.Ridge(*B.RIDGE["rim_pct"]))
        np.save(path, p.reshape(-1, 2)[:, ::-1])
    return np.load(path)


def rest_columns(games):
    """Home and away rest-class dummies (2-3 days is the reference; a first game of the season is 7+)."""
    long = pd.concat([games[["season", "date", "game_id", s]].rename(columns={s: "t"}).assign(s=s) for s in ("home_id", "away_id")])
    long = long.sort_values(["date", "game_id"])
    long["gap"] = long.groupby(["season", "t"]).date.diff().dt.days.fillna(99)
    out = {}
    for s in ("home_id", "away_id"):
        gap = long[long.s == s].set_index("game_id").gap.reindex(games.game_id).to_numpy()
        out[s] = np.c_[gap <= 1, (gap >= 4) & (gap <= 6), gap >= 7].astype(float)
    return out["home_id"], out["away_id"]


def designs(games, rates, params, two):
    """{group: {target: matrix}}; "full" and one entry per group removed (rest: added)."""
    r = MU.clip_rates(rates)
    tune = games.season.between(*C.TUNE).to_numpy()
    lg = {k: float(np.average(v[tune])) for k, v in r.items()}
    pace = rates["pace"].mean(1, keepdims=True)
    comp = lambda x: MU.analytic_ppp(x, params) * pace
    hold = lambda *ks: {k: np.full_like(v, lg[k]) if k in ks else v for k, v in r.items()}
    shift = S.logit(two) - S.logit(np.average(two[tune]))
    flat = dict(hold("rim_share"), rim_pct=S.expit(S.logit(lg["rim_pct"]) + shift), mid_pct=S.expit(S.logit(lg["mid_pct"]) + shift))
    parts = {"full": comp(r), "shot_location": comp(flat), "turnovers_rebounds": comp(hold("tov", "oreb")),
             "fouls_free_throws": comp(hold("dfoul", "ft_pct"))}
    direct, site = rates["ppp"] * pace, np.where(games.neutral, 0., 1.)
    rh, ra = rest_columns(games)
    out = {}
    for name, c in {**parts, "components": None, "rest": parts["full"]}.items():
        m, t = [np.ones(len(games)), site, direct[:, 0] - direct[:, 1]], [np.ones(len(games)), direct.sum(1), pace[:, 0]]
        if c is not None:
            m.append(c[:, 0] - c[:, 1])
            t.append(c.sum(1))
        if name == "rest":
            m, t = m + list((rh - ra).T), t + list((rh + ra).T)
        out[name] = {"margin": np.column_stack(m), "total": np.column_stack(t)}
    return out, tune


def main(a):
    params = json.load(open(a.params))
    g, rates = C.load(a.data)
    des, tune = designs(g, rates, params, two_point(a.data))
    y = {"margin": (g.home_score - g.away_score).to_numpy(float), "total": (g.home_score + g.away_score).to_numpy(float)}
    test = g.season.isin(a.seasons).to_numpy()
    err = {}
    for name, d in des.items():
        for t, X in d.items():
            b = np.linalg.lstsq(X[tune], y[t][tune], rcond=None)[0]
            err[name, t] = np.abs(y[t] - X @ b)[test]
    out = {"status": "PAPER_0U_UNVALIDATED", "seasons": a.seasons, "n": int(test.sum()), "groups": {}}
    for (name, t), e in err.items():
        if name == "full":
            out["mae_full_" + t] = float(e.mean())
            continue
        gain = err["full", t] - e if name == "rest" else e - err["full", t]      # > 0: the group helps
        out["groups"][f"{name} {t}"] = {"mae_gain": EG.boot(gain, g.date[test])}
        print(name, t, "gain", round(float(gain.mean()), 4), np.round(out["groups"][f"{name} {t}"]["mae_gain"]["ci95"], 4).tolist())
    json.dump(out, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("data", "params", "out"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--seasons", type=int, nargs="+", required=True)
    main(p.parse_args())
