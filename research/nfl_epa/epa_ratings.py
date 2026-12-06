"""E1: opponent-adjusted EPA/play team ratings (free DVOA-style stand-in), nflverse play-by-play only.

Point in time: a game played on date D is predicted only from plays in games dated strictly before D.
Ratings: weighted ridge on per-team-game mean EPA/play (pass + run plays):
    off_epa(t vs o) = mu + O_t + D_o,   D_o = EPA/play allowed by o above average (lower = better defense).
Prior-season games enter with weight W_PREV; the current season with weight 1.
Game model (OLS fitted on TRAIN only, walk-forward weeks >= 3):
    margin = HFA + b * (net_home - net_away),  net_t = O_t - D_t
    total  = a + c * (O_home + D_away + O_away + D_home)
PAPER / 0u. Research only; not a play generator. See PREREG_nfl_epa.md.
"""
import argparse
import json
import math
import sys

import numpy as np
import pandas as pd

TRAIN = range(2018, 2023)
DEV = range(2023, 2026)
GRID_LAM = (5.0, 10.0, 20.0, 40.0)
GRID_WPREV = (0.0, 0.25, 0.5)


def load_pbp(paths):
    cols = ["game_id", "season", "season_type", "week", "game_date", "posteam", "defteam", "epa", "play_type"]
    d = pd.concat([pd.read_parquet(p, columns=cols) for p in paths], ignore_index=True)
    d = d[d.play_type.isin(["pass", "run"]) & d.epa.notna() & d.posteam.notna()]
    tg = d.groupby(["game_id", "season", "game_date", "posteam", "defteam"], as_index=False).agg(
        epa=("epa", "mean"), n=("epa", "size"))
    tg["season"] = tg.season.astype(int)
    return tg


def fit_ratings(tg, season, before_date, lam, w_prev):
    """tg rows from `season` (weight 1) and `season-1` (weight w_prev) with game_date < before_date."""
    cur = tg[(tg.season == season) & (tg.game_date < before_date)]
    rows = [cur.assign(w=1.0)]
    if w_prev > 0:
        rows.append(tg[tg.season == season - 1].assign(w=w_prev))
    x = pd.concat(rows, ignore_index=True)
    if x.empty:
        return {}, {}, 0.0
    teams = sorted(set(x.posteam) | set(x.defteam))
    ix = {t: i for i, t in enumerate(teams)}
    k = len(teams)
    w = (x.w * x.n).to_numpy(float)
    mu = float(np.sum(w * x.epa) / np.sum(w))
    A = np.zeros((len(x), 2 * k))
    A[np.arange(len(x)), [ix[t] for t in x.posteam]] = 1.0
    A[np.arange(len(x)), [k + ix[t] for t in x.defteam]] = 1.0
    y = x.epa.to_numpy(float) - mu
    Aw = A * w[:, None]
    # lam is in units of plays (prior strength ~ lam plays at average)
    beta = np.linalg.solve(A.T @ Aw + lam * 60 * np.eye(2 * k), Aw.T @ y)
    return {t: beta[ix[t]] for t in teams}, {t: beta[k + ix[t]] for t in teams}, mu


def features(games, tg, lam, w_prev, seasons, min_week=3):
    out = []
    for season in seasons:
        gs = games[(games.season == season) & (games.week >= min_week)]
        for date, day in gs.groupby("gameday"):
            O, D, _ = fit_ratings(tg, season, date, lam, w_prev)
            for g in day.itertuples():
                oh, oa = O.get(g.home_team, 0.0), O.get(g.away_team, 0.0)
                dh, da = D.get(g.home_team, 0.0), D.get(g.away_team, 0.0)
                out.append(dict(game_id=g.game_id, season=season, week=g.week, neutral=g.location == "Neutral",
                                xm=(oh - dh) - (oa - da), xt=oh + da + oa + dh,
                                result=g.result, total=g.total, spread_line=g.spread_line, total_line=g.total_line))
    return pd.DataFrame(out)


def ols(F):
    hfa_col = (~F.neutral).astype(float)
    Xm = np.c_[hfa_col, F.xm]
    bm, *_ = np.linalg.lstsq(Xm, F.result.to_numpy(float), rcond=None)
    Xt = np.c_[np.ones(len(F)), F.xt]
    bt, *_ = np.linalg.lstsq(Xt, F.total.to_numpy(float), rcond=None)
    return bm, bt


def predict(F, P):
    m = P["hfa"] * (~F.neutral).astype(float) + P["b"] * F.xm
    t = P["a"] + P["c"] * F.xt
    return m.to_numpy(), t.to_numpy()


def load_games(path):
    g = pd.read_csv(path)
    g = g[g.game_type == "REG"].copy()
    g["season"] = g.season.astype(int)
    return g


def cmd_fit(a):
    tg = load_pbp(a.pbp)
    games = load_games(a.games)
    played = games[games.result.notna()]
    best = None
    for lam in GRID_LAM:
        for wp in GRID_WPREV:
            F = features(played, tg, lam, wp, TRAIN)
            bm, bt = ols(F)
            P = dict(hfa=bm[0], b=bm[1], a=bt[0], c=bt[1])
            m, _ = predict(F, P)
            mse = float(np.mean((F.result - m) ** 2))
            print(f"lam={lam} w_prev={wp} n={len(F)} margin_rmse={math.sqrt(mse):.3f}", file=sys.stderr)
            if best is None or mse < best[0]:
                best = (mse, lam, wp, P, F)
    mse, lam, wp, P, F = best
    m, t = predict(F, P)
    params = dict(model="E1_opp_adj_epa", lam=lam, w_prev=wp, train_seasons=[min(TRAIN), max(TRAIN)],
                  hfa=round(float(P["hfa"]), 4), b=round(float(P["b"]), 4), a=round(float(P["a"]), 4),
                  c=round(float(P["c"]), 4),
                  sd_margin=round(float(np.sqrt(np.mean((F.result - m) ** 2))), 3),
                  sd_total=round(float(np.sqrt(np.mean((F.total - t) ** 2))), 3), n_train=len(F),
                  grid=dict(lam=list(GRID_LAM), w_prev=list(GRID_WPREV)))
    json.dump(params, open(a.out, "w"), indent=1)
    print(json.dumps(params))


def cmd_dev(a):
    """DEV 2023-25: E1 vs L1 GAME ridge vs nflverse closing line (NFLVERSE_NOT_DRAFTKINGS). Descriptive."""
    P = json.load(open(a.params))
    tg = load_pbp(a.pbp)
    games = load_games(a.games)
    played = games[games.result.notna()]
    F = features(played, tg, P["lam"], P["w_prev"], DEV)
    F = F[F.spread_line.notna() & F.total_line.notna()].reset_index(drop=True)
    m, t = predict(F, P)
    rm = lambda e: round(float(np.sqrt(np.mean(np.square(e)))), 3)
    res = {}
    if a.l1_params:
        sys.path.insert(0, a.l1_dir)
        import leans as L  # read-only use of the frozen L1 game model
        G = json.load(open(a.l1_params))["game"]
        lg = L.load_games(a.games)
        cache, l1m, l1t = {}, [], []
        for r in F.itertuples():
            key = (r.season, r.week)
            if key not in cache:
                cache[key] = L.ridge_ratings(lg, r.season, r.week, G["lam"])
            g = games[games.game_id == r.game_id].iloc[0]
            mm, hp, ap = L.game_pred(cache[key], g.home_team, g.away_team, g.location == "Neutral")
            l1m.append(mm); l1t.append(hp + ap)
        res["l1_margin_rmse"] = rm(F.result - np.array(l1m))
        res["l1_total_rmse"] = rm(F.total - np.array(l1t))
    y, line = F.result.to_numpy(float), F.spread_line.to_numpy(float)
    push = y == line
    side = np.sign(m - line)
    ats = (np.sign(y - line) == side)[~push & (side != 0)]
    tot = F.total.to_numpy(float); tl = F.total_line.to_numpy(float)
    tside = np.sign(t - tl); tpush = tot == tl
    ou = (np.sign(tot - tl) == tside)[~tpush & (tside != 0)]
    big = np.abs(m - line) >= 3
    ats_big = (np.sign(y - line) == side)[~push & big]
    out = dict(status="DEV_DESCRIPTIVE_NFLVERSE_LINES_NOT_DRAFTKINGS", n_games=len(F),
               e1_margin_rmse=rm(y - m), line_margin_rmse=rm(y - line),
               e1_total_rmse=rm(tot - t), line_total_rmse=rm(tot - tl), **res,
               e1_ats_hit=round(float(ats.mean()), 4), e1_ats_n=int(ats.size),
               e1_ats_hit_disagree_ge3=round(float(ats_big.mean()), 4) if ats_big.size else None,
               e1_ats_n_disagree_ge3=int(ats_big.size),
               e1_ou_hit=round(float(ou.mean()), 4), e1_ou_n=int(ou.size),
               note="Lean-side hit rates vs closing line are descriptive; ~52.4% is the -110 break-even.")
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


def cmd_predict(a):
    """Forward predictions for one (season, week): plays strictly before each game's date. No prices."""
    P = json.load(open(a.params))
    tg = load_pbp(a.pbp)
    games = load_games(a.games)
    gs = games[(games.season == a.season) & (games.week == a.week)]
    out = []
    for date, day in gs.groupby("gameday"):
        O, D, _ = fit_ratings(tg, a.season, date, P["lam"], P["w_prev"])
        n_cur = int(((tg.season == a.season) & (tg.game_date < date)).sum())
        for g in day.itertuples():
            oh, oa = O.get(g.home_team, 0.0), O.get(g.away_team, 0.0)
            dh, da = D.get(g.home_team, 0.0), D.get(g.away_team, 0.0)
            F = pd.DataFrame([dict(neutral=g.location == "Neutral", xm=(oh - dh) - (oa - da), xt=oh + da + oa + dh)])
            m, t = predict(F, P)
            out.append(dict(game_id=g.game_id, gameday=date, gametime_et=g.gametime, home=g.home_team,
                            away=g.away_team, e1_home_margin=round(float(m[0]), 2), e1_total=round(float(t[0]), 2),
                            sd_margin=P["sd_margin"], sd_total=P["sd_total"], team_games_used=n_cur,
                            pbp_plays_cutoff=f"game_date < {date}"))
    doc = dict(model="E1_opp_adj_epa", status="FORWARD_PREDICTION_NO_PRICES_PAPER_0U", season=a.season,
               week=a.week, as_of_utc=a.as_of, params_sha256=a.params_sha, pbp_sha256=a.pbp_sha, games=out,
               note="Leans only after joining a pre-kickoff DK capture; never a play.")
    json.dump(doc, open(a.out, "w"), indent=1)
    print(json.dumps(doc, indent=1))


def main(argv=None):
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    f = s.add_parser("fit"); f.add_argument("--pbp", nargs="+", required=True); f.add_argument("--games", required=True)
    f.add_argument("--out", required=True)
    d = s.add_parser("dev"); d.add_argument("--pbp", nargs="+", required=True); d.add_argument("--games", required=True)
    d.add_argument("--params", required=True); d.add_argument("--out", required=True)
    d.add_argument("--l1-params"); d.add_argument("--l1-dir")
    r = s.add_parser("predict"); r.add_argument("--pbp", nargs="+", required=True)
    r.add_argument("--games", required=True); r.add_argument("--params", required=True)
    r.add_argument("--season", type=int, required=True); r.add_argument("--week", type=int, required=True)
    r.add_argument("--as-of", required=True); r.add_argument("--params-sha", required=True)
    r.add_argument("--pbp-sha", required=True); r.add_argument("--out", required=True)
    a = p.parse_args(argv)
    {"fit": cmd_fit, "dev": cmd_dev, "predict": cmd_predict}[a.cmd](a)


if __name__ == "__main__":
    main()
