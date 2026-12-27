"""Player lines from the same simulated games: calibration on 2023-2025, and the out-of-sample read. PAPER / 0u.

python run_players.py fit   --data DIR --params params.json --out players_params.json
python run_players.py score --data DIR --params params.json --players players_params.json --seasons 2026 --rows R.parquet --out OUT.json

Eligible: listed in the box, 3 or more earlier games this season, 10 or more projected minutes, and
played (DraftKings voids a player who does not). A player's numbers use only the draws in which that
player is active; who else plays stays uncertain. Baseline: the mean of the player's last 10 games this season,
with a negative binomial whose size per market is fitted on 2023-2025.
"""
from __future__ import annotations

import argparse
import json
import math
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import pandas as pd

import calibrate as C
import evaluate_game as EG
import matchup as MU
import players as P

MARKETS = {"pts": ("POINTS",), "reb": ("REBOUNDS",), "ast": ("ASSISTS",), "fg3": ("3PM",), "pra": ("POINTS", "REBOUNDS", "ASSISTS"),
           "pr": ("POINTS", "REBOUNDS"), "pa": ("POINTS", "ASSISTS"), "ra": ("REBOUNDS", "ASSISTS")}
MIN_PRIOR, MIN_MINUTES, LAST = 3, 10, 10


def load(data, seasons, league=None):
    r = pd.read_parquet(os.path.join(data, "pbox.parquet"))
    r = r[r.season <= max(seasons)].reset_index(drop=True)
    r["pra"], r["pr"], r["pa"], r["ra"] = r.pts + r.reb + r.ast, r.pts + r.reb, r.pts + r.ast, r.reb + r.ast
    f, _ = P.features(r, **P.FEATURES, league=league or P_LEAGUE(r))
    on = r[r.played > 0]
    last = on.groupby(["season", "team_id", "athlete_id"], sort=False)[list(MARKETS)].transform(
        lambda x: x.shift(1).rolling(LAST, min_periods=1).mean())
    r[["t_" + k for k in MARKETS]] = last.reindex(r.index).to_numpy()
    keep = r.season.isin(seasons).to_numpy()
    return r[keep].reset_index(drop=True), f[keep].reset_index(drop=True)


def P_LEAGUE(r):
    t = r[r.season <= C.TUNE[1]]
    return {k: float(t[k].sum() / t.minutes.sum()) for k in P.ALLOC}


def simulate_players(games, inp, params, par, rows, feats, n, seed, chunk=64, lines=None):
    """One output row per eligible player: mean, sd, P(X < y), P(X <= y), P(over the trailing line), P(double-double)."""
    mu, act = P.expected(feats, par)
    rate = feats[["r_" + k for k in P.ALLOC]].to_numpy()
    known = (feats.n_prior >= 1).to_numpy()
    groups = {k: v for k, v in pd.Series(np.arange(len(rows))).groupby([rows.game_id.to_numpy(), rows.team_id.to_numpy()])}
    ok = ((rows.played > 0) & (feats.n_prior >= MIN_PRIOR) & (mu >= MIN_MINUTES)).to_numpy()
    y = rows[list(MARKETS)].to_numpy()
    line = np.floor(rows[["t_" + k for k in MARKETS]].to_numpy()) + .5
    out, dd = [], []
    rng = np.random.default_rng(seed)
    for a in range(0, len(games), chunk):
        res = MU.run(inp, slice(a, min(a + chunk, len(games))), params, n, seed + a)
        for g in range(res["N_OT"].shape[0]):
            game = games.iloc[a + g]
            fin = res["PTS"][g].astype(int).sum(2)
            for s, side in enumerate(("home", "away")):
                i = groups.get((game.game_id, game[side + "_id"]))
                if i is None:
                    continue
                i = i.to_numpy()[known[i.to_numpy()]]
                if len(i) < 5:
                    continue
                team = {k: res[k][g, :, s] for k in ("FG2M", "FG3M", "FTM", "OREB", "DREB")}
                x = P.allocate(team, mu[i], act[i], rate[i], fin[:, s] - fin[:, 1 - s], res["N_OT"][g], par, rng)
                for j, row in enumerate(i):
                    if not ok[row]:
                        continue
                    on = x["MIN"][j] > 0
                    if on.sum() < 50:
                        continue
                    v = np.stack([sum(x[c][j][on] for c in cols) for cols in MARKETS.values()])
                    d = (np.stack([x[c][j][on] for c in ("POINTS", "REBOUNDS", "ASSISTS")]) >= 10).sum(0) >= 2
                    out.append(np.r_[row, on.mean(), x["MIN"][j][on].mean(), d.mean(), v.mean(1), v.std(1), (v < y[row][:, None]).mean(1),
                                     (v <= y[row][:, None]).mean(1), (v > line[row][:, None]).mean(1)])
    cols = ["row", "p_active", "minutes", "p_dd"] + [f"{m}_{k}" for k in ("mean", "sd", "lt", "le", "over") for m in MARKETS]
    d = pd.DataFrame(out, columns=cols)
    i = d.row.astype(int).to_numpy()
    base = rows.iloc[i].reset_index(drop=True)
    d = d.assign(mu_min=mu[i], act_min=base.minutes, dd=((base[["pts", "reb", "ast"]] >= 10).sum(axis=1) >= 2).astype(int))
    return pd.concat([base[["game_id", "season", "date", "team_id", "athlete_id"] + list(MARKETS) + ["t_" + k for k in MARKETS]], d.drop(columns="row")], axis=1)


def nb_cdf(mean, size, upto):
    """P(X <= upto) for a negative binomial with variance mean + mean^2 / size."""
    mean, upto = np.maximum(np.asarray(mean, float), .05), np.asarray(upto, int)
    p = size / (size + mean)
    term, total = p ** size, np.zeros(len(mean))
    for k in range(int(upto.max()) + 1):
        total += np.where(k <= upto, term, 0)
        term = term * (k + size) / (k + 1) * (1 - p)
    return np.minimum(total, 1)


def nb_size(y, mean):
    """Size with the best likelihood on a grid."""
    grid = np.array([1, 1.5, 2, 3, 4, 6, 8, 12, 20, 40.])
    lg = np.vectorize(math.lgamma)
    m = np.maximum(mean, .05)
    ll = [np.mean(lg(y + r) - math.lgamma(r) + r * np.log(r / (r + m)) + y * np.log(m / (r + m))) for r in grid]
    return float(grid[int(np.argmax(ll))])


def prepare(a, seasons, sample=0, seed=1):
    params = json.load(open(a.params))
    g, rates = C.load(a.data)
    keep = g.season.isin(seasons).to_numpy().copy()
    if sample:
        i = np.random.default_rng(seed).choice(np.flatnonzero(keep), sample, replace=False)
        keep = np.zeros(len(g), bool)
        keep[i] = True
    games = g[keep].reset_index(drop=True)
    inp = MU.inputs({k: v[keep] for k, v in rates.items()}, params, params["cal"], games[["gp_home", "gp_away"]].min(axis=1).to_numpy(), games.neutral)
    return params, games, inp


def cut(rows, feats, games):
    m = rows.game_id.isin(games.game_id).to_numpy()
    return rows[m].reset_index(drop=True), feats[m].reset_index(drop=True)


def fit(a):
    seasons = range(C.TUNE[0], C.TUNE[1] + 1)
    rows, feats = load(a.data, seasons)
    par = P.fit(rows, feats)
    params, games, inp = prepare(a, seasons, sample=a.sample or 500)
    d = pd.read_parquet(os.path.join(a.data, "design.parquet"), columns=["game_id", "season", "oreb_n"])
    g, _ = C.load(a.data)
    box = rows.groupby("game_id")[["oreb", "dreb"]].sum()
    pb = d[d.season.isin(seasons)].groupby("game_id").oreb_n.sum().reindex(box.index)
    par["credit"] = {"OREB": float(min(box.oreb.sum() / pb.sum(), 1)), "DREB": 1.}
    # minutes and one-sided games, from final margins of the tuning seasons
    mar = (g.set_index("game_id").home_score - g.set_index("game_id").away_score).abs()
    m = ((rows.played > 0) & (feats.n_prior >= 3)).to_numpy()
    mu, _ = P.expected(feats[m], par)
    x = np.clip((mu - 20) / 10, -1.5, 1.5) * np.clip(mar.reindex(rows.game_id[m]).to_numpy() - 10, 0, 30)
    e = rows.min40.to_numpy()[m] - mu
    par["blowout"] = float(-(x * mu * e).sum() / ((x * mu) ** 2).sum())
    new = rows[(feats.n_prior < 1).to_numpy()]
    par["other_min"] = float(new[new.season > C.TUNE[0] - 1].groupby(["game_id", "team_id"]).minutes.sum().reindex(
        pd.MultiIndex.from_frame(rows[["game_id", "team_id"]].drop_duplicates())).fillna(0).clip(upper=60).mean())
    par.update(min_scale=1., sd_use=.2, sd_shot=.1, sd_ft=.3, sd_reb=.2, sd_ast=.2)
    rows, feats = cut(rows, feats, games)
    log = []
    for it in range(7):
        r = simulate_players(games, inp, params, par, rows, feats, 300, 40)
        v = {k: (float(((r[k] - r[k + "_mean"]) ** 2).mean()), float((r[k + "_sd"] ** 2).mean()), float((r[k + "_mean"] ** 2).mean()))
             for k in ("pts", "reb", "ast", "fg3")}
        reb = float(r.reb.sum() / r.reb_mean.sum())
        log.append({"it": it, **{k: [round(x, 3) for x in t[:2]] for k, t in v.items()},
                    "bias": {k: round(float((r[k + "_mean"] - r[k]).mean()), 3) for k in MARKETS}, "min": round(float((r.minutes - r.act_min).mean()), 2),
                    "min_rmse": round(float(((r.minutes - r.act_min) ** 2).mean() ** .5), 2), "dd": [float(r.p_dd.mean()), float(r.dd.mean())],
                    **{k: round(par[k], 3) for k in ("sd_use", "sd_shot", "sd_reb", "sd_ast")}, "dreb_credit": par["credit"]["DREB"]})
        print(json.dumps(log[-1]), flush=True)
        if it == 6:
            break
        step = lambda s, k, c=1.: float(np.sqrt(np.clip(s ** 2 + c * (v[k][0] - v[k][1]) / v[k][2], 0, .5)))
        par["sd_use"], par["sd_reb"], par["sd_ast"] = step(par["sd_use"], "pts"), step(par["sd_reb"], "reb"), step(par["sd_ast"], "ast")
        par["sd_shot"] = step(par["sd_shot"], "fg3")
        par["credit"]["DREB"] = float(np.clip(par["credit"]["DREB"] * (1 + 1.3 * (reb - 1)), .5, 1))
    t = r[["t_" + k for k in MARKETS]]
    par["trailing_nb"] = {k: nb_size(r[k].to_numpy(), t["t_" + k].to_numpy()) for k in MARKETS}
    par["_note"] = "PAPER / 0u. Fitted on seasons 2022-2025 only (run_players.py fit)."
    par["fit_log"] = log
    json.dump(par, open(a.out, "w"), indent=0)


def read(r, par):
    """SIM against the trailing-mean baseline, clustered by date."""
    out = {"n": len(r), "games": int(r.game_id.nunique()), "minutes_mae": float((r.minutes - r.act_min).abs().mean()),
           "dd": {"pred": float(r.p_dd.mean()), "rate": float(r.dd.mean())}}
    ll = lambda p, w: -np.log(np.where(w, np.clip(p, 1e-3, 1 - 1e-3), 1 - np.clip(p, 1e-3, 1 - 1e-3)))
    for k in MARKETS:
        y, line = r[k].to_numpy(), np.floor(r["t_" + k].to_numpy())
        won, base = y > line, 1 - nb_cdf(r["t_" + k], par["trailing_nb"][k], line)
        pit = (r[k + "_lt"] + r[k + "_le"]) / 2
        out[k] = {"mae": float((r[k + "_mean"] - y).abs().mean()), "mae_trailing": float((r["t_" + k] - y).abs().mean()),
                  "bias": float((r[k + "_mean"] - y).mean()), "over_pred": float(r[k + "_over"].mean()), "over_rate": float(won.mean()),
                  "cover50": float(pit.between(.25, .75).mean()), "cover80": float(pit.between(.1, .9).mean()),
                  "mae_diff": EG.boot((r[k + "_mean"] - y).abs() - (r["t_" + k] - y).abs(), r.date, 1000),
                  "log_loss": float(ll(r[k + "_over"], won).mean()), "log_loss_trailing": float(ll(base, won).mean()),
                  "log_loss_diff": EG.boot(ll(r[k + "_over"], won) - ll(base, won), r.date, 1000)}
    c = float(r.dd.mean())
    out["dd"] |= {"log_loss": float(ll(r.p_dd, r.dd == 1).mean()), "log_loss_constant_in_hindsight": float(ll(np.full(len(r), c), r.dd == 1).mean())}
    return out


def score(a):
    par = json.load(open(a.players))
    params, games, inp = prepare(a, a.seasons, sample=a.sample)
    rows, feats = load(a.data, a.seasons, league=par["league"])
    rows, feats = cut(rows, feats, games)
    r = simulate_players(games, inp, params, par, rows, feats, a.draws, 70)
    if a.rows:
        r.to_parquet(a.rows)
    out = {"status": "PAPER_0U_UNVALIDATED", "seasons": a.seasons, "draws": a.draws, **read(r, par)}
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
    print(out["n"], out["games"], "minutes mae", round(out["minutes_mae"], 3), out["dd"])
    for k in MARKETS:
        v = out[k]
        print(k, {x: round(v[x], 3) for x in v if not isinstance(v[x], dict)}, "mae", np.round(v["mae_diff"]["ci95"], 3).tolist(), "ll", np.round(v["log_loss_diff"]["ci95"], 4).tolist())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("fit", "score"))
    for k in ("data", "params", "players", "rows", "out"):
        p.add_argument("--" + k)
    p.add_argument("--seasons", type=int, nargs="+")
    p.add_argument("--draws", type=int, default=1000)
    p.add_argument("--sample", type=int, default=0)
    a = p.parse_args()
    fit(a) if a.what == "fit" else score(a)
