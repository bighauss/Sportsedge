"""Pitch-level Statcast families summed per player and day. PAPER / 0u, research only.

    python -m research.mlb_pa_sim.pitches --data DIR --seasons 2021 2022 ...

Our own pitch-quality score is a small boosted-tree model written in numpy. The pitches of season Y are scored
by trees fitted on season Y-1 only. (2021 has no earlier file: its pitches are scored by trees fitted on 2021 and
are only ever used as history for 2022 and later games.) Savant's per-ball expected values are taken as published
for that ball; season-level Savant tables are never read. Statcast data is MLBAM's: personal, non-commercial use.
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

GROUPS = {"FF": 0, "FA": 0, "SI": 1, "FC": 2, "SL": 3, "SV": 3, "ST": 4, "CU": 5, "KC": 5, "CS": 5, "CH": 6, "FS": 6,
          "FO": 6, "SC": 6}
NG = 7
WHIFF = ("swinging_strike", "swinging_strike_blocked", "missed_bunt")
SWING = WHIFF + ("foul", "foul_tip", "hit_into_play", "foul_bunt", "bunt_foul_tip")
BALL = ("ball", "blocked_ball", "hit_by_pitch", "automatic_ball", "pitchout")
RAW = ["game_pk", "game_type", "batter", "pitcher", "description", "pitch_type", "release_speed", "pfx_x", "pfx_z",
       "release_extension", "release_spin_rate", "release_pos_x", "release_pos_z", "plate_x", "plate_z", "sz_top",
       "sz_bot", "stand", "p_throws", "delta_run_exp", "launch_speed", "launch_angle",
       "estimated_ba_using_speedangle", "estimated_slg_using_speedangle", "estimated_woba_using_speedangle"]
STUFF = ("velo", "velo_gap", "move_x", "move_z", "ext", "spin", "rel_x", "rel_z", "group", "same")
LOCATION = ("loc_x", "loc_z", "group", "same")


class Trees:
    """Least-squares boosted trees on binned features. Every tree is a full binary tree of fixed depth."""

    def __init__(self, depth=5, rounds=60, rate=.15, bins=32, leaf=400.0):
        self.depth, self.rounds, self.rate, self.bins, self.leaf = depth, rounds, rate, bins, leaf

    def _bin(self, X):
        return np.stack([np.searchsorted(e, X[:, j], side="right") for j, e in enumerate(self.edges)], 1)

    def fit(self, X, y):
        q = np.linspace(0, 1, self.bins + 1)[1:-1]
        self.edges = [np.unique(np.quantile(X[:, j], q)) for j in range(X.shape[1])]
        B, (n, F), nb = self._bin(X), X.shape, self.bins
        self.base, self.trees = float(y.mean()), []
        r = y - self.base
        for _ in range(self.rounds):
            node, tree = np.zeros(n, int), []
            for d in range(self.depth):
                k = 1 << d
                best, f, cut = np.full(k, 0.0), np.zeros(k, int), np.full(k, nb)
                for j in range(F):
                    key = node * nb + B[:, j]
                    s = np.bincount(key, r, k * nb).reshape(k, nb).cumsum(1)
                    c = np.bincount(key, minlength=k * nb).reshape(k, nb).cumsum(1)
                    S, C = s[:, -1:], c[:, -1:]
                    gain = s ** 2 / (c + self.leaf) + (S - s) ** 2 / (C - c + self.leaf) - S ** 2 / (C + self.leaf)
                    i = gain.argmax(1)
                    g = gain[np.arange(k), i]
                    better = g > best
                    best[better], f[better], cut[better] = g[better], j, i[better]
                tree.append((f, cut))
                node = 2 * node + (B[np.arange(n), f[node]] > cut[node])
            m = 1 << self.depth
            v = self.rate * np.bincount(node, r, m) / (np.bincount(node, minlength=m) + self.leaf)
            self.trees.append((tree, v))
            r = r - v[node]
        return self

    def predict(self, X):
        B, at = self._bin(X), np.arange(len(X))
        out = np.full(len(X), self.base)
        for tree, v in self.trees:
            node = np.zeros(len(X), int)
            for f, cut in tree:
                node = 2 * node + (B[at, f[node]] > cut[node])
            out += v[node]
        return out


def features(d):
    """Physical and location features, mirrored so every pitcher throws right-handed."""
    left = (d.p_throws == "L").to_numpy()
    m = np.where(left, -1.0, 1.0)
    g = d.pitch_type.map(GROUPS)
    fb = d.release_speed.where(g <= 1)
    own = fb.groupby([d.game_pk, d.pitcher]).transform("mean").fillna(d.release_speed + 5)
    return pd.DataFrame({"velo": d.release_speed, "velo_gap": own - d.release_speed, "move_x": d.pfx_x * m, "move_z": d.pfx_z,
                         "ext": d.release_extension.fillna(6.4), "spin": d.release_spin_rate.fillna(2250),
                         "rel_x": d.release_pos_x * m, "rel_z": d.release_pos_z, "group": g,
                         "same": (d.stand == d.p_throws) * 1.0, "loc_x": d.plate_x * np.where(d.stand == "L", -1.0, 1.0),
                         "loc_z": (d.plate_z - d.sz_bot) / (d.sz_top - d.sz_bot).clip(lower=.5)})


def read(data, season):
    d = pd.read_parquet(os.path.join(data, f"mlb_statcast_{season}.parquet"), columns=RAW)
    d = d[d.game_type.isin(list("RFDLW")) & d.pitch_type.isin(GROUPS)]
    d = d.dropna(subset=["release_speed", "pfx_x", "pfx_z", "plate_x", "plate_z", "sz_top", "sz_bot", "release_pos_x",
                         "release_pos_z", "delta_run_exp"]).reset_index(drop=True)
    return pd.concat([d, features(d)], axis=1)


def targets(d):
    """Swinging strike per pitch and the pitch's run value with batted balls at their expected value."""
    whiff = d.description.isin(WHIFF).to_numpy() * 1.0
    rv = d.delta_run_exp.to_numpy(float).copy()
    x = d.estimated_woba_using_speedangle.to_numpy(float)
    hit = (d.description == "hit_into_play").to_numpy() & np.isfinite(x)
    if hit.any():
        a, b = np.polyfit(x[hit], rv[hit], 1)
        rv[hit] = a * x[hit] + b
    return whiff, np.clip(rv, -1, 1.5)


MODELS = {"stuff_whiff": (STUFF, 0), "stuff_rv": (STUFF, 1), "loc_whiff": (LOCATION, 0), "loc_rv": (LOCATION, 1),
          "loc_ball": (LOCATION, 2)}


def train(d, rows=250_000, seed=7, **kw):
    if len(d) > rows:
        d = d.iloc[np.sort(np.random.default_rng(seed).choice(len(d), rows, replace=False))]
    y = (*targets(d), d.description.isin(BALL).to_numpy() * 1.0)
    return {k: Trees(**kw).fit(d[list(f)].to_numpy(float), y[t]) for k, (f, t) in MODELS.items()}


def daily(d, models, day_of):
    """Sums per (day, player): {'pit': frame, 'bat': frame}. day_of: game -> last day of play."""
    x = pd.DataFrame({"day": d.game_pk.map(day_of), "pit": d.pitcher, "bat": d.batter, "n": 1.0})
    for k, (f, _) in MODELS.items():
        x[k] = models[k].predict(d[list(f)].to_numpy(float))
    zone = (d.loc_z.between(0, 1) & (d.plate_x.abs() <= .83)).to_numpy()
    swing, whiff = d.description.isin(SWING).to_numpy(), d.description.isin(WHIFF).to_numpy()
    x["swing"], x["whiff"], x["called"] = swing * 1.0, whiff * 1.0, (d.description == "called_strike") * 1.0
    x["out_zone"], x["chase"] = ~zone * 1.0, (swing & ~zone) * 1.0
    bip = (d.description == "hit_into_play").to_numpy() & d.estimated_woba_using_speedangle.notna().to_numpy()
    x["bip"] = bip * 1.0
    for k, c in (("xba", "estimated_ba_using_speedangle"), ("xslg", "estimated_slg_using_speedangle"),
                 ("xwoba", "estimated_woba_using_speedangle")):
        x[k] = np.where(bip, d[c].fillna(0), 0.0)
    ev, la = d.launch_speed.fillna(88).to_numpy(), d.launch_angle.fillna(12).to_numpy()
    x["ev"], x["hard"] = np.where(bip, ev, 0), bip & (ev >= 95)
    x["barrel"], x["fly"] = bip & (ev >= 98) & (la >= 24) & (la <= 33), bip & (la >= 20)
    fb = (d.group <= 1).to_numpy()
    x["fb"], x["fb_velo"] = fb * 1.0, np.where(fb, d.velo, 0.0)
    for g in range(NG):
        m = (d.group == g).to_numpy()
        x[f"n{g}"], x[f"swing{g}"], x[f"whiff{g}"], x[f"bip{g}"] = m * 1.0, m & swing, m & whiff, m & bip
        x[f"xwoba{g}"] = np.where(m, x.xwoba, 0)
    x = x.dropna(subset=["day"])
    cols = [c for c in x if c not in ("day", "pit", "bat")]
    x[cols] = x[cols].astype(float)
    return {w: x.groupby(["day", w])[cols].sum().reset_index().rename(columns={w: "player"}) for w in ("pit", "bat")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", required=True)
    a = ap.parse_args()
    from .frame import day_number
    models = None
    for y in a.seasons:
        d = read(a.data, y)
        g = pd.read_parquet(os.path.join(a.data, "derived", f"games_{y}.parquet"))
        day_of = dict(zip(g.game_pk, np.maximum(day_number(g.game_date), day_number(g.final_date))))
        if models is None:
            p = os.path.join(a.data, f"mlb_statcast_{y - 1}.parquet")
            models = train(read(a.data, y - 1) if os.path.exists(p) else d)
        for w, t in daily(d, models, day_of).items():
            t.to_parquet(os.path.join(a.data, "derived", f"pitch_{w}_{y}.parquet"), index=False)
        models = train(d)
        print(y, "ok", flush=True)


if __name__ == "__main__":
    main()
