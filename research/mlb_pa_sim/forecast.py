"""Walk the calendar: rates and usage from finished earlier days, then one GameInput per game.

PAPER / 0u, research only. The actual starting nine and the actual starter are read from the played game, so
every number produced here assumes a CONFIRMED lineup. Nothing else of the game being forecast is used.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from . import fit, frame, quality
from .rates import Rates, onehot
from .sim import GameInput, simulate
from .usage import Usage, appearances

PINCH_ADV = 0.65             # share of pinch hitters with the platoon advantage


def starting_nine(pa):
    """{(game, batting top)}: nine batters in order, from each slot's first plate appearance."""
    first = pa[(pa.cls != -1) & (pa.team_pa < 9)].sort_values(["game_pk", "top", "team_pa"])
    out = {}
    for k, v in first.groupby(["game_pk", "top"], sort=False):
        if len(v) == 9 and v.batter.nunique() == 9:
            out[k] = (v.batter.tolist(), v.pitcher_bats.to_numpy())
    return out


class Hands:
    """Bat side against each throwing hand and throwing hand, from earlier plate appearances."""

    def __init__(self, n):
        self.bat, self.thr = np.zeros((n, 2, 2)), np.zeros((n, 2))

    def update(self, bat, pit, hand):
        np.add.at(self.bat, (bat, hand % 2, hand // 2), 1)
        np.add.at(self.thr, (pit, hand % 2), 1)

    def throws_left(self, pit):
        return (self.thr[pit, 1] > self.thr[pit, 0]).astype(int)

    def bats_left(self, bat, left_pitcher):
        same, other = self.bat[bat, left_pitcher], self.bat[bat, 1 - left_pitcher]
        known = same.sum(-1) > 0
        lean_same, lean_other = same[..., 1] > same[..., 0], other[..., 1] > other[..., 0]
        return np.where(known, lean_same, lean_other).astype(int)


def pa_walk(fr, daily, *, rate_cfg=None, league_tau=80.0, drop=("slot",), features=True):
    """Every plate appearance predicted from earlier days: (real rows, log rates, Statcast features)."""
    pa = frame.real(fr.pa).reset_index(drop=True)
    hand, ids = frame.ids_of(fr, pa)
    sz = {k: v for k, v in frame.sizes(fr).items() if k not in drop}
    R, Q, y = Rates(sz, rate_cfg, league_tau=league_tau), quality.Quality(daily, sz["bat"]), onehot(pa.cls.to_numpy())
    days, st = np.unique(pa.known.to_numpy(), return_index=True)
    st = np.r_[st, len(pa)]
    lp, Z = np.zeros((len(pa), 9), np.float32), np.zeros((len(pa), len(quality.NAMES)), np.float32)
    for i, d in enumerate(days):
        sl = slice(st[i], st[i + 1])
        I = {k: ids[k][sl] for k in sz}
        R.advance(int(d))
        lp[sl] = np.log(np.maximum(R.predict(hand[sl], I), 1e-9))
        if features:
            Z[sl] = Q.to(int(d)).z(ids["bat"][sl], ids["pit"][sl])
        R.update(hand[sl], I, y[sl])
    return pa, lp, Z


RIDGE = 1000.0


def residual_coef(walked, season):
    """Statcast coefficients from regular seasons 2022 .. season - 1 (2021 has no feature history)."""
    pa, lp, Z = walked
    m = (pa.season.between(2022, season - 1) & (pa.game_type == "R") & ~pa.pitcher_bats).to_numpy()
    return quality.fit(lp[m], Z[m][:, quality.USED], pa.cls.to_numpy()[m], RIDGE)


def spread(walked, coef, season):
    """Day-to-day spread for the simulator, from the same earlier seasons as the coefficients."""
    pa, lp, Z = walked
    m = (pa.season.between(2022, season - 1) & (pa.game_type == "R")).to_numpy()
    return fit.day_spread(pa[m], quality.apply(np.exp(lp[m]), Z[m], coef))


class Walk:
    """Everything known after the finished days taken in so far: rates, bat sides, bullpen log, Statcast sums."""

    def __init__(self, code, sz, beta, *, rate_cfg=None, league_tau=80.0, daily=None, coef=None):
        self.code, self.sz, self.beta, self.coef = code, sz, beta, coef
        self.R = Rates(sz, rate_cfg, league_tau=league_tau)
        self.H, self.U = Hands(sz["bat"]), Usage()
        self.Q = None if coef is None else quality.Quality(daily, sz["bat"])

    def finished(self, day, hand, ids, y, apps):
        """Take in the plate appearances and pitching lines of games finished on `day`."""
        self.R.advance(int(day))
        self.R.update(hand, {k: ids[k] for k in self.sz}, y)
        self.H.update(ids["bat"], ids["pit"], hand)
        self.U.update(apps)

    def slate(self, day, games, nine, sps, cat1):
        """[(GameInput, game_pk)] for games of one day; games without both lineups are left out."""
        of, code, R = self.code["player"].of, self.code, self.R
        R.advance(day)
        rows, meta = [], []
        for g in games:
            if (g.game_pk, True) not in nine or (g.game_pk, False) not in nine:
                continue
            pools, us = [], []
            for s, top in ((0, False), (1, True)):           # fielding side s: away fields when the home side bats
                sp = sps[g.game_pk, top]
                rid, X = self.U.pool(g.home_team_id if top else g.away_team_id, day, sp)
                pools.append((sp, rid, Usage.weights(X, self.beta)))
                us.append(self.U.usual_pitches(sp))
            nr = max(len(p[1]) for p in pools)
            w = np.zeros((2, nr, 5))
            for s in (0, 1):
                w[s, :len(pools[s][1])] = pools[s][2]
            for side, top in ((0, True), (1, False)):
                sp, rid, _ = pools[1 - side]
                pit = of(np.r_[[sp] * 3, rid, [0] * (nr - len(rid))])
                bat = of(np.r_[nine[g.game_pk, top][0], [0, 0]])                # two generic rows: with / without edge
                tl = self.H.throws_left(pit)
                bl = self.H.bats_left(bat[:, None], tl[None, :])
                bl[9], bl[10] = 1 - tl, tl
                n = bl.shape
                f = lambda v: np.broadcast_to(v, n).ravel()
                team = g.home_team_id if top else g.away_team_id
                rows.append({"hand": (2 * bl + tl).ravel(), "bat": f(bat[:, None]), "pit": f(pit[None]),
                             "bat_split": (2 * bat[:, None] + tl[None]).ravel(), "pit_split": (2 * pit[None] + bl).ravel(),
                             "park": (2 * code["park"].of(g.venue_id) + bl).ravel(),
                             "ump": f(code["ump"].of(g.ump)), "defence": f(code["team"].of(team)),
                             "cat": f(of(np.nan_to_num(cat1[g.game_pk, top]))), "home": f(side),
                             "slot": f(np.r_[np.where(nine[g.game_pk, top][1], 9, np.arange(9)), 8, 8][:, None]),
                             "role": f(np.r_[0, 1, 2, [3] * nr][None])})
            meta.append((g, nr, w, us, [p[0] for p in pools]))
        if not meta:
            return []
        cat = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
        p = R.predict(cat["hand"], {k: cat[k] for k in self.sz})
        if self.Q is not None:
            p = quality.apply(p, self.Q.to(day).z(cat["bat"], cat["pit"]), self.coef)
        at, out = 0, []
        for g, nr, w, us, sp in meta:
            size = 11 * (3 + nr)
            q = p[at:at + 2 * size].reshape(2, 11, 3 + nr, 9).copy()
            at += 2 * size
            q[:, 9] = (PINCH_ADV * q[:, 9] + (1 - PINCH_ADV) * q[:, 10])
            q = q[:, :10]
            q /= q.sum(-1, keepdims=True)
            post = g.game_type != "R"
            seven = g.season in (2020, 2021) and g.double_header in ("Y", "S") and not post
            out.append((GameInput(event_id=str(g.game_pk), asof_utc=str(g.game_datetime), p=q, rel_w=w,
                                  sp_pitches=np.array(us), lineup=tuple(
                                      tuple(str(b) for b in nine[g.game_pk, t][0]) for t in (True, False)),
                                  starters=(str(sp[0]), str(sp[1])), auto_runner=not post and g.season >= 2020,
                                  reg_innings=7 if seven else 9), int(g.game_pk)))
        return out


def days_of(fr):
    """Finished days in order: (day, throwing/batting hand codes, family ids, outcomes, pitching lines)."""
    pa = frame.real(fr.pa).reset_index(drop=True)
    hand, ids = frame.ids_of(fr, pa)
    y = onehot(pa.cls.to_numpy())
    days, st = np.unique(pa.known.to_numpy(), return_index=True)
    by_known = {k: list(v.itertuples(index=False)) for k, v in appearances(fr.pa).groupby("known")}
    for d, a, b in zip(days, st, np.r_[st[1:], len(pa)]):
        yield d, hand[a:b], {k: v[a:b] for k, v in ids.items()}, y[a:b], by_known.get(d, [])


def build_inputs(fr, seasons, tables, beta, *, rate_cfg=None, league_tau=80.0, drop=("slot",), game_types=("R",),
                 daily=None, coef=None, posted=None):
    """Yield (season, GameInput, game_pk) for each game of `seasons`, in calendar order.

    posted: {(game_pk, away bats): (nine batter ids in order, the opposing starter, the opposing catcher)}
    for a game not played yet; its row must be in fr.games. Played games read the actual ones.
    """
    sz = {k: v for k, v in frame.sizes(fr).items() if k not in drop}
    W = Walk(fr.code, sz, beta, rate_cfg=rate_cfg, league_tau=league_tau, daily=daily, coef=coef)
    nine = starting_nine(fr.pa)
    sps = fr.pa.groupby(["game_pk", "top"]).pitcher.first().to_dict()
    cat1 = fr.pa.groupby(["game_pk", "top"]).fielder_2.first().to_dict()
    for k, (order, starter, catcher) in (posted or {}).items():
        nine[k], sps[k], cat1[k] = (list(order), np.zeros(9, bool)), starter, catcher
    todo = defaultdict(list)
    for g in fr.games[fr.games.season.isin(seasons) & fr.games.game_type.isin(game_types)].itertuples(index=False):
        todo[g.day].append(g)
    past = days_of(fr)
    nxt = next(past, None)
    for day in sorted(todo):
        while nxt is not None and nxt[0] < day:
            W.finished(*nxt)
            nxt = next(past, None)
        season = {int(g.game_pk): g.season for g in todo[day]}
        for g, pk in W.slate(day, todo[day], nine, sps, cat1):
            yield season[pk], g, pk


CAPS = {"HITS": 6, "TOTAL_BASES": 12, "HOME_RUNS": 3, "RBI": 8, "RUNS": 5, "WALKS": 4}
SP_CAPS = {"PITCHER_K": 16, "PITCHER_OUTS": 28, "PITCHER_HITS": 14, "PITCHER_ER": 11, "PITCHER_BB": 8}
RUN_CAP = 30


def _pmf(a, cap):
    """a: (games, n, ...) integer draws -> (games, ..., cap+1) probabilities, last cell = cap or more."""
    a = np.minimum(a, cap)
    return np.stack([(a == k).mean(1) for k in range(cap + 1)], -1).astype(np.float32)


def summarise(raw):
    s, per = raw["score"].astype(int), raw["per"]
    d = lambda v: np.clip(v[..., 1].astype(int) - v[..., 0], -RUN_CAP // 2, RUN_CAP // 2) + RUN_CAP // 2
    t = lambda v: v.sum(-1).astype(int)
    out = {"runs": _pmf(s, RUN_CAP), "total": _pmf(t(s), 40), "margin": _pmf(d(s), RUN_CAP),
           "innings": raw["innings"].mean(1), "f5_runs": _pmf(per["F5"], 20), "f5_total": _pmf(t(per["F5"]), 30),
           "f5_margin": _pmf(d(per["F5"]), RUN_CAP), "i1_runs": _pmf(per["1IN"], 12), "i1_total": _pmf(t(per["1IN"]), 15),
           "team_hits": _pmf(raw["bat"]["HITS"].sum(-1), 25), "pa": raw["bat"]["PA"].mean(1).astype(np.float32),
           "sp_bf_outs": raw["sp"]["PITCHER_OUTS"].mean(1)}
    win = np.stack([s[..., 0] > s[..., 1], s[..., 1] > s[..., 0]], -1)
    h, r, tb = (raw["bat"][k][..., :9] for k in ("HITS", "RUNS", "TOTAL_BASES"))
    out["joint"] = {"HOME_WIN+OVER_8.5": (win[..., 1] & (t(s) > 8.5)).mean(1),
                    "K_OVER_5.5+WIN": ((raw["sp"]["PITCHER_K"] > 5.5) & win).mean(1),
                    "OUTS_OVER_17.5+WIN": ((raw["sp"]["PITCHER_OUTS"] > 17.5) & win).mean(1),
                    "HIT+RUN": ((h > 0) & (r > 0)).mean(1), "RUN+WIN": ((r > 0) & win[..., None]).mean(1),
                    "TB_OVER_1.5+TT_OVER_4.5": ((tb > 1.5) & (s > 4.5)[..., None]).mean(1)}
    for k, c in CAPS.items():
        out[k] = _pmf(raw["bat"][k][..., :9], c)
    for k, c in SP_CAPS.items():
        out[k] = _pmf(raw["sp"][k], c)
    return out


def run_season(inputs, tables, *, n=1000, seed=20261226, batch=48):
    """Simulate a list of GameInputs and return per-game probability tables."""
    parts = [summarise(simulate(inputs[i:i + batch], tables, n=n, seed=seed)) for i in range(0, len(inputs), batch)]
    return cat_parts(parts)


def cat_parts(parts):
    """Concatenate summaries of consecutive games (one level of nesting)."""
    return {k: cat_parts([p[k] for p in parts]) if isinstance(v, dict) else np.concatenate([p[k] for p in parts])
            for k, v in parts[0].items()}


def train_seasons(season):
    return [y for y in (season - 2, season - 1) if y >= 2022] or [season - 1]


def fitted_parts(fr, season, usage=None):
    """Tables, reliever-choice coefficients and usual pitch counts from seasons before `season`."""
    usual, choice = fit.usage_pass(fr.pa, fr.games) if usage is None else usage
    ys = train_seasons(season)
    of = dict(zip(fr.games.game_pk, fr.games.season))
    reg = set(fr.games.game_pk[fr.games.game_type == "R"])
    pa = fr.pa[fr.pa.season.isin(ys) & fr.pa.game_pk.isin(reg)]
    return fit.fit_tables(pa, usual, fr.er), fit.fit_choice([c for c in choice if of[c[0]] in ys and c[0] in reg])
