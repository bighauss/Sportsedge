"""One simulated NFL game -> `sportsedge.sim.JointDraws` with every market in it. PAPER / 0u, challenger.

    data = Data.load(cache_dir, nflverse_dir)          # local files only
    week = Week(data, date="2026-12-06", season=2026)   # everything strictly before that date
    draws = week.simulate(game, n=4000, seed=20261226)

Columns: team points and stats, starting-quarterback, rushing, receiving, touchdown (any, first, last, first
of team, by half), longest play, kicking and defensive stats. HOME_OTHER / AWAY_OTHER hold what no named
player gets, HOME_QB2 / AWAY_QB2 what a relief quarterback gets, so parts add up to the team in every draw.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from sportsedge.sim import JointDraws

from . import defense as DF
from . import drives as D
from . import engine as E
from . import players as PL
from . import volume as V

VERSION = "nfl-unified-u2-20261226"
PERIOD_NAMES = ("1Q", "2Q", "3Q", "4Q")
PARAMS = json.loads(Path(__file__).with_name("params.json").read_text())


@dataclass(frozen=True)
class Game:
    """Pregame facts for one fixture. Rosters are the players expected to be available."""
    game_id: str
    season: int
    home: str
    away: str
    mu_home: float
    mu_away: float
    home_qb: str
    away_qb: str
    home_skill: tuple = ()           # ((player_id, pos), ...) without quarterbacks
    away_skill: tuple = ()
    home_def: tuple = ()
    away_def: tuple = ()
    home_k: str | None = None
    away_k: str | None = None
    play: tuple = ()                 # ((player_id, chance of taking a snap), ...); anyone not listed plays


@dataclass
class Data:
    drives: pd.DataFrame
    plays: pd.DataFrame
    offense: pd.DataFrame            # players.player_games
    defense: pd.DataFrame            # defense.player_games
    digest: str
    arrays: dict = field(default_factory=dict)

    def __post_init__(self):
        pl, dr = self.plays, self.drives
        if not (dr.idx.to_numpy() == np.arange(len(dr))).all():
            raise D.NoData("DRIVE_INDEX")
        self.arrays = {"p0": dr.p0.to_numpy(), "n_plays": dr.n_plays.to_numpy(), "t": pl.t.to_numpy(),
                       "kind": pl.kind.to_numpy(), "yards": pl.yards.to_numpy(), "td": pl.td.to_numpy(),
                       "tkl": pl.tkl.to_numpy(), "cls": PL.play_class(pl)}
        self.features = V.drive_features(dr, pl)
        self.cells = V.cells(dr)

    @classmethod
    def load(cls, cache):
        c = Path(cache)
        f = [c / (k + ".parquet") for k in ("drives", "plays", "offense", "defense")]
        h = hashlib.sha256()
        for p in f:
            h.update(p.read_bytes())
        return cls(*(pd.read_parquet(p) for p in f), digest=h.hexdigest())


class Week:
    """All point-in-time state for games on or after `date`, from games strictly before it."""

    def __init__(self, data, date, season, params=None):
        self.data, self.date, self.season = data, str(date), int(season)
        self.p = p = {k: dict(v) if isinstance(v, dict) else v for k, v in PARAMS.items()}
        for k, v in (params or {}).items():
            p[k] = dict(p[k], **v) if isinstance(v, dict) else v
        dr = data.drives
        past = (dr.date < self.date).to_numpy()
        self.pool = E.Pool(dr[past & (dr.season >= season - p["pool_seasons"])], season, p["engine"])
        base = past & (dr.season < season).to_numpy() if (past & (dr.season < season).to_numpy()).any() else past
        resid = V.residualise(data.features, data.cells, base)
        last = int(np.flatnonzero(past)[-1]) + 1
        n_pl = int(dr.p0.iat[last - 1] + dr.n_plays.iat[last - 1])
        tg = V.team_games(dr.iloc[:last], data.plays.iloc[:n_pl], resid[:last])
        self.tend = V.Tendencies(tg, self.date, season)
        self.resid, self.cell = resid[self.pool.idx], data.cells[self.pool.idx]
        self.w = np.exp(self.pool.lw)
        self.use = PL.Usage(data.offense, self.date, season, p["players"])
        self.qbr = PL.QbRuns(dr.iloc[:last], data.plays.iloc[:n_pl], season)
        self.dfn = DF.DefUsage(data.defense, self.date, season) if len(data.defense) else None

    def matchup(self, g):
        t = []
        for o, d, q in ((g.home, g.away, g.home_qb), (g.away, g.home, g.away_qb)):
            x = self.p["vol_scale"] * self.tend.shift(o, d, q) + [self.p["bias"].get(f, 0.0) for f in V.FEATURES]
            t.append([V.tilt(self.resid, self.cell, self.w, x + z) for z in V.shocks(self.p["shock"])])
        return E.Matchup(self.pool, *t)

    def simulate(self, g, n=4000, seed=20261226):
        s = int(hashlib.sha256(f"{seed}:{g.game_id}".encode()).hexdigest()[:15], 16)
        m = self.matchup(g)
        theta = E.solve_theta(m, (g.mu_home, g.mu_away), s + 1, season=self.season, n=self.p["pilot"], steps=self.p["steps"])
        sim = E.simulate(m, theta, n, s, season=self.season)
        inputs = json.dumps([self.data.digest, self.p, self.date, [getattr(g, k) for k in g.__dataclass_fields__]],
                            sort_keys=True, default=str)
        j = JointDraws(sport="NFL", event_id=g.game_id, n=n, seed=s, model_version=VERSION, asof_utc=self.date + "T00:00:00Z",
                       inputs_sha256=hashlib.sha256(inputs.encode()).hexdigest())
        self._fill(j, g, sim, np.random.default_rng(s + 2))
        return j

    # -- columns -------------------------------------------------------------------------------
    def _fill(self, j, g, sim, rng):
        n, L, A = sim["n"], sim["ledger"], self.data.arrays
        pts = sim["pts"]
        for k, team in enumerate(("HOME", "AWAY")):
            q = pts[k]
            for per, v in (("FG", q.sum(axis=0)), ("REG", q[:4].sum(axis=0)), ("1H", q[0] + q[1]),
                           ("2H", q[2] + q[3] + q[4]), ("1Q", q[0]), ("2Q", q[1]), ("3Q", q[2]), ("4Q", q[3])):
                j.add(team, "POINTS", v, per)
        j.add("HOME", "OVERTIME", sim["ot"])
        lr, pr = PL.expand(L, A)
        kind, yards, cls, s = A["kind"][pr], A["yards"][pr], A["cls"][pr], L["sim"][lr]
        side = L["team"][lr]
        clock = L["left"][lr] - A["t"][pr] * L["scale"][lr]
        half = L["half"][lr]
        qtr = np.where(half == 3, 3, np.where(half == 1, 0, 2) + (clock <= 900))
        played = np.where(half == 3, 3600 + 600 - clock, np.where(half == 1, 1800, 3600) - clock) / 3600.0
        # touchdowns belong to the drive; the scoring snap is the one flagged in the source drive
        tdplay = (A["td"][pr] == 1) & (L["td"][lr] == 1)
        scorer = np.full(len(L["sim"]), -1)                      # ledger row -> column in its team's name list
        names = []
        P, chance = self.p["players"], dict(g.play)
        for k, team in enumerate(("HOME", "AWAY")):
            me = side == k
            qb = (g.home_qb, g.away_qb)[k]
            # past drives hold the average quarterback's runs: some belong to a back, the rest get this man's yards
            give = me & (kind == D.QBRUN) & (rng.random(len(pr)) < P["qb_run_give"])
            kind[give] = D.RUN
            cls[give] = PL.N_CMP + PL.N_INC + np.where(tdplay[give], 5, np.digitize(yards[give], PL.RUN_EDGES))
            own = me & np.isin(kind, (D.QBRUN, D.SCRAM)) & ~tdplay
            yards[own] = np.floor(yards[own] * self.qbr.ratio(qb) + rng.random(own.sum())).astype(yards.dtype)
            roster = [x for x in (g.home_skill, g.away_skill)[k] if x[0] != qb]
            a = np.array([chance.get(x[0], 1.0) for x in roster])
            ids, W, st, sr = self.use.weights(roster, a)
            playing = rng.random((n, len(roster))) < a
            who = np.full(len(pr), -1)
            pas = me & (cls >= 0) & (cls < PL.N_CMP + PL.N_INC)
            run = me & (cls >= PL.N_CMP + PL.N_INC)
            who[pas] = PL.allocate(cls[pas], W, s[pas], PL.game_shares(st, playing, P["kappa_tgt"], rng), rng)
            who[run] = PL.allocate(cls[run], W, s[run], PL.game_shares(sr, playing, P["kappa_run"], rng), rng)
            exit_at = np.where(rng.random(n) < P["p_exit"], rng.random(n), 9.0)
            relief = played > exit_at[s]
            for i, pid in enumerate(ids[:-1]):
                j.add(pid, "PLAYED", playing[:, i])
            self._offense(j, team, qb, ids, n, me, s, kind, yards, who, tdplay, qtr, relief)
            # one scorer list per side: skill ids, residual, starter, relief
            labels = [i for i in ids if i is not None] + [f"{team}_OTHER", qb, f"{team}_QB2"]
            m = len(ids)
            col = np.where(who >= 0, who, np.where(relief, m + 1, m))
            t = me & tdplay
            scorer[lr[t]] = col[t]
            names.append(labels)
            self._kicking(j, g, k, team, L, n)
        self._touchdowns(j, L, names, scorer, n)
        if self.dfn is not None:
            self._defense(j, g, n, s, side, kind, A["tkl"][pr], rng)

    def _offense(self, j, team, qb, ids, n, me, s, kind, yards, who, tdplay, qtr, relief):
        att = np.isin(kind, (D.INC, D.CMP, D.INT, D.SPIKE))
        cmp_, qrun = kind == D.CMP, np.isin(kind, (D.QBRUN, D.SCRAM, D.KNEEL))
        cnt = lambda m, w=None: np.bincount(s[m], None if w is None else w[m], minlength=n).astype(np.int64)  # noqa: E731

        def longest(m):
            v = np.zeros(n, np.int64)
            np.maximum.at(v, s[m], yards[m])
            return v

        periods = (("FG", np.ones(len(s), bool)), ("1H", qtr <= 1), ("1Q", qtr == 0))
        for subj, r in ((qb, ~relief), (f"{team}_QB2", relief)):
            b = me & r
            for per, pm in periods:
                x = b & pm
                j.add(subj, "PASS_ATT", cnt(x & att), per)
                j.add(subj, "COMPLETIONS", cnt(x & cmp_), per)
                j.add(subj, "PASS_YDS", cnt(x & cmp_, yards), per)
                j.add(subj, "PASS_TDS", cnt(x & cmp_ & tdplay), per)
                j.add(subj, "INTERCEPTIONS", cnt(x & (kind == D.INT)), per)
                j.add(subj, "RUSH_ATT", cnt(x & qrun), per)
                j.add(subj, "RUSH_YDS", cnt(x & qrun, yards), per)
                j.add(subj, "RUSH_TDS", cnt(x & qrun & tdplay), per)
            j.add(subj, "SACKED", cnt(b & (kind == D.SACK)))
            j.add(subj, "LONGEST_COMPLETION", longest(b & cmp_))
            j.add(subj, "LONGEST_RUSH", longest(b & qrun))
            j.add(subj, "REC_YDS", np.zeros(n, int))
            j.add(subj, "REC_TDS", np.zeros(n, int))
        m, rec = len(ids), me & (who >= 0)
        grid = lambda x, w=None: np.bincount(who[x] * n + s[x], None if w is None else w[x], minlength=m * n)[:m * n].reshape(m, n).astype(np.int64)  # noqa: E731,E501
        run = rec & (kind == D.RUN)
        subjects = [i if i is not None else f"{team}_OTHER" for i in ids]
        tables = []
        for per, pm in periods:
            for stat, x, w in (("TARGETS", rec & ~run, None), ("RECEPTIONS", rec & cmp_, None), ("REC_YDS", rec & cmp_, yards),
                               ("REC_TDS", rec & cmp_ & tdplay, None), ("RUSH_ATT", run, None), ("RUSH_YDS", run, yards),
                               ("RUSH_TDS", run & tdplay, None)):
                tables.append((stat, per, grid(x & pm, w)))
        for stat, x in (("LONGEST_RECEPTION", rec & cmp_), ("LONGEST_RUSH", run)):
            v = np.zeros(m * n, np.int64)
            np.maximum.at(v, who[x] * n + s[x], yards[x])
            tables.append((stat, "FG", v.reshape(m, n)))
        for stat, per, v in tables:
            for i, subj in enumerate(subjects):
                j.add(subj, stat, v[i], per)
        for stat, x, w in (("PASS_ATT", att, None), ("COMPLETIONS", cmp_, None), ("PASS_YDS", cmp_, yards),
                           ("PASS_TDS", cmp_ & tdplay, None), ("RUSH_ATT", (kind == D.RUN) | qrun, None),
                           ("RUSH_YDS", (kind == D.RUN) | qrun, yards), ("SACKED", kind == D.SACK, None),
                           ("INTERCEPTIONS", kind == D.INT, None)):
            j.add(team, stat, cnt(me & x, w))
        # completions with no receiver on file (laterals, data gaps) have no class only when untargeted
        lost = me & cmp_ & (who < 0)
        if lost.any():
            raise ValueError("COMPLETION_WITHOUT_RECEIVER")

    def _kicking(self, j, g, k, team, L, n):
        me = L["team"] == k
        fg = np.bincount(L["sim"][me], L["fg"][me], minlength=n).astype(int)
        # xp / two are signed: +1 for the offense of the drive, -1 for the defense
        x = np.where(me, L["xp"] == 1, L["xp"] == -1)
        xp = np.bincount(L["sim"][x], minlength=n)
        dist = self.pool.fg_dist[L["row"]] * L["fg"]
        lng = np.zeros(n, int)
        np.maximum.at(lng, L["sim"][me], dist[me])
        for subj in [team] + [z for z in ((g.home_k, g.away_k)[k],) if z]:
            j.add(subj, "FG_MADE", fg)
            j.add(subj, "XP_MADE", xp)
            j.add(subj, "KICKING_POINTS", 3 * fg + xp)
            j.add(subj, "LONGEST_FG", lng)

    def _touchdowns(self, j, L, names, scorer, n):
        """Touchdown markets from the ordered scoring drives (at most one touchdown per drive)."""
        t = np.flatnonzero(L["td"] != 0)
        s = L["sim"][t]
        side = np.where(L["td"][t] == 1, L["team"][t], 1 - L["team"][t])
        off = L["td"][t] == 1
        half2 = L["half"][t] >= 2
        first = np.r_[True, s[1:] != s[:-1]] if len(t) else np.zeros(0, bool)
        last = np.r_[s[1:] != s[:-1], True] if len(t) else np.zeros(0, bool)
        none = np.ones(n, int)
        none[s] = 0
        j.add("NONE", "FIRST_TD", none)
        for k, team in enumerate(("HOME", "AWAY")):
            m = side == k
            tm = np.flatnonzero(m)
            ft = np.zeros(len(t), bool)
            if len(tm):
                ft[tm] = np.r_[True, s[tm][1:] != s[tm][:-1]]
            who = np.where(off & (scorer[t] >= 0), scorer[t], len(names[k]))   # returns and recoveries
            subjects = names[k] + [f"{team}_DST"]
            b = lambda x: np.bincount(who[x] * n + s[x], minlength=len(subjects) * n).reshape(-1, n)  # noqa: E731,B023
            for stat, per, v in (("TDS", "FG", b(m)), ("TDS", "1H", b(m & ~half2)), ("TDS", "2H", b(m & half2)),
                                 ("FIRST_TD", "FG", b(m & first)), ("LAST_TD", "FG", b(m & last)),
                                 ("TEAM_FIRST_TD", "FG", b(m & ft))):
                for i, subj in enumerate(subjects):
                    j.add(subj, stat, v[i], per)
                j.add(team, stat, v.sum(axis=0), per)

    def _defense(self, j, g, n, s, side, kind, tkl, rng):
        d, chance = self.p["defense"], dict(g.play)
        for k, team in enumerate(("HOME", "AWAY")):
            opp = side == 1 - k
            sacks = np.bincount(s[opp & (kind == D.SACK)], minlength=n)
            ints = np.bincount(s[opp & (kind == D.INT)], minlength=n)
            credits = np.bincount(s[opp], tkl[opp], minlength=n).astype(int) + rng.poisson(d["other_tackles"], n)
            j.add(team, "DEF_SACKS", sacks)
            j.add(team, "DEF_INTERCEPTIONS", ints)
            j.add(team, "TACKLES_ASSISTS", credits)
            roster = (g.home_def, g.away_def)[k]
            if not roster:
                continue
            a = np.array([chance.get(x[0], 1.0) for x in roster])
            ids, sh = self.dfn.shares(list(roster), a)
            playing = rng.random((n, len(roster))) < a
            in_, halves = PL.game_shares(sh[0], playing, 0.0, rng), rng.binomial(sacks, DF.HALF_SACK)
            hs = 2 * DF.split(sacks - halves, sh[0], in_, rng) + DF.split(2 * halves, sh[0], in_, rng)
            tk = DF.split(credits, sh[1], PL.game_shares(sh[1], playing, d["kappa_tkl"], rng), rng)
            it = DF.split(ints, sh[2], in_, rng)
            for i, pid in enumerate(ids):
                subj = pid or f"{team}_DEF_OTHER"
                if pid:
                    j.add(pid, "PLAYED", playing[:, i])
                j.add(subj, "HALF_SACKS", hs[:, i])
                j.add(subj, "TACKLES_ASSISTS", tk[:, i])
                j.add(subj, "DEF_INTERCEPTIONS", it[:, i])


def reconcile(j, g):
    """Raise unless named players plus the residuals equal the team in every draw."""
    for team, qb in (("HOME", g.home_qb), ("AWAY", g.away_qb)):
        skill = [k[0] for k in j.keys() if k[1] == "TARGETS" and k[2] == "FG"]
        mine = {x[0] for x in (g.home_skill if team == "HOME" else g.away_skill)} | {f"{team}_OTHER"}
        skill = [x for x in skill if x in mine and x != qb]
        qbs = [qb, f"{team}_QB2"]
        for stat in ("PASS_ATT", "COMPLETIONS", "PASS_YDS", "PASS_TDS", "INTERCEPTIONS", "SACKED"):
            j.reconcile((team, stat), [(x, stat) for x in qbs])
        j.reconcile((team, "COMPLETIONS"), [(x, "RECEPTIONS") for x in skill])
        j.reconcile((team, "PASS_YDS"), [(x, "REC_YDS") for x in skill])
        j.reconcile((team, "PASS_TDS"), [(x, "REC_TDS") for x in skill])
        j.reconcile((team, "RUSH_YDS"), [(x, "RUSH_YDS") for x in skill + qbs])
        j.reconcile((team, "RUSH_ATT"), [(x, "RUSH_ATT") for x in skill + qbs])
        for per in ("FG", "1H", "2H"):
            j.reconcile((team, "TDS", per), [(x, "TDS", per) for x in skill + qbs + [f"{team}_DST"]])
        for x in skill + qbs:
            if (j.col(x, "TDS") != j.col(x, "REC_TDS") + j.col(x, "RUSH_TDS")).any():
                raise ValueError("TD_SPLIT_DOES_NOT_RECONCILE")
        rem = j.col(team, "POINTS") - 6 * j.col(team, "TDS") - 3 * j.col(team, "FG_MADE") - j.col(team, "XP_MADE")
        if (rem < 0).any() or (rem % 2).any():
            raise ValueError("POINTS_DO_NOT_RECONCILE")
        for a, b in (("1H", ("1Q", "2Q")), ("REG", ("1H", "3Q", "4Q")), ("FG", ("1H", "2H"))):
            j.reconcile((team, "POINTS", a), [(team, "POINTS", x) for x in b])
    first = sum(j.col(k[0], "FIRST_TD") for k in j.keys() if k[1] == "FIRST_TD" and k[0] not in ("HOME", "AWAY"))
    if (first != 1).any():
        raise ValueError("FIRST_TD_NOT_EXCLUSIVE")
    return True
