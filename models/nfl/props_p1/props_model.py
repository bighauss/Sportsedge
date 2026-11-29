"""NFL player prop projections P1 (PAPER). Usage EWMA over prior games only, shrunk to position
mean; distribution = empirical actual/projection ratio fitted on earlier seasons.

Tuned on 2024 only: HL = 8 games, K = 1 pseudo-game (set by the caller; module defaults below
were the first untuned try). QBs: history restricted to games with offense_pct >= 0.5.
Data: nfl/research/data/player_compact/part_*.csv @ fede8d7.
"""
import csv, math, json
from collections import defaultdict
import numpy as np
STATS = ["receiving_yards", "receptions", "rushing_yards", "passing_yards", "passing_tds", "targets", "carries", "attempts", "completions"]
HL, K = 4.0, 3.0   # half-life in games; shrink pseudo-games (tuned: 8, 1)

def load(p="players.csv"):
    rows = []
    for r in csv.DictReader(open(p)):
        if r["receptions"] == "" and r["carries"] == "" and r["attempts"] == "":
            continue
        g = {k: r[k] for k in ("player_id", "player_name", "team", "position", "opponent_team")}
        g["season"], g["week"] = int(r["season"]), int(r["week"])
        g["pct"] = float(r["offense_pct"] or 0)
        for s in STATS:
            g[s] = float(r[s]) if r[s] not in ("", None) else 0.0
        rows.append(g)
    rows.sort(key=lambda g: (g["season"], g["week"]))
    return rows

def key(g): return g["season"] * 100 + g["week"]

class History:
    def __init__(self, rows):
        self.by = defaultdict(list)
        for g in rows: self.by[g["player_id"]].append(g)
        self.rows = rows
    def pos_means(self, before):
        acc = defaultdict(lambda: defaultdict(list))
        for g in self.rows:
            if key(g) < before and key(g) >= before - 200:
                for s in STATS: acc[g["position"]][s].append(g[s])
        return {p: {s: float(np.mean(v)) for s, v in d.items()} for p, d in acc.items()}
    def project(self, pid, pos, before, pm, min_pct=0.0):
        games = [g for g in self.by.get(pid, []) if key(g) < before and g["pct"] >= min_pct][-16:]
        out = {}
        n_eff = 0.0
        if games:
            w = np.array([0.5 ** ((len(games) - 1 - i) / HL) for i in range(len(games))])
            n_eff = float(w.sum())
        for s in STATS:
            prior = pm.get(pos, {}).get(s, 0.0)
            if games:
                v = np.array([g[s] for g in games]); m = float((w * v).sum() / w.sum())
                out[s] = (n_eff * m + K * prior) / (n_eff + K)
            else:
                out[s] = prior
        out["n_games"] = len(games)
        return out

def walk(rows, seasons):
    H = History(rows); res = []
    weeks = sorted({key(g) for g in rows if g["season"] in seasons})
    for wk in weeks:
        pm = H.pos_means(wk)
        for g in [x for x in rows if key(x) == wk]:
            p = H.project(g["player_id"], g["position"], wk, pm)
            if p["n_games"] >= 3:
                res.append((g, p))
    return res
