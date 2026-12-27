"""Walk-forward scoring rows for the unified NFL draw. PAPER / 0u. Writes local parquet only.

    python -m research.nfl_unified.run_eval --data DIR --cache DIR --first 2023 --last 2024 --out DIR

Each week is simulated from games strictly before its first kickoff date. Three files come out: `game`
(scores), `player` (one row per projected player and stat) and `pair` (same-game two-leg checks).
Who is scored is decided from the projection only; a player who took no snap is a void and is dropped.
The naive baseline is the player's own last 16 games: hits above the line, shrunk later to a base rate.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from sportsedge.sim import Leg

from . import anchor as A
from . import game as G
from . import inputs as IN

PASS = ("PASS_ATT", "COMPLETIONS", "PASS_YDS", "PASS_TDS", "INTERCEPTIONS", "LONGEST_COMPLETION")
RUSH = ("RUSH_ATT", "RUSH_YDS", "LONGEST_RUSH")
REC = ("TARGETS", "RECEPTIONS", "REC_YDS", "LONGEST_RECEPTION")
KICK = ("FG_MADE", "XP_MADE", "KICKING_POINTS")
DEF = ("TACKLES_ASSISTS", "SACKS", "DEF_INTERCEPTIONS")
FLAGS = ("TDS", "TDS2", "TDS_1H", "TDS_2H", "FIRST_TD", "LAST_TD", "TEAM_FIRST_TD")
FIXED_LINE = {"PASS_TDS": 1.5, "INTERCEPTIONS": 0.5, "SACKS": 0.25, "DEF_INTERCEPTIONS": 0.5, "FG_MADE": 1.5}
MIN = {"RUSH_ATT": 4.0, "TARGETS": 2.5, "TACKLES_ASSISTS": 2.5, "TDS": 0.05, "SACK_SHARE": 0.04}


def crps(x, y):
    """Continuous ranked probability score of the draws x against the outcome y."""
    x = np.sort(np.asarray(x, float))
    n = len(x)
    return float(np.abs(x - y).mean() - ((2 * np.arange(1, n + 1) - n - 1) * x).sum() / n ** 2)


class History:
    """Each player's earlier results, newest last."""

    def __init__(self, players, dates):
        p = players.merge(dates, on="game_id").sort_values(["date", "game_id"], kind="stable")
        p["TDS2"] = p.TDS
        self.cols = [c for c in p.columns if p[c].dtype.kind == "f" and c != "season"]
        self.ix = {c: i for i, c in enumerate(self.cols)}
        self.v, self.at = p[self.cols].to_numpy(), p.groupby("player_id").indices
        self.date = p.date.to_numpy()

    def last(self, pid, stat, date, n=16):
        r = self.at.get(pid)
        if r is None:
            return np.zeros(0)
        r = r[self.date[r] < date]
        return self.v[r[-n:], self.ix[stat]]


def player_rows(j, g, truth, hist, date):
    out = []

    def emit(pid, team, group, stat, x, scale=1.0):
        t = truth.get(pid)
        if t is None:                                      # no snap: void
            return
        y, h = float(t[stat if stat != "TDS2" else "TDS"]), hist.last(pid, stat, date)
        if stat in FLAGS:
            line = 1.5 if stat == "TDS2" else 0.5
        else:
            line = FIXED_LINE.get(stat, np.floor(h[-8:].mean()) + 0.5 if len(h) else np.floor(np.median(x)) + 0.5)
        x = (x[j.col(pid, "PLAYED") == 1] if j.has(pid, "PLAYED") else x) * scale     # void unless he plays
        out.append(dict(game_id=g.game_id, player_id=pid, team=team, group=group, stat=stat, mean=float(x.mean()),
                        med=float(np.median(x)), line=float(line), p=float((x > line).mean()), y=y, n_hist=len(h),
                        hits=int((h > line).sum()), base_med=float(np.median(h[-8:])) if len(h) else np.nan,
                        crps=crps(x, y), crps_base=crps(h, y) if len(h) >= 4 else np.nan,
                        pit_lo=float((x < y).mean()), pit_hi=float((x <= y).mean())))

    for team, qb, skill, dfn, k in (("HOME", g.home_qb, g.home_skill, g.home_def, g.home_k), ("AWAY", g.away_qb, g.away_skill, g.away_def, g.away_k)):
        for s in PASS + RUSH[:2]:
            emit(qb, team, "QB", s, j.col(qb, s))
        for pid, pos in [*skill, (qb, "QB")]:
            if pid == qb and pos != "QB":
                continue
            if pos != "QB" and j.col(pid, "RUSH_ATT").mean() >= MIN["RUSH_ATT"]:
                for s in RUSH:
                    emit(pid, team, pos, s, j.col(pid, s))
            if pos != "QB" and j.col(pid, "TARGETS").mean() >= MIN["TARGETS"]:
                for s in REC:
                    emit(pid, team, pos, s, j.col(pid, s))
            if (j.col(pid, "TDS") > 0).mean() >= MIN["TDS"]:
                for s in FLAGS:
                    c, per = {"TDS2": ("TDS", "FG"), "TDS_1H": ("TDS", "1H"), "TDS_2H": ("TDS", "2H")}.get(s, (s, "FG"))
                    emit(pid, team, pos, s, j.col(pid, c, per))
        if k:
            for s in KICK:
                emit(k, team, "K", s, j.col(k, s))
        sacks = max(j.col(team, "DEF_SACKS").mean(), 1e-9)
        for pid, pos in dfn:
            if not j.has(pid, "TACKLES_ASSISTS"):
                continue
            if j.col(pid, "TACKLES_ASSISTS").mean() >= MIN["TACKLES_ASSISTS"]:
                emit(pid, team, pos, "TACKLES_ASSISTS", j.col(pid, "TACKLES_ASSISTS"))
            if j.col(pid, "HALF_SACKS").mean() / 2 / sacks >= MIN["SACK_SHARE"]:
                emit(pid, team, pos, "SACKS", j.col(pid, "HALF_SACKS"), 0.5)
            if pos in ("CB", "S", "LB") and j.col(pid, "TACKLES_ASSISTS").mean() >= MIN["TACKLES_ASSISTS"]:
                emit(pid, team, pos, "DEF_INTERCEPTIONS", j.col(pid, "DEF_INTERCEPTIONS"))
    return out


def game_row(j, r, t, truth):
    o = dict(game_id=r.game_id, season=r.season, week=r.week, spread_line=r.spread_line, total_line=r.total_line)
    for per in ("FG", "REG", "1H", "2H", "1Q", "2Q", "3Q", "4Q"):
        q = {"FG": ("1Q", "2Q", "3Q", "4Q", "OT"), "REG": ("1Q", "2Q", "3Q", "4Q"), "1H": ("1Q", "2Q"),
             "2H": ("3Q", "4Q", "OT")}.get(per, (per,))
        yh, ya = (sum(t[f"{s}_{x}"] for x in q) for s in ("HOME", "AWAY"))
        h, a = j.col("HOME", "POINTS", per), j.col("AWAY", "POINTS", per)
        for k, x, y in (("m", h - a, yh - ya), ("t", h + a, yh + ya), ("h", h, yh), ("a", a, ya)):
            o.update({f"{per}_{k}": float(x.mean()), f"{per}_{k}_y": int(y), f"{per}_{k}_lo": float((x < y).mean()),
                      f"{per}_{k}_hi": float((x <= y).mean()), f"{per}_{k}_crps": crps(x, y)})
        o[f"{per}_p_home"], o[f"{per}_p_tie"] = float((h > a).mean()), float((h == a).mean())
    m, tt = j.col("HOME", "POINTS") - j.col("AWAY", "POINTS"), j.col("HOME", "POINTS") + j.col("AWAY", "POINTS")
    # games.csv spread_line = home margin the consensus expects; consensus lines are NOT DraftKings
    o.update(p_cover=float((m > r.spread_line).mean()), p_cover_push=float((m == r.spread_line).mean()),
             p_over=float((tt > r.total_line).mean()), p_over_push=float((tt == r.total_line).mean()),
             ot=float(j.col("HOME", "OVERTIME").mean()), ot_y=bool(t.ot))
    for team in ("HOME", "AWAY"):
        x = truth[truth.team == getattr(r, team.lower())]
        opp = truth[truth.team == (r.away if team == "HOME" else r.home)]
        for s, y in (("PASS_ATT", x.PASS_ATT.sum()), ("PASS_YDS", x.PASS_YDS.sum()), ("RUSH_ATT", x.RUSH_ATT.sum()),
                     ("RUSH_YDS", x.RUSH_YDS.sum()), ("DEF_SACKS", x.SACKS.sum()), ("DEF_INTERCEPTIONS", x.DEF_INTERCEPTIONS.sum()),
                     ("TACKLES_ASSISTS", x.TACKLES_ASSISTS.sum()), ("FG_MADE", x.FG_MADE.sum()), ("TDS", x.TDS.sum())):
            c = j.col(team, s)
            o.update({f"{team}_{s}": float(c.mean()), f"{team}_{s}_y": float(y), f"{team}_{s}_crps": crps(c, y),
                      f"{team}_{s}_lo": float((c < y).mean()), f"{team}_{s}_hi": float((c <= y).mean())})
    return o


def pair_rows(j, g, truth):
    """Two-leg combinations at each leg's simulated median, scored on the shared draws."""
    out = []
    for team, opp, qb, skill in (("HOME", "AWAY", g.home_qb, g.home_skill), ("AWAY", "HOME", g.away_qb, g.away_skill)):
        top = lambda s, n: [p for p, _ in sorted(skill, key=lambda x: -j.col(x[0], s).mean())[:n]]  # noqa: E731,B023
        w1, w2 = top("REC_YDS", 2)
        r1 = top("RUSH_YDS", 1)[0]
        oqb = g.away_qb if team == "HOME" else g.home_qb
        legs = {"QB_PASS": (qb, "PASS_YDS"), "WR1_REC": (w1, "REC_YDS"), "WR2_REC": (w2, "REC_YDS"), "RB1_RUSH": (r1, "RUSH_YDS"),
                "QB_PTD": (qb, "PASS_TDS"), "WR1_TD": (w1, "TDS"), "RB1_TD": (r1, "TDS"), "OQB_PASS": (oqb, "PASS_YDS"),
                "TEAM_PTS": (team, "POINTS"), "OPP_PTS": (opp, "POINTS")}
        for a, b in (("QB_PASS", "WR1_REC"), ("QB_PASS", "WR2_REC"), ("WR1_REC", "WR2_REC"), ("QB_PASS", "RB1_RUSH"),
                     ("QB_PTD", "WR1_TD"), ("QB_PASS", "TEAM_PTS"), ("RB1_RUSH", "TEAM_PTS"), ("RB1_TD", "TEAM_PTS"),
                     ("RB1_RUSH", "OPP_PTS"), ("QB_PASS", "OPP_PTS"), ("QB_PASS", "OQB_PASS"), ("WR1_REC", "OPP_PTS")):
            y, ls, ok, on = [], [], True, np.ones(j.n, bool)
            for who, stat in (legs[a], legs[b]):
                if j.has(who, "PLAYED"):                       # a leg on a man who sits out voids the pair
                    on &= j.col(who, "PLAYED") == 1
                line = np.floor(float(np.median(j.col(who, stat))) if stat != "TDS" else 0.0) + 0.5
                if who in ("HOME", "AWAY"):
                    v = truth["_pts"][who]
                elif who in truth:
                    v = truth[who][stat]
                else:
                    ok = False
                    break
                y.append((v, line))
                ls.append(Leg("OU", "OVER", line, subject=who, stat=stat))
            if ok:
                w1_, w2_ = (j.grade(x)[on] > 0 for x in ls)
                v1, v2 = (j.col(*legs[x])[on] for x in (a, b))
                c, m = np.corrcoef(v1, v2)[0, 1], [float(w1_.mean()), float(w2_.mean())]
                out.append(dict(game_id=g.game_id, team=team, pair=f"{a}+{b}", p_joint=float((w1_ & w2_).mean()), p_indep=m[0] * m[1],
                                p1=m[0], p2=m[1], y1=bool(y[0][0] > y[0][1]), y2=bool(y[1][0] > y[1][1]), corr=float(c),
                                v1=float(y[0][0]), v2=float(y[1][0]), m1=float(v1.mean()), m2=float(v2.mean()), s1=float(v1.std()), s2=float(v2.std())))
    return out


def run_season(args):
    data, cache, season, weeks, n, params, parts, kwargs = args
    d = G.Data.load(cache)
    c = Path(cache)
    an, tg, tp = (pd.read_parquet(c / f"{k}.parquet") for k in ("anchor", "truth_games", "truth_players"))
    dates = d.drives.drop_duplicates("game_id")[["game_id", "date"]]
    av = pd.read_parquet(c / "avail.parquet")
    hist, ro = History(tp, dates), IN.Rosters(av[av.season == season], G.PARAMS["play"])
    tg = tg.set_index("game_id")
    by = dict(iter(tp[tp.season == season].groupby("game_id")))
    out = {"game": [], "player": [], "pair": []}
    an = an[(an.season == season) & an.game_id.isin(tg.index)]
    for w in sorted(an.week.unique()):
        if weeks and w not in weeks:
            continue
        s = an[an.week == w]
        wk = G.Week(d, s.date.min(), season, params)
        for r in s.itertuples():
            g = IN.game_of(r, ro, A.expected_points(r.mu_home, r.mu_away, wk.p["anchor"]))
            j = wk.simulate(g, n)
            G.reconcile(j, g)
            t, x = tg.loc[r.game_id], by[r.game_id]
            truth = x.set_index("player_id").to_dict("index")
            if "game" in parts:
                out["game"].append(game_row(j, r, t, x))
            if "player" in parts:
                out["player"] += [dict(q, season=season, week=w) for q in player_rows(j, g, truth, hist, s.date.min())]
            if "pair" in parts:
                truth["_pts"] = {k: sum(t[f"{k}_{q}"] for q in ("1Q", "2Q", "3Q", "4Q", "OT")) for k in ("HOME", "AWAY")}
                out["pair"] += [dict(q, season=season, week=w) for q in pair_rows(j, g, truth)]
    return {k: pd.DataFrame(v) for k, v in out.items()}


def run(data, cache, seasons, n=3000, params=None, weeks=None, parts=("game", "player", "pair"), workers=2):
    jobs = [(data, cache, s, weeks, n, params, parts, None) for s in seasons]
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(workers) as ex:
            r = list(ex.map(run_season, jobs))
    else:
        r = [run_season(x) for x in jobs]
    return {k: pd.concat([x[k] for x in r], ignore_index=True) for k in ("game", "player", "pair")}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    for k in ("data", "cache", "out"):
        a.add_argument("--" + k, required=True)
    a.add_argument("--first", type=int, required=True)
    a.add_argument("--last", type=int, required=True)
    a.add_argument("--sims", type=int, default=3000)
    a.add_argument("--weeks", default="")
    a.add_argument("--params", default="")
    a.add_argument("--tag", default="")
    a = a.parse_args()
    r = run(a.data, a.cache, range(a.first, a.last + 1), a.sims, json.loads(a.params) if a.params else None,
            {int(x) for x in a.weeks.split(",") if x})
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for k, v in r.items():
        v.to_parquet(Path(a.out) / f"{k}{a.tag}.parquet")


if __name__ == "__main__":
    main()
