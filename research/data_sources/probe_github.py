"""Record GitHub metadata (licence, freshness, size, latest release) for candidate
data repos via the authenticated `gh api` (no scraping).  Output is cached in
$DATA_SOURCES_ROOT/notes/github_meta.json."""
from __future__ import annotations
import json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("DATA_SOURCES_ROOT", "/workspace/data_sources"))
CANDIDATES = {
    "PGA": ["array-carpenter/golfastr", "cran/golfastr"],
    "CBB": ["sportsdataverse/hoopR-mbb-data", "sportsdataverse/hoopR", "lbenz730/ncaahoopR", "lbenz730/ncaahoopR_data",
            "lbenz730/NCAA_Hoops_Play_By_Play", "sportsdataverse/sportsdataverse-data", "andreweatherman/toRvik",
            "CFBD/cbbd-python", "sportsdataverse/wehoop-wbb-data"],
    "NFL": ["nflverse/nflverse-data", "nflverse/nfldata", "nflverse/nflreadpy", "nflverse/ngs-data", "nflverse/nflverse-pbp",
            "nflverse/nflverse-rosters"],
    "CFB": ["sportsdataverse/cfbfastR-data", "sportsdataverse/cfbfastR", "CFBD/cfbd-python"],
    "MLB": ["chadwickbureau/register", "chadwickbureau/retrosheet", "chadwickbureau/baseballdatabank", "chadwickbureau/retrosplits",
            "jldbc/pybaseball", "toddrob99/MLB-StatsAPI", "droher/boxball"],
    "NBA": ["shufinskiy/nba_data", "swar/nba_api", "sportsdataverse/hoopR-nba-data"],
    "NHL": ["danmorse314/hockeyR-data", "HarryShomer/Hockey-Scraper", "Zmalski/NHL-API-Reference", "sportsdataverse/fastRhockey-data"],
    "WEATHER": ["meteostat/meteostat-python", "open-meteo/open-meteo"],
}


def gh(path):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if r.returncode:
        return {"_error": (r.stderr or r.stdout).strip()[:200]}
    return json.loads(r.stdout)


def main():
    out = {}
    for sport, repos in CANDIDATES.items():
        for full in repos:
            m = gh(f"repos/{full}")
            if "_error" in m:
                out[full] = {"sport": sport, "error": m["_error"]}
                continue
            rel = gh(f"repos/{full}/releases?per_page=100")
            rels = rel if isinstance(rel, list) else []
            out[full] = {"sport": sport, "license": (m.get("license") or {}).get("spdx_id"), "pushed_at": m.get("pushed_at"),
                         "updated_at": m.get("updated_at"), "size_kb": m.get("size"), "stars": m.get("stargazers_count"),
                         "archived": m.get("archived"), "default_branch": m.get("default_branch"), "description": m.get("description"),
                         "n_releases": len(rels), "release_tags": [r["tag_name"] for r in rels][:60],
                         "latest_release_assets_updated": max((a["updated_at"] for r in rels for a in r.get("assets", [])), default=None)}
            time.sleep(0.5)
            print(full, out[full].get("license"), out[full].get("pushed_at"), out[full].get("n_releases"), flush=True)
    (ROOT / "notes").mkdir(parents=True, exist_ok=True)
    (ROOT / "notes" / "github_meta.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
