"""Point-in-time opponent-adjusted team rates for the CBB possession simulator. PAPER / 0u, research only.

One ridge per rate: y = level + offense_i + defense_j + edge * site, weighted by opportunities, where
site is +1/2 for the home offense, -1/2 for the visiting offense and 0 on a neutral floor. A team's prior
is its last-season rating times `rho`; older games in the season fade with `half_life` days. Every
prediction for a date uses only games on earlier dates. Teams with fewer than 10 scheduled games in a
season (non-Division I opponents) share one id.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

NON_D1 = 0
MIN_GAMES = 10


def games_table(schedule, poss, halves):
    """Finished games with possession data: date, tip, teams (pooled non-D1), site, period scores."""
    s = schedule[schedule.status_type_name == "STATUS_FINAL"].copy()
    cnt = pd.concat([schedule.home_id, schedule.away_id]).value_counts()
    d1 = set(cnt[cnt >= MIN_GAMES].index)
    s = s[s.game_id.isin(poss.game_id.unique())]

    g = pd.DataFrame({
        "game_id": s.game_id, "season": s.season, "date": pd.to_datetime(s.game_date), "tip_utc": s.start_date,
        "home_id": s.home_id, "away_id": s.away_id, "neutral": s.neutral_site.astype(bool),
        "home_score": s.home_score.astype(int), "away_score": s.away_score.astype(int),
        "home_name": s.home_location, "away_name": s.away_location})
    g["n_ot"] = np.maximum(poss.groupby("game_id").period.max().reindex(g.game_id).to_numpy() - 2, 0)
    g = g.merge(halves, on="game_id", how="left")
    for side in ("home", "away"):
        g[side] = np.where(g[side + "_id"].isin(d1), g[side + "_id"], NON_D1)
    g = g[(g.home != NON_D1) | (g.away != NON_D1)]
    return g.sort_values(["date", "game_id"]).reset_index(drop=True)


# rate -> (numerator, denominator) computed from regulation possessions of one offense
RATES = ("ppp", "tov", "rim_share", "three_share", "rim_pct", "mid_pct", "three_pct", "oreb", "dfoul", "ft_pct")


def rate_rows(poss):
    """One row per game x offense: numerators and denominators of every rate, regulation only.

    Defensive fouls come from possessions that start with 4:00 or more left in the second half, so
    deliberate late fouls do not count as a team trait.
    """
    p = poss[poss.period <= 2].copy()
    p["one"] = 1
    p["late"] = (p.period == 2) & (p.start < 240)
    p["df_n"] = p.dfoul.where(~p.late, 0)
    p["df_d"] = (1 + p.oreb).where(~p.late, 0)
    a = p.groupby(["game_id", "off", "def"], sort=False)[
        ["one", "pts", "rim_a", "rim_m", "mid_a", "mid_m", "three_a", "three_m", "ft_a", "ft_m", "tov", "oreb",
         "df_n", "df_d"]].sum().reset_index()
    fga = a.rim_a + a.mid_a + a.three_a
    miss = fga - a.rim_m - a.mid_m - a.three_m + .45 * (a.ft_a - a.ft_m)
    out = a[["game_id", "off", "def"]].copy()
    out["poss"] = a.one
    pairs = {"ppp": (a.pts, a.one), "tov": (a.tov, a.one + a.oreb), "rim_share": (a.rim_a, fga),
             "three_share": (a.three_a, fga), "rim_pct": (a.rim_m, a.rim_a), "mid_pct": (a.mid_m, a.mid_a),
             "three_pct": (a.three_m, a.three_a), "oreb": (a.oreb, miss), "dfoul": (a.df_n, a.df_d),
             "ft_pct": (a.ft_m, a.ft_a)}
    for k, (n, d) in pairs.items():
        out[k + "_n"], out[k + "_d"] = n.astype(float), d.astype(float)
    return out


@dataclass(frozen=True)
class Ridge:
    """lam_*: penalty in units of the row weight; rho: share of last season's rating kept."""
    lam_off: float
    lam_def: float
    rho: float = .5
    half_life: float = 1e9
    lam_level: float = 200.
    lam_edge: float = 2000.


def walk(rows, value, weight, ridge, start=None, every=1):
    """Point-in-time predictions for `rows` (season, date, off, def, site) with columns value, weight.

    Returns (pred, final) with pred aligned to rows and final = {season: state after its last game}.
    `start` is a first prior state {"level", "edge", "off": {id: x}, "def": {id: x}}. Without it the first
    season starts from its own average, so that season is a warm-up and must not be scored.
    With lam_def = inf the defense term is held at zero (free throws). `every` > 1 refits only every
    so many days (tuning speed); predictions still use earlier dates only.
    """
    pred = np.full(len(rows), np.nan)
    state, finals = start, {}
    y_all, w_all = rows[value].to_numpy(float), rows[weight].to_numpy(float)
    y_all = np.where(w_all > 0, y_all, 0.)
    for season, idx in rows.groupby("season", sort=True).indices.items():
        sub = rows.iloc[idx]
        teams = np.unique(np.r_[sub.off.to_numpy(), sub["def"].to_numpy()])
        k = len(teams)
        o, d = np.searchsorted(teams, sub.off), np.searchsorted(teams, sub["def"]) + k
        site, y, w = sub.site.to_numpy(float), y_all[idx], w_all[idx]
        if state is None:
            state = {"level": float(np.average(y, weights=w)), "edge": 0., "off": {}, "def": {}}
        b0 = np.r_[[ridge.rho * state["off"].get(t, 0.) for t in teams],
                   [ridge.rho * state["def"].get(t, 0.) for t in teams], state["level"], state["edge"]]
        pen = np.r_[np.full(k, ridge.lam_off), np.full(k, min(ridge.lam_def, 1e12)), ridge.lam_level, ridge.lam_edge]
        if ridge.lam_def == np.inf:
            b0[k:2 * k] = 0.
        A, r = np.zeros((2 * k + 2, 2 * k + 2)), np.zeros(2 * k + 2)
        day = sub.date.to_numpy()
        beta, prev, solved = b0, None, None
        for t in np.unique(day):
            now = np.flatnonzero(day == t)
            if prev is not None:
                fade = .5 ** ((t - prev) / np.timedelta64(1, "D") / ridge.half_life)
                A *= fade
                r *= fade
            if prev is not None and (solved is None or (t - solved) / np.timedelta64(1, "D") >= every):
                M = A + np.diag(pen)
                solved = t
                beta = b0 + np.linalg.solve(M, r - A @ b0)
            pred[idx[now]] = beta[2 * k] + beta[o[now]] + beta[d[now]] + beta[2 * k + 1] * site[now]
            cols = np.c_[o[now], d[now], np.full(len(now), 2 * k), np.full(len(now), 2 * k + 1)]
            x = np.c_[np.ones((len(now), 3)), site[now]]
            for a in range(4):
                np.add.at(r, cols[:, a], w[now] * x[:, a] * y[now])
                for b in range(4):
                    np.add.at(A, (cols[:, a], cols[:, b]), w[now] * x[:, a] * x[:, b])
            prev = t
        beta = b0 + np.linalg.solve(A + np.diag(pen), r - A @ b0)
        state = {"level": float(beta[2 * k]), "edge": float(beta[2 * k + 1]),
                 "off": dict(zip(teams.tolist(), beta[:k].tolist())),
                 "def": dict(zip(teams.tolist(), beta[k:2 * k].tolist()))}
        finals[season] = state
    return pred, finals


def design(games, rates):
    """Rate rows joined to the game's season, date, pooled ids and site term."""
    r = rates.merge(games[["game_id", "season", "date", "home_id", "away_id", "home", "away", "neutral"]], on="game_id")
    r = r[((r.off == r.home_id) | (r.off == r.away_id)) & (r.groupby("game_id").off.transform("size") == 2)].copy()
    is_home = (r.off == r.home_id).to_numpy()
    r["is_home"] = is_home
    r["off"] = np.where(is_home, r.home, r.away)
    r["def"] = np.where(is_home, r.away, r.home)
    r["site"] = np.where(r.neutral, 0., np.where(is_home, .5, -.5))
    for k in RATES:
        r[k] = r[k + "_n"] / r[k + "_d"].where(r[k + "_d"] > 0)
    return r.sort_values(["season", "date", "game_id", "is_home"]).reset_index(drop=True)
