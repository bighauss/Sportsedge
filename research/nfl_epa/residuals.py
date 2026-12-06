"""R1: do EPA components explain the closing line's errors? Rules fixed here before running.

y = result - spread_line (home margin minus nflverse closing home-favoured spread; NFLVERSE_NOT_DRAFTKINGS).
Features at each game (point in time, E1 frozen lam/w_prev): x_all = net-rating diff (E1), x_pass and x_rush =
the same rating fitted on pass-only and rush-only plays, x_dev = E1 margin - spread_line.
Fit OLS y ~ 1 + feature on TRAIN 2018-22 (weeks >= 3), one feature at a time (k = 4, alpha = 0.05/4),
then on DEV 2023-25 report out-of-sample R^2 and the slope's game-clustered bootstrap CI (2,000 reps, seed 20261206).
Same for totals: y_t = total - total_line vs x_t (E1 total - total_line). A positive OOS R^2 with CI excluding 0 on DEV
would only mean "worth a forward test"; it is not an edge. PAPER / 0u.
"""
import json
import sys

import numpy as np
import pandas as pd

import epa_ratings as E


def feats(games, tg_all, tg_pass, tg_rush, P, seasons):
    out = []
    for season in seasons:
        gs = games[(games.season == season) & (games.week >= 3) & games.spread_line.notna() & games.total_line.notna()]
        for date, day in gs.groupby("gameday"):
            R = {k: E.fit_ratings(t, season, date, P["lam"], P["w_prev"]) for k, t in
                 (("all", tg_all), ("pass", tg_pass), ("rush", tg_rush))}
            for g in day.itertuples():
                row = dict(season=season, game_id=g.game_id, y=g.result - g.spread_line, yt=g.total - g.total_line)
                for k, (O, D, _) in R.items():
                    row["x_" + k] = (O.get(g.home_team, 0) - D.get(g.home_team, 0)) - (O.get(g.away_team, 0) - D.get(g.away_team, 0))
                    if k == "all":
                        xt = O.get(g.home_team, 0) + D.get(g.away_team, 0) + O.get(g.away_team, 0) + D.get(g.home_team, 0)
                neutral = g.location == "Neutral"
                row["x_dev"] = P["hfa"] * (not neutral) + P["b"] * row["x_all"] - g.spread_line
                row["x_tdev"] = P["a"] + P["c"] * xt - g.total_line
                out.append(row)
    return pd.DataFrame(out)


def tg_split(paths, kind):
    cols = ["game_id", "season", "game_date", "posteam", "defteam", "epa", "play_type"]
    d = pd.concat([pd.read_parquet(p, columns=cols) for p in paths], ignore_index=True)
    d = d[(d.play_type == kind) & d.epa.notna() & d.posteam.notna()]
    tg = d.groupby(["game_id", "season", "game_date", "posteam", "defteam"], as_index=False).agg(
        epa=("epa", "mean"), n=("epa", "size"))
    tg["season"] = tg.season.astype(int)
    return tg


def main(pbp, games_path, params, out):
    P = json.load(open(params))
    games = E.load_games(games_path); games = games[games.result.notna()]
    tga, tgp, tgr = E.load_pbp(pbp), tg_split(pbp, "pass"), tg_split(pbp, "run")
    tr = feats(games, tga, tgp, tgr, P, E.TRAIN)
    dv = feats(games, tga, tgp, tgr, P, E.DEV)
    res = {}
    for yname, xs in (("y", ["x_all", "x_pass", "x_rush", "x_dev"]), ("yt", ["x_tdev"])):
        for x in xs:
            A = np.c_[np.ones(len(tr)), tr[x]]
            b, *_ = np.linalg.lstsq(A, tr[yname], rcond=None)
            pred = b[0] + b[1] * dv[x]
            ss = float(np.sum((dv[yname] - pred) ** 2)); ss0 = float(np.sum((dv[yname] - dv[yname].mean()) ** 2))
            ssz = float(np.sum(dv[yname] ** 2))  # vs predicting zero residual (market is right)
            rng = np.random.default_rng(20261206); idx = np.arange(len(dv)); slopes = []
            for _ in range(2000):
                s = rng.choice(idx, len(idx))
                Ab = np.c_[np.ones(len(s)), dv[x].to_numpy()[s]]
                slopes.append(np.linalg.lstsq(Ab, dv[yname].to_numpy()[s], rcond=None)[0][1])
            lo, hi = np.percentile(slopes, [100 * 0.0125 / 2 * 2 / 2, 100 - 100 * 0.0125 / 2 * 2 / 2])
            res[f"{yname}~{x}"] = dict(train_slope=round(float(b[1]), 4), dev_oos_r2_vs_zero=round(1 - ss / ssz, 4),
                                       dev_oos_r2_vs_mean=round(1 - ss / ss0, 4),
                                       dev_slope_ci_98_75=[round(float(lo), 4), round(float(hi), 4)])
    doc = dict(status="R1_DESCRIPTIVE_NFLVERSE_LINES_NOT_DRAFTKINGS", n_train=len(tr), n_dev=len(dv), alpha=0.0125,
               results=res, note="Games are one row each, so the plain bootstrap is game-clustered.")
    json.dump(doc, open(out, "w"), indent=1)
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main(sys.argv[1].split(","), sys.argv[2], sys.argv[3], sys.argv[4])
