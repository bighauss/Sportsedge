"""Pitcher usage known before a game: starter pitch counts, reliever pools, rest. PAPER / 0u, research only."""
from __future__ import annotations

from collections import defaultdict, deque

import numpy as np

from .sim import CATS, entry_cat

POOL_DAYS = 25
MAX_POOL = 13
LEAGUE_PITCHES = 86.0
NF = 11                       # reliever features


def appearances(pa):
    """One row per pitcher and game, in order of play, from the ETL plate appearances."""
    d = pa[["game_pk", "known", "top", "pitcher", "is_sp", "npitch", "inning", "bat_lead", "cls", "home_team_id",
            "away_team_id"]].copy()
    d["npitch"] = d.npitch.fillna(4)
    g = d.groupby(["game_pk", "pitcher"], sort=False)
    a = g.agg(known=("known", "first"), top=("top", "first"), is_sp=("is_sp", "first"), pitches=("npitch", "sum"),
              inning=("inning", "first"), bat_lead=("bat_lead", "first"), bf=("cls", "size"),
              home=("home_team_id", "first"), away=("away_team_id", "first")).reset_index()
    a["team"] = np.where(a.top, a.home, a.away)
    a["cat"] = entry_cat(a.inning, -a.bat_lead)
    return a


class Usage:
    def __init__(self):
        self.log = defaultdict(lambda: deque(maxlen=40))     # pitcher -> (day, pitches, is_sp, cat, bf)
        self.team = {}                                       # pitcher -> team of the latest appearance

    def update(self, rows):
        for r in rows:
            self.log[r.pitcher].append((r.known, r.pitches, bool(r.is_sp), int(r.cat), r.bf))
            self.team[r.pitcher] = r.team

    def usual_pitches(self, pitcher):
        """Shrunk recent pitch count of a starter; a reliever used as an opener gets a short prior."""
        log = self.log.get(pitcher, ())
        st = [x[1] for x in log if x[2]][-8:]
        prior = LEAGUE_PITCHES
        if len(log) >= 3 and not any(x[2] for x in list(log)[-6:]):
            prior = min(LEAGUE_PITCHES, 15 + 1.1 * float(np.mean([x[1] for x in list(log)[-5:]])))
        w = np.array([.85 ** k for k in range(len(st))][::-1])
        return float((np.dot(w, st) + 2.0 * prior) / (w.sum() + 2.0)) if st else prior

    def pool(self, team, day, starter):
        """(ids, features) of the relievers a team can call on; id 0 is an unseen call-up."""
        ids, X = [0], [np.r_[np.zeros(NF - 2), 1.0, 0.0]]
        for p, t in self.team.items():
            log = self.log[p]
            if t != team or p == starter or day - log[-1][0] > POOL_DAYS:
                continue
            rec = [x for x in log if day - x[0] <= 45]
            rel = [x for x in rec if not x[2]]
            starts = len(rec) - len(rel)
            if not rel and starts:
                if len(rec) > 1 or day - log[-1][0] <= 4:
                    continue                                 # a rotation starter
            w = np.array([np.exp(-(day - x[0]) / 25) for x in rel])
            cats = np.array([x[3] for x in rel])
            n = w.sum()
            age = np.array([day - x[0] for x in log])
            pit = np.array([x[1] for x in log])
            yest, two = bool((age == 1).any()), bool((age == 2).any())
            X.append(np.array([np.log(n + .3), yest, yest and two, pit[age <= 3].sum() / 25,
                               (w[cats == 4].sum() + .05) / (n + 1), (w[cats == 1].sum() + .2) / (n + 1),
                               np.dot(w, [min(x[4], 15) for x in rel]) / n / 4 if len(rel) else 3.0,
                               starts / len(rec), (age.min() > 6) * 1.0, 0.0,
                               any(x[2] and day - x[0] <= 3 for x in log) * 1.0]))
            ids.append(p)
        X = np.array(X, float)
        if len(ids) > MAX_POOL:
            keep = np.r_[0, 1 + np.argsort(-X[1:, 0], kind="stable")[:MAX_POOL - 1]]
            ids, X = [ids[k] for k in keep], X[keep]
        return ids, X

    @staticmethod
    def weights(X, beta):
        """Entry weights (relievers, CATS); beta is (CATS, NF)."""
        s = X @ np.asarray(beta).T
        w = np.exp(s - s.max(0))
        assert w.shape[1] == CATS
        return w
