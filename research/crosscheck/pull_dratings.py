#!/usr/bin/env python3
"""DRatings predictions puller (cross-check only — never a pricing input).

Fetches the public DRatings predictor index pages for NCAA basketball,
NCAA football and NFL. Each page lists upcoming games with win probabilities
and predicted scores. Saves one dated CSV per sport plus a single JSON
receipt (sha256 per file, pull time America/Chicago), mirroring the Torvik
morning pull discipline.

Usage: python pull_dratings.py [YYYY-MM-DD]   (default: today, America/Chicago)
Output: lane_intakes/dratings/<date>_cbb.csv, <date>_cfb.csv, <date>_nfl.csv, <date>.json
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

PAGES = {
    "cbb": "https://www.dratings.com/predictor/ncaa-basketball-predictions/",
    "cfb": "https://www.dratings.com/predictor/ncaa-football-predictions/",
    "nfl": "https://www.dratings.com/predictor/nfl-football-predictions/",
}
OUT_DIR = Path(__file__).resolve().parent.parent / "lane_intakes" / "dratings"
CT = ZoneInfo("America/Chicago")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (compatible; SportsEdge cross-check pull)"
PCT_RE = re.compile(r"^\d{1,3}\.\d%$")
DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")


TEAMS_RE = re.compile(r"^(.*?) \((\d+-\d+(?:-\d+)?)\) (.*) \((\d+-\d+(?:-\d+)?)\)$")
DT_RE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4})\s+(.+)$")


def parse_games(html: str):
    """DRatings predictor rows (verified Dec 12 2026):
    [0] '12/12/2026 05:30 PM'  (date + time as published; times appear to be UTC)
    [1] 'Old Dominion Monarchs (8-2) George Mason Patriots (8-2)'
    [2] '22.1% 77.9%'  win probabilities (away, home)
    [5] '63.6 72.1'    predicted points (away, home)
    [6] '135.7'        predicted total
    """
    soup = BeautifulSoup(html, "lxml")
    games = []
    for tr in soup.find_all("tr"):
        cells = [c.get_text(separator=" ").strip() for c in tr.find_all(["td", "th"])]
        cells = [re.sub(r"\s+", " ", c) for c in cells]
        if len(cells) < 7:
            continue
        m_dt = DT_RE.match(cells[0])
        m_t = TEAMS_RE.match(cells[1]) if len(cells) > 1 else None
        if not m_dt or not m_t:
            continue
        pcts = cells[2].split(" ") if len(cells) > 2 else []
        pts = cells[5].split(" ") if len(cells) > 5 else []
        games.append({
            "date": m_dt.group(1),
            "time": m_dt.group(2),
            "away_team": m_t.group(1),
            "away_record": m_t.group(2),
            "home_team": m_t.group(3),
            "home_record": m_t.group(4),
            "away_win_pct": pcts[0] if len(pcts) > 0 else "",
            "home_win_pct": pcts[1] if len(pcts) > 1 else "",
            "away_score": pts[0] if len(pts) > 0 else "",
            "home_score": pts[1] if len(pts) > 1 else "",
            "total": cells[6] if len(cells) > 6 else "",
        })
    return games


def main() -> int:
    now_ct = datetime.now(CT)
    date_str = sys.argv[1] if len(sys.argv) > 1 else now_ct.strftime("%Y-%m-%d")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    receipt = {
        "source": "dratings",
        "pulled_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "pull_local_time": now_ct.strftime("%H:%M"),
        "as_of_local_date": date_str,
        "as_of_timezone": "America/Chicago",
        "evidence_state": "verified-by-pull",
        "route": "Owner order Dec 12 2026; cross-check only, not a pricing input",
        "files": {},
    }
    total = 0
    for sport, url in PAGES.items():
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        games = parse_games(html)
        csv_path = OUT_DIR / f"{date_str}_{sport}.csv"
        with csv_path.open("w") as f:
            f.write("date,time,away_team,away_record,home_team,home_record,away_win_pct,home_win_pct,away_score,home_score,total\n")
            for g in games:
                vals = [str(g[k]).replace(",", ";") for k in
                        ["date", "time", "away_team", "away_record", "home_team", "home_record",
                         "away_win_pct", "home_win_pct", "away_score", "home_score", "total"]]
                f.write(",".join(vals) + "\n")
        data = csv_path.read_bytes()
        receipt["files"][sport] = {
            "url": url, "file": csv_path.name, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "game_rows": len(games),
        }
        total += len(games)
        print(f"  {sport}: {len(games)} games")
    if total == 0:
        print("FAIL: no games parsed on any DRatings page")
        return 1
    (OUT_DIR / f"{date_str}.json").write_text(json.dumps(receipt, indent=1))
    print(f"OK dratings {date_str}: {total} games across {len(PAGES)} sports -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
