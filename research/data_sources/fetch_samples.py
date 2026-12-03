"""Download small real samples of candidate model-input sources into
$DATA_SOURCES_ROOT/raw (OUTSIDE the repo).  GitHub content comes through the
authenticated `gh` CLI (releases / contents API), not page scraping; non-GitHub
hosts go through odds_sources.polite_fetch (robots.txt check, throttle, cache,
fetch log).  Idempotent: existing files are skipped."""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(os.environ.get("DATA_SOURCES_ROOT", "/workspace/data_sources"))
RAW = ROOT / "raw"

RELEASES = [  # (repo, tag, asset pattern)
    ("nflverse/nflverse-data", "injuries", "injuries_2025.parquet"),
    ("nflverse/nflverse-data", "depth_charts", "depth_charts_2025.parquet"),
    ("nflverse/nflverse-data", "snap_counts", "snap_counts_2025.parquet"),
    ("nflverse/nflverse-data", "officials", "officials.parquet"),
    ("nflverse/nflverse-data", "weekly_rosters", "roster_weekly_2025.parquet"),
    ("nflverse/nflverse-data", "ftn_charting", "ftn_charting_2025.parquet"),
    ("nflverse/nflverse-data", "schedules", "games.parquet"),
    ("sportsdataverse/sportsdataverse-data", "cfb_team_portal", "cfb_team_portal_*.parquet"),
    ("sportsdataverse/sportsdataverse-data", "nba_stats_injury_report", "injury_report_2025.parquet"),
    ("sportsdataverse/sportsdataverse-data", "mlb_parks", "mlb_park_dimensions.parquet"),
    ("sportsdataverse/sportsdataverse-data", "mlb_schedules", "mlb_schedule_2025.parquet"),
    ("sportsdataverse/sportsdataverse-data", "nhl_pregame_snapshots", "nhl_pregame_snapshots_2027.parquet"),
    ("array-carpenter/golfastr", "holes", "holes_2025.parquet"),
    ("array-carpenter/golfastr", "leaderboards", "leaderboards_2025.parquet"),
    ("array-carpenter/golfastr", "schedules", "schedule_2025.parquet"),
    ("array-carpenter/golfastr", "skill_ratings", "skill_ratings_latest.parquet"),
    ("array-carpenter/golfastr", "skill_ratings", "skill_ratings.parquet"),
]
CONTENTS = [  # (repo, path)
    ("sportsdataverse/cfbfastR-data", "betting/csv/cfb_line_odds.csv.gz"),
    ("sportsdataverse/cfbfastR-data", "schedules/cfb_games_info.csv"),
    ("sportsdataverse/hoopR-mbb-data", "mbb/schedules/parquet/mbb_schedule_2026.parquet"),
    ("sportsdataverse/hoopR-mbb-data", "mbb/team_box/parquet/team_box_2026.parquet"),
    ("sportsdataverse/hoopR-mbb-data", "mbb/player_box/parquet/player_box_2026.parquet"),
    ("sportsdataverse/hoopR-mbb-data", "torvik/README.md"),
    ("sportsdataverse/hoopR-mbb-data", "torvik/2026_team_results.csv"),
    ("sportsdataverse/hoopR-mbb-data", "torvik/manifest.json"),
    ("chadwickbureau/register", "data/people-0.csv"),
    ("chadwickbureau/retrosheet", "gamelog/GL2024.TXT"),
    ("lbenz730/ncaahoopR_data", "README.md"),
]
WEB = [  # public no-key endpoints (robots-checked by polite_fetch)
    "https://statsapi.mlb.com/api/v1/schedule?sportId=1&date=2025-06-01&hydrate=probablePitcher,weather,venue",
    "https://api-web.nhle.com/v1/schedule/2026-01-21",
    "https://archive-api.open-meteo.com/v1/archive?latitude=39.049&longitude=-94.484&start_date=2025-09-07&end_date=2025-09-07&hourly=temperature_2m,wind_speed_10m,precipitation",
    "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries",
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries",
]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    return r.returncode, r.stdout, r.stderr.decode()[:300]


def main():
    log = []
    for repo, tag, pat in RELEASES:
        d = RAW / "gh_release" / repo.replace("/", "_") / tag
        d.mkdir(parents=True, exist_ok=True)
        if any(d.glob(pat)):
            continue
        rc, _, err = run(["gh", "release", "download", tag, "-R", repo, "-p", pat, "-D", str(d), "--skip-existing"])
        log.append({"repo": repo, "tag": tag, "asset": pat, "rc": rc, "err": err})
        print(repo, tag, pat, rc, err[:120], flush=True)
    for repo, path in CONTENTS:
        out = RAW / "gh_contents" / repo.replace("/", "_") / path
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        rc, body, err = run(["gh", "api", f"repos/{repo}/contents/{path}", "-H", "Accept: application/vnd.github.raw"])
        if rc == 0:
            out.write_bytes(body)
        log.append({"repo": repo, "path": path, "rc": rc, "bytes": len(body), "err": err})
        print(repo, path, rc, len(body), err[:120], flush=True)
    os.environ["ODDS_DATA_ROOT"] = str(ROOT)   # polite_fetch reads this at import
    from research.odds_sources import polite_fetch
    for u in WEB:
        r = polite_fetch.get(u, delay=2.0)
        st = r.get("status") if isinstance(r, dict) else getattr(r, "status", r)
        log.append({"url": u, "result": str(st)[:80]})
        print(u, str(st)[:80], flush=True)
    (ROOT / "notes" / "fetch_samples_log.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
