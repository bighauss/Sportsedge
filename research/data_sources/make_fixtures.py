"""Cut small real excerpts of the cached samples into $DATA_SOURCES_ROOT/fixtures
(OUTSIDE the repo; provider bytes are never committed).  Tests that need them skip
when absent."""
from __future__ import annotations
import glob, shutil
import pandas as pd
from .adapters._base import DATA_ROOT, REL, CON, WEB

FX = DATA_ROOT / "fixtures"


def run():
    FX.mkdir(parents=True, exist_ok=True)
    N = REL / "nflverse_nflverse-data"
    g = pd.read_parquet(N / "schedules" / "games.parquet")
    g = g[g.season == 2025].head(40)
    g.to_parquet(FX / "nfl_games.parquet")
    i = pd.read_parquet(N / "injuries" / "injuries_2025.parquet")
    i[i.week <= 2].to_parquet(FX / "nfl_injuries.parquet")
    d = pd.read_parquet(N / "depth_charts" / "depth_charts_2025.parquet")
    d[d.team.isin(["KC", "BUF"])].to_parquet(FX / "nfl_depth.parquet")
    S = REL / "sportsdataverse_sportsdataverse-data"
    n = pd.read_parquet(S / "nba_stats_injury_report" / "injury_report_2025.parquet")
    n[n.game_date.astype(str) <= "2024-10-25"].to_parquet(FX / "nba_injury.parquet")
    pd.read_parquet(S / "nhl_pregame_snapshots" / "nhl_pregame_snapshots_2027.parquet").to_parquet(FX / "nhl_snap.parquet")
    M = CON / "sportsdataverse_hoopR-mbb-data" / "mbb"
    t = pd.read_parquet(M / "team_box" / "parquet" / "team_box_2026.parquet")
    t[t.team_id.isin(t.team_id.drop_duplicates().head(6))].to_parquet(FX / "mbb_team_box.parquet")
    G = REL / "array-carpenter_golfastr"
    h = pd.read_parquet(G / "holes" / "holes_2025.parquet")
    h[h.tournament_id.isin(h.tournament_id.drop_duplicates().head(3))].to_parquet(FX / "golf_holes.parquet")
    shutil.copy(G / "schedules" / "schedule_2025.parquet", FX / "golf_schedule.parquet")
    for src, dst in ((WEB / "statsapi.mlb.com", "mlb_schedule"), (WEB / "api-web.nhle.com", "nhl_schedule")):
        b = sorted(glob.glob(str(src / "*.body")))[0]
        shutil.copy(b, FX / f"{dst}.json")
        shutil.copy(b.replace(".body", ".meta.json"), FX / f"{dst}.meta.json")
    print("fixtures ->", FX, sorted(p.name for p in FX.iterdir()))


if __name__ == "__main__":
    run()
