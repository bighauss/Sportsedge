#!/usr/bin/env python3
"""NFL game projection model R2 (research, PAPER / 0u).

Walk-forward: every game is projected only from games completed BEFORE its
kickoff week. Fits by weighted ridge least squares each week:

  team score = mu + home*H + off[team] + def[opp] + b_qb*qb_new[team]
               + b_qbopp*qb_new[opp] + b_rest*rest_adv + weather terms

so margin and total both come from one coherent score model. Market lines are
NEVER inputs to the independent forecast; they are used only for the separate,
clearly labelled blend and for evaluation.

qb_new[team] = 1 when that game's listed starting QB differs from the team's
most frequent starter over its previous 8 games (a starter-change proxy; uses
the game's listed QB, which in a live run comes from the pregame depth chart /
injury feed, never from post-game data).
"""
from __future__ import annotations
import csv, math
from collections import defaultdict, Counter, deque
import numpy as np

TEAM_ALIAS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


def load(path):
    with open(path, encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    out = []
    for r in rows:
        if r["away_score"] == "" or r["home_score"] == "":
            continue
        g = dict(r)
        for k in ("away_team", "home_team"):
            g[k] = TEAM_ALIAS.get(g[k], g[k])
        for k in ("season", "week", "away_score", "home_score", "away_rest", "home_rest"):
            g[k] = int(g[k])
        for k in ("spread_line", "total_line"):
            g[k] = float(g[k]) if g[k] else None
        g["temp"] = float(g["temp"]) if g["temp"] else None
        g["wind"] = float(g["wind"]) if g["wind"] else None
        g["neutral"] = g["location"] == "Neutral"
        g["indoor"] = g["roof"] in ("dome", "closed")
        out.append(g)
    out.sort(key=lambda g: (g["gameday"], g["gametime"], g["game_id"]))
    return out


def qb_change_flags(games, window=8):
    hist = defaultdict(lambda: deque(maxlen=window))
    for g in games:
        for side in ("home", "away"):
            t, qb = g[side + "_team"], g[side + "_qb_id"]
            h = hist[t]
            modal = Counter(h).most_common(1)[0][0] if len(h) >= 3 else None
            g[side + "_qb_new"] = int(modal is not None and qb != modal)
        for side in ("home", "away"):
            hist[g[side + "_team"]].append(g[side + "_qb_id"])
    return games


class Model:
    """Weighted ridge team score model. cfg keys: half_life_days, ridge,
    use_qb, use_rest, use_weather."""

    def __init__(self, cfg):
        self.cfg = cfg

    def _feats(self, g, side, teams):
        opp = "away" if side == "home" else "home"
        t, o = g[side + "_team"], g[opp + "_team"]
        n = len(teams)
        x = np.zeros(2 * n + 6)
        x[teams[t]] = 1.0                 # offense of scoring team
        x[n + teams[o]] = 1.0             # defense of opponent (points allowed)
        k = 2 * n
        x[k] = 0.0 if g["neutral"] else (0.5 if side == "home" else -0.5)
        if self.cfg.get("use_qb"):
            x[k + 1] = g[side + "_qb_new"]
            x[k + 2] = g[opp + "_qb_new"]
        if self.cfg.get("use_rest"):
            x[k + 3] = max(-7, min(7, g[side + "_rest"] - g[opp + "_rest"])) / 7
        if self.cfg.get("use_weather"):
            w = 0.0 if g["indoor"] or g["wind"] is None else max(0.0, g["wind"] - 10) / 10
            c = 0.0 if g["indoor"] or g["temp"] is None else max(0.0, 40 - g["temp"]) / 20
            x[k + 4], x[k + 5] = w, c
        return x

    def fit(self, train, asof_day):
        teams = {t: i for i, t in enumerate(sorted({g["home_team"] for g in train} | {g["away_team"] for g in train}))}
        self.teams = teams
        X, y, w = [], [], []
        hl = self.cfg["half_life_days"]
        for g in train:
            age = (asof_day - g["day"])
            wt = 0.5 ** (age / hl)
            for side in ("home", "away"):
                X.append(self._feats(g, side, teams))
                y.append(g[side + "_score"])
                w.append(wt)
        X, y, w = np.array(X), np.array(y, float), np.array(w)
        self.mu = float(np.average(y, weights=w))
        n = len(teams)
        lam = np.zeros(X.shape[1])
        lam[: 2 * n] = self.cfg["ridge"]           # shrink team effects only
        lam[2 * n:] = self.cfg.get("ridge_cov", 1.0)
        Wx = X * w[:, None]
        A = X.T @ Wx + np.diag(lam)
        b = Wx.T @ (y - self.mu)
        self.beta = np.linalg.solve(A, b)
        return self

    def score(self, g, side):
        t = g[side + "_team"]
        opp = "away" if side == "home" else "home"
        if t not in self.teams or g[opp + "_team"] not in self.teams:
            return None
        return self.mu + float(self._feats(g, side, self.teams) @ self.beta)

    def project(self, g):
        h, a = self.score(g, "home"), self.score(g, "away")
        if h is None or a is None:
            return None
        return {"home": h, "away": a, "margin": h - a, "total": h + a}


def walk_forward(games, cfg, start_season, end_season, history_seasons=3):
    """Refit once per (season, week) on games strictly before that week's first game."""
    import datetime as dt
    for g in games:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    out = []
    weeks = sorted({(g["season"], g["week"]) for g in games if start_season <= g["season"] <= end_season})
    for (s, wk) in weeks:
        slate = [g for g in games if g["season"] == s and g["week"] == wk]
        first = min(g["day"] for g in slate)
        train = [g for g in games if g["day"] < first and g["season"] >= s - history_seasons]
        m = Model(cfg).fit(train, first)
        for g in slate:
            p = m.project(g)
            if p:
                out.append((g, p))
    return out
