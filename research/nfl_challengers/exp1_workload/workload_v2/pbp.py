"""Team volume means from play-by-play — the incumbent's own
construction (PbpFeatures.team_rates in player_model.py), recomputed
independently from the same files the incumbent reads:
~/workspace/sportsedge/nfl_projection_layer_20261203/data/
play_by_play_{2025,2026}.csv.gz, cut strictly before the target week.

Both the challenger and the incumbent-replica baseline receive their
team volume means from here, so the validation isolates the workload
layer (share estimation, role states, volume dispersion) rather than
the team-rate layer. Where the PIT PBP sample is thin (< 200 plays,
e.g. Week 1), callers fall back to trailing stats means.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

LAYER_DATA = (Path.home() / "workspace/sportsedge/"
              "nfl_projection_layer_20261203/data")
USECOLS = {"season", "week", "posteam", "play_type", "sack"}


class PbpRates:
    def __init__(self, seasons=(2025, 2026)):
        frames = []
        for s in seasons:
            p = LAYER_DATA / f"play_by_play_{s}.csv.gz"
            if p.exists():
                d = pd.read_csv(p, low_memory=False,
                                usecols=lambda c: c in USECOLS)
                frames.append(d)
        self.pbp = (pd.concat(frames, ignore_index=True)
                    if frames else pd.DataFrame())

    def team_rates(self, season, week, team):
        """PIT rates over all loaded seasons before (season, week) —
        the incumbent's _pit cut."""
        d = self.pbp[(self.pbp.season < season)
                     | ((self.pbp.season == season)
                        & (self.pbp.week < week))]
        mine = d[d.posteam == team]
        plays = mine[mine.play_type.isin(["pass", "run"])]
        n = len(plays)
        if n == 0:
            return None
        passes = plays[plays.play_type == "pass"]
        sacks = float(passes["sack"].fillna(0).sum()) \
            if "sack" in passes else 0.0
        # games played in the PIT window (distinct season-week pairs
        # in which the team appears on either side is approximated by
        # its offensive weeks)
        weeks = mine[["season", "week"]].drop_duplicates()
        n_games = max(len(weeks), 1)
        return {"n_plays": n, "n_games": n_games,
                "plays_per_game": n / n_games,
                "pass_share": len(passes) / n,
                "rush_share": 1 - len(passes) / n,
                "sack_rate_on_dropbacks": sacks / max(len(passes), 1)}

    def volume_means(self, season, week, team, fallback):
        """{carries, attempts} means in the incumbent's construction;
        fallback: {stat: trailing-stats mean} used per-stat when the
        PBP sample is missing/thin."""
        r = self.team_rates(season, week, team)
        out = {}
        if r is not None and r["n_plays"] >= 200:
            pace = r["plays_per_game"]
            out["carries"] = pace * r["rush_share"]
            out["attempts"] = (pace * r["pass_share"]
                               * (1 - r["sack_rate_on_dropbacks"]))
        for stat in ("carries", "attempts"):
            out.setdefault(stat, fallback.get(stat, 0.0))
        return out
