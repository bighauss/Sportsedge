#!/usr/bin/env python3
"""V2 fresh holdout: 2026 REG weeks 1-15, specs S1/S2 exactly as PREREG_V2.md. Run once."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import evaluate as E
import features as F
import v2

SPECS = {"S1": (32, "EDSR_YDS_off"), "S2": (10, "OFF3_composite")}
TERM_RIDGE = 100.0
SEASON, LAST_WEEK = 2026, 15


def run(data_dir):
    F.verify_manifest(data_dir)
    F.verify_manifest(data_dir, Path(__file__).with_name("MANIFEST_V2.json"))
    games = v2.load_games(data_dir, SEASON, LAST_WEEK)
    tg, _ = v2.build_feats(data_dir, range(2019, SEASON + 1))
    res = {"started_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "season": SEASON, "weeks": [1, LAST_WEEK],
           "term_ridge": TERM_RIDGE, "specs": {}}
    base_pairs = E.walk_forward(games, lambda: v2.G.Model(E.R2_CFG), SEASON, SEASON)
    base = E.errors(base_pairs)
    res["n_games_r2"] = len(base)
    for name, (window, layout) in SPECS.items():
        feats = F.rolling_features(tg, window, 1.0, F.ALL_STATS)
        res.setdefault("feature_coverage", {})[name] = sum(
            1 for g, _ in base_pairs if (g["game_id"], g["home_team"]) in feats
            and (g["game_id"], g["away_team"]) in feats) / max(1, len(base_pairs))
        cand = E.errors(E.walk_forward(games, lambda f=feats, t=v2.OFFENSE_TERMS[layout]:
                                       v2.TermModel(E.R2_CFG, f, t, TERM_RIDGE), SEASON, SEASON))
        res["specs"][name] = {"window": window, "layout": layout, **E.compare(base, cand)}
    adj = E.holm({k: v["team_score"]["p"] for k, v in res["specs"].items()})
    for k, v in res["specs"].items():
        t = v["team_score"]
        v["holm_p_team_score"] = adj[k]
        v["adopt_candidate"] = bool(t["delta"] > 0 and t["ci95"][0] > 0 and adj[k] < 0.05)
    res["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return res
