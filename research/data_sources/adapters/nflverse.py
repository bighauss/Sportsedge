"""nflverse-data release loaders (CC-BY-4.0; github.com/nflverse/nflverse-data).

as-of notes (measured on 2025 files):
* injuries: weekly *final* game-status report rows; no publication timestamp in the
  file.  Final reports are published before kickoff (Fri for Sun games), so the
  row is treated as available at scheduled kickoff minus nothing -> asof_basis =
  "scheduled_start_assumed".  Verify against archived timestamps before trusting.
* depth_charts: ``dt`` is a UTC pull timestamp (221 distinct pulls in 2025) ->
  usable as-of; keep only pulls strictly before kickoff.
* games.parquet: schedule + result + one unattributed betting line.  The loader
  splits PREGAME columns (schedule, venue, roof/surface, rest, coaches, referee)
  from RESULT columns (scores) used only for grading.  ``temp``/``wind`` are
  game-time observations, not forecasts (small leakage) and ``away_qb_*``/
  ``home_qb_*`` are the starters who actually played (leakage for pregame use):
  both are dropped from the pregame frame.  Betting columns are dropped here (odds
  live in research/odds_sources)."""
from __future__ import annotations
import pandas as pd
from ._base import REL, finish, utc, pregame_only

D = REL / "nflverse_nflverse-data"
BETTING = ["away_moneyline", "home_moneyline", "spread_line", "away_spread_odds", "home_spread_odds", "total_line",
           "under_odds", "over_odds"]
RESULT = ["away_score", "home_score", "result", "total", "overtime"]
LEAKY_PREGAME = ["temp", "wind", "away_qb_id", "home_qb_id", "away_qb_name", "home_qb_name"]


def kickoff_utc(g):
    # nflverse gameday/gametime are US/Eastern local
    return utc(g["gameday"].astype(str) + " " + g["gametime"].fillna("13:00").astype(str), tz="America/New_York")


def load_games(path=None, part="pregame"):
    g = pd.read_parquet(path or D / "schedules" / "games.parquet")
    g["kickoff_utc"] = kickoff_utc(g)
    if part == "pregame":
        g = g.drop(columns=BETTING + RESULT + LEAKY_PREGAME, errors="ignore")
        return finish(g, "nflverse_games", "NFL", g["kickoff_utc"], "scheduled_start_assumed")
    if part == "results":
        keep = ["game_id", "season", "game_type", "week", "kickoff_utc", "away_team", "home_team"] + RESULT
        g = g[g.home_score.notna()][keep]
        return finish(g, "nflverse_games", "NFL", None, "none")
    raise ValueError(part)


def load_injuries(path, games=None):
    i = pd.read_parquet(path)
    games = load_games(part="pregame") if games is None else games
    key = games[["season", "week", "game_type", "home_team", "away_team", "game_id", "kickoff_utc"]]
    a = i.merge(key.rename(columns={"home_team": "team"}).drop(columns="away_team"), on=["season", "week", "game_type", "team"], how="left")
    b = i.merge(key.rename(columns={"away_team": "team"}).drop(columns="home_team"), on=["season", "week", "game_type", "team"], how="left")
    a["game_id"] = a["game_id"].fillna(b["game_id"])
    a["kickoff_utc"] = a["kickoff_utc"].fillna(b["kickoff_utc"])
    return finish(a, "nflverse_injuries", "NFL", a["kickoff_utc"], "scheduled_start_assumed")


def load_depth_charts(path, games=None):
    d = pd.read_parquet(path)
    d["pulled_utc"] = utc(d["dt"])
    return finish(d, "nflverse_depth_charts", "NFL", d["pulled_utc"], "source_timestamp")


def latest_depth_before(depth, kickoff_by_team):
    """For each (team, kickoff_utc) pick the most recent depth-chart pull strictly before kickoff."""
    out = []
    for (team, ko), _ in kickoff_by_team.groupby(["team", "kickoff_utc"]):
        p = depth[(depth.team == team) & (depth.pulled_utc < ko)]
        if len(p):
            last = p.pulled_utc.max()
            out.append(p[p.pulled_utc == last].assign(kickoff_utc=ko))
    return pd.concat(out, ignore_index=True) if out else depth.iloc[:0]
