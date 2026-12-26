#!/usr/bin/env python3
"""Evaluate PBP feature families as R2 covariates (research, PAPER / 0u). See PREREG.md.

usage: python3 evaluate.py DATA_DIR --split dev|holdout OUT.json
The holdout split (2025) is run once, after the dev run is committed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "nfl" / "game_model_r2"))
import features as F  # noqa: E402
import nfl_game_model as G  # noqa: E402

# Copy of models/nfl/runit_nfl.py R2_CFG (that module is not imported, to avoid its side deps);
# test_features.py asserts the two stay equal.
R2_CFG = {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
SPLITS = {"dev": (2022, 2024), "holdout": (2025, 2025)}
HYPOTHESES = {"EDSR": ["EDSR"], "PROE": ["PROE"], "EXPL": ["EXPL"], "RZ": ["RZ"],
              "ALL": ["EDSR", "PROE", "EXPL", "RZ"]}
B, SEED = 2000, 20261226


class PBPModel(G.Model):
    """R2 plus z-scored PBP covariates (z computed on each fit's training rows)."""

    def __init__(self, cfg, feats, families):
        super().__init__(cfg)
        self.pbp, self.families = feats, families

    def _raw(self, g, side):
        opp = "away" if side == "home" else "home"
        return F.covariates(self.pbp, g["game_id"], g[side + "_team"], g[opp + "_team"], self.families)

    def _feats(self, g, side, teams):
        base = super()._feats(g, side, teams)
        z = [0.0 if v is None else (v - m) / s for v, m, s in zip(self._raw(g, side), self.zm, self.zs)]
        return np.concatenate([base, np.array(z)])

    def fit(self, train, asof_day):
        cols = list(zip(*[self._raw(g, sd) for g in train for sd in ("home", "away")]))
        self.zm, self.zs = [], []
        for c in cols:
            v = np.array([x for x in c if x is not None], float)
            m = float(v.mean()) if len(v) else 0.0
            s = float(v.std()) if len(v) > 1 and v.std() > 1e-12 else 1.0
            self.zm.append(m)
            self.zs.append(s)
        return super().fit(train, asof_day)


def walk_forward(games, make_model, start_season, end_season, history_seasons=3):
    """Same schedule/training rule as nfl_game_model.walk_forward, with a model factory."""
    for g in games:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    out = []
    weeks = sorted({(g["season"], g["week"]) for g in games if start_season <= g["season"] <= end_season})
    for (s, wk) in weeks:
        slate = [g for g in games if g["season"] == s and g["week"] == wk]
        first = min(g["day"] for g in slate)
        train = [g for g in games if g["day"] < first and g["season"] >= s - history_seasons]
        m = make_model().fit(train, first)
        for g in slate:
            p = m.project(g)
            if p:
                out.append((g, p))
    return out


def errors(pairs):
    """{game_id: (abs err home, abs err away, abs err margin, abs err total)}"""
    return {g["game_id"]: (abs(g["home_score"] - p["home"]), abs(g["away_score"] - p["away"]),
                           abs((g["home_score"] - g["away_score"]) - p["margin"]),
                           abs((g["home_score"] + g["away_score"]) - p["total"])) for g, p in pairs}


def compare(base, cand, b=B, seed=SEED):
    """Game-clustered bootstrap of delta = MAE(base) - MAE(cand) for team/margin/total."""
    ids = sorted(set(base) & set(cand))
    eb = np.array([base[i] for i in ids])
    ec = np.array([cand[i] for i in ids])
    d = eb - ec  # per game: [home, away, margin, total]; team MAE = mean of home & away columns
    per = {"team_score": d[:, :2].mean(axis=1), "margin": d[:, 2], "total": d[:, 3]}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(ids), size=(b, len(ids)))
    out = {"n_games": len(ids)}
    for k, v in per.items():
        boot = v[idx].mean(axis=1)
        p = max(1.0 / b, min(1.0, 2 * min(np.mean(boot <= 0), np.mean(boot >= 0))))
        mae_b = float(eb[:, :2].mean()) if k == "team_score" else float(eb[:, 2 if k == "margin" else 3].mean())
        mae_c = float(ec[:, :2].mean()) if k == "team_score" else float(ec[:, 2 if k == "margin" else 3].mean())
        out[k] = {"mae_r2": mae_b, "mae_cand": mae_c, "delta": float(v.mean()),
                  "ci95": [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))], "p": float(p)}
    return out


def holm(pvals):
    """Holm step-down adjusted p-values for a {name: p} dict."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, run, adj = len(items), 0.0, {}
    for i, (k, p) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        adj[k] = run
    return adj


def build(data_dir):
    F.verify_manifest(data_dir)
    plays = F.load_plays(sorted(Path(data_dir).glob("play_by_play_*.parquet")))
    feats = F.rolling_features(F.team_game_counts(plays))
    games = [g for g in G.qb_change_flags(G.load(Path(data_dir) / "games.csv")) if 2019 <= g["season"] <= 2025]
    return games, feats


def run(data_dir, split):
    games, feats = build(data_dir)
    lo, hi = SPLITS[split]
    base_pairs = walk_forward(games, lambda: G.Model(R2_CFG), lo, hi)
    base = errors(base_pairs)
    res = {"split": split, "seasons": [lo, hi], "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
           "feature_coverage": sum(1 for g, _ in base_pairs
                                   if (g["game_id"], g["home_team"]) in feats) / max(1, len(base_pairs)),
           "hypotheses": {}, "ablation_vs_all": {}}
    cand = {}
    for h, fams in HYPOTHESES.items():
        cand[h] = errors(walk_forward(games, lambda f=fams: PBPModel(R2_CFG, feats, f), lo, hi))
        res["hypotheses"][h] = compare(base, cand[h])
    adj = holm({h: r["team_score"]["p"] for h, r in res["hypotheses"].items()})
    for h, r in res["hypotheses"].items():
        t = r["team_score"]
        r["holm_p_team_score"] = adj[h]
        r["adopt_candidate"] = bool(t["delta"] > 0 and adj[h] < 0.05 and t["ci95"][0] > 0)
    for fam in HYPOTHESES["ALL"]:
        rest = [f for f in HYPOTHESES["ALL"] if f != fam]
        minus = errors(walk_forward(games, lambda f=rest: PBPModel(R2_CFG, feats, f), lo, hi))
        # delta > 0 means ALL is better than ALL-minus-family, i.e. the family helps.
        res["ablation_vs_all"][fam] = compare(minus, cand["ALL"])
    res["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--split", choices=sorted(SPLITS), required=True)
    ap.add_argument("out")
    a = ap.parse_args()
    r = run(a.data_dir, a.split)
    Path(a.out).write_text(json.dumps(r, indent=2) + "\n")
    for h, x in r["hypotheses"].items():
        t = x["team_score"]
        print(f"{h:5s} n={x['n_games']} team d={t['delta']:+.4f} ci={t['ci95'][0]:+.4f},{t['ci95'][1]:+.4f} "
              f"holm_p={x['holm_p_team_score']:.4f} margin d={x['margin']['delta']:+.4f} "
              f"total d={x['total']['delta']:+.4f} adopt={x['adopt_candidate']}")
