"""Player minutes, usage and joint box-score allocation for the CBB simulator. PAPER / 0u, research only.

Every player number is a share of the simulated team number, so players plus OTHER always sum to the
team in every draw. Made twos, threes and free throws, offensive and defensive rebounds and assists are
handed out by drawn minutes x per-minute rate, with a per-draw usage factor. Point in time: features for
a game use that player's and team's earlier games only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BOX = {"field_goals_made": "fgm", "three_point_field_goals_made": "fg3", "free_throws_made": "ftm",
       "offensive_rebounds": "oreb", "defensive_rebounds": "dreb", "assists": "ast", "points": "pts",
       "rebounds": "reb"}
ALLOC = ("fg2", "fg3", "ftm", "oreb", "dreb", "ast")


def box_rows(box, games):
    """Player-games (rows with listed players, 0 minutes = did not play), oldest first."""
    b = box[box.game_id.isin(games.game_id)].rename(columns=BOX)
    g = games.set_index("game_id")
    out = b[["game_id", "season", "athlete_id", "athlete_display_name", "team_id", "starter", "minutes"] + list(BOX.values())].copy()
    out["date"] = g.date.reindex(out.game_id).to_numpy()
    out["n_ot"] = g.n_ot.reindex(out.game_id).to_numpy()
    out[["minutes"] + list(BOX.values())] = out[["minutes"] + list(BOX.values())].fillna(0.)
    out["fg2"] = out.fgm - out.fg3
    out["played"] = (out.minutes > 0).astype(float)
    out["min40"] = out.minutes * 40 / (40 + 5 * out.n_ot)
    out = out.drop_duplicates(["game_id", "athlete_id"])
    return out.sort_values(["date", "game_id", "team_id", "athlete_id"], kind="stable").reset_index(drop=True)


def _ew(rows, key, cols, decay, mask=None):
    """Exponentially weighted sums of `cols` over a key's EARLIER rows (and the weight sum as last column)."""
    code = pd.factorize(pd.MultiIndex.from_frame(rows[key]))[0]
    x = np.c_[rows[cols].to_numpy(float), np.ones(len(rows))]
    if mask is not None:
        x = x * np.asarray(mask, float)[:, None]
    step = np.ones(len(rows)) if mask is None else np.asarray(mask, float)
    state = np.zeros((code.max() + 1, x.shape[1]))
    out = np.zeros_like(x)
    order = pd.Series(np.arange(len(rows))).groupby(code).cumcount().to_numpy()
    for k in range(order.max() + 1):                    # k-th row of every key at once
        i = np.flatnonzero(order == k)
        c = code[i]
        out[i] = state[c]
        state[c] = state[c] * np.where(step[i, None] > 0, decay, 1.) + x[i]
    return out


# Chosen on seasons 2023-2025 by squared error of minutes and Poisson deviance of each stat.
FEATURES = dict(lam_min=.85, lam_fast=.5, lam_rate=.98, lam_play=.6, pm_last=150.,
                pm={"fg2": 50., "fg3": 50., "ftm": 100., "oreb": 100., "dreb": 100., "ast": 100.})


def features(rows, *, lam_min, lam_fast, lam_rate, lam_play, pm, pm_last, league=None):
    """Pregame features per player-game. `league`: per-minute rates used as the last-resort prior."""
    key = ["season", "team_id", "athlete_id"]
    r = rows.reset_index(drop=True)
    f = r[["game_id", "season", "date", "team_id", "athlete_id"]].copy()
    on = r.played.to_numpy()
    s = _ew(r, key, ["min40"], lam_min, on)
    q = _ew(r, key, ["min40", "starter"], lam_fast, on)
    f["n_prior"] = _ew(r, key, [], 1., on)[:, 0]
    f["min_slow"] = s[:, 0] / np.maximum(s[:, 1], 1e-9)
    f["min_fast"] = q[:, 0] / np.maximum(q[:, 2], 1e-9)
    f["start_rate"] = q[:, 1] / np.maximum(q[:, 2], 1e-9)
    a = _ew(r, key, ["played"], lam_play)
    f["p_play"] = a[:, 0] / np.maximum(a[:, 1], 1e-9)
    if league is None:
        league = {k: float(r[k].sum() / r.minutes.sum()) for k in ALLOC}
    # last season's per-minute rates, shrunk to the league, are the prior for this season's
    tot = r.groupby(["athlete_id", "season"])[list(ALLOC) + ["minutes"]].sum()
    prev = tot.reindex(pd.MultiIndex.from_arrays([r.athlete_id, r.season - 1])).fillna(0.).to_numpy()
    e = _ew(r, key, list(ALLOC) + ["minutes"], lam_rate, on)
    for j, k in enumerate(ALLOC):
        prior = (prev[:, j] + pm_last * league[k]) / (prev[:, -1] + pm_last)
        f["r_" + k] = (e[:, j] + pm[k] * prior) / (e[:, len(ALLOC)] + pm[k])
    f["min_last_season"] = prev[:, -1] / 30.
    return f, league


XMIN = ["min_slow", "min_fast", "start_rate", "p_play"]


def fit(rows, f):
    """Minutes regression, P(active) table, blowout effect and league rates from the rows given (played, n_prior >= 1)."""
    m = ((rows.played > 0) & (f.n_prior >= 1)).to_numpy()
    X = np.c_[np.ones(m.sum()), f.loc[m, XMIN]]
    y = rows.min40.to_numpy()[m]
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    mu = np.maximum(X @ b, 1.)
    edges = [0, 5, 10, 15, 20, 25, 30, 41]
    cut = np.searchsorted(edges, mu, side="right") - 1
    sd = [float(np.sqrt(((y - mu)[cut == i] ** 2).mean()) / mu[cut == i].mean()) for i in range(len(edges) - 1)]
    has = (f.n_prior >= 1).to_numpy()
    q = np.clip((f.p_play.to_numpy()[has] * 10).astype(int), 0, 10)
    act = rows.played.to_numpy()[has]
    return {"min_b": b.tolist(), "cv_edges": edges, "cv": sd, "p_active": [float(act[q == i].mean()) for i in range(11)],
            "league": {k: float(rows[k].sum() / rows.minutes.sum()) for k in ALLOC}}


def expected(f, par):
    """Mean minutes if active, and P(active)."""
    mu = np.maximum(np.c_[np.ones(len(f)), f[XMIN]] @ np.asarray(par["min_b"]), 1.)
    q = np.clip((f.p_play.to_numpy() * 10).astype(int), 0, 10)
    return np.minimum(mu, 38.5), np.asarray(par["p_active"])[q]


def minutes_draws(mu, p_active, margin, n_ot, par, rng):
    """(players + 1, n) minutes; the last row is OTHER. Every column sums to 200 + 25 per overtime.

    margin: the simulated final margin of this game: starters lose time in one-sided draws.
    """
    P, n = len(mu), len(margin)
    cv = np.interp(mu, np.asarray(par["cv_edges"][:-1]) + 2.5, par["cv"]) * par["min_scale"]
    s = np.sqrt(np.log1p(cv ** 2))[:, None]
    raw = mu[:, None] * np.exp(s * rng.standard_normal((P, n)) - s ** 2 / 2)
    blow = np.maximum(np.abs(margin) - 10, 0)[None]
    raw = np.maximum(raw * (1 - par["blowout"] * np.clip((mu[:, None] - 20) / 10, -1.5, 1.5) * np.minimum(blow, 30)), .2)
    raw = raw * (rng.random((P, n)) < p_active[:, None])
    raw = np.r_[raw, np.full((1, n), par["other_min"])]
    for _ in range(4):                                         # fill 200 minutes, nobody above 40
        full = raw >= 40
        rest = np.where(full, 0, raw).sum(0)
        raw = np.where(full, 40, raw * np.where(rest > 0, (200 - 40 * full.sum(0)) / np.maximum(rest, 1e-9), 1))
        raw = np.minimum(raw, 40)
    raw[-1] += 200 - raw.sum(0)
    return np.maximum(raw, 0) * (1 + n_ot / 8)[None]


def split(count, w, rng):
    """Hand out `count` (n,) over rows of w (P, n) in proportion to w: one multinomial per draw."""
    left, rest = count.astype(np.int64).copy(), w.sum(0)
    out = np.zeros(w.shape, np.int64)
    for i in range(len(w) - 1):
        p = np.clip(np.where(rest > 0, w[i] / np.maximum(rest, 1e-12), 0), 0, 1)
        out[i] = rng.binomial(left, p)
        left -= out[i]
        rest = rest - w[i]
    out[-1] = left
    return out


def allocate(team, mu, p_active, rates, margin, n_ot, par, rng):
    """One team's joint player lines. team: {FG2M, FG3M, FTM, OREB, DREB: (n,)}; rates: (players, 6) per minute.

    Returns {stat: (players + 1, n)}; the last row is OTHER, so every column sums to the team count
    (for rebounds, to the team count less dead-ball team rebounds).
    """
    P, n = len(mu), len(margin)
    mins = minutes_draws(mu, p_active, margin, n_ot, par, rng)
    lg = np.array([par["league"][k] for k in ALLOC])
    r = np.r_[rates, lg[None]]
    z = lambda name: np.exp(par[name] * rng.standard_normal((P + 1, n)) - par[name] ** 2 / 2)
    use, reb = z("sd_use"), z("sd_reb")
    w = {"fg2": use * z("sd_shot"), "fg3": use * z("sd_shot"), "ftm": use * z("sd_ft"), "oreb": reb, "dreb": reb, "ast": z("sd_ast")}
    # team assists: a share of made field goals set by who is on the floor
    fgm = team["FG2M"] + team["FG3M"]
    per40 = (mins * r[:, [5]]).sum(0) * 200 / np.maximum(mins.sum(0), 1)
    made = (mins * (r[:, [0]] + r[:, [1]])).sum(0) * 200 / np.maximum(mins.sum(0), 1)
    pa = np.clip(per40 / np.maximum(made, 1e-9), .25, .85)
    ast = rng.binomial(fgm.astype(np.int64), pa)
    out = {"MIN": mins}
    # part of the play-by-play's rebounds are dead-ball team rebounds that no player gets
    orb, drb = (rng.binomial(team[k].astype(np.int64), par["credit"][k]) for k in ("OREB", "DREB"))
    for j, (k, total) in enumerate(zip(ALLOC, (team["FG2M"], team["FG3M"], team["FTM"], orb, drb, ast))):
        out[k] = split(total, mins * r[:, [j]] * w[k], rng)
    out["POINTS"] = 2 * out["fg2"] + 3 * out["fg3"] + out["ftm"]
    out["REBOUNDS"], out["ASSISTS"], out["3PM"] = out["oreb"] + out["dreb"], out["ast"], out["fg3"]
    return out


def add_to_joint(jd, side, ids, lines):
    """Player columns on the shared contract: provider ids, plus OTHER_HOME or OTHER_AWAY."""
    for i, pid in enumerate([str(x) for x in ids] + ["OTHER_" + side]):
        for k in ("POINTS", "REBOUNDS", "ASSISTS", "3PM"):
            jd.add(pid, k, lines[k][i])
    jd.reconcile((side, "POINTS"), [(str(x), "POINTS") for x in list(ids) + ["OTHER_" + side]])
    return jd
