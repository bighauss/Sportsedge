#!/usr/bin/env python3
"""Baseball Savant Statcast puller (MLB — DORMANT until March 2027).

Structure-test build only, per owner order Dec 12 2026: verifies the public
Statcast search CSV endpoint answers and parses, saves a small sample
snapshot + JSON receipt, and then stays dormant. No model consumes this.

Usage: python pull_baseballsavant.py [YYYY-MM-DD]  (snapshot label; default today CT)
       Pulls a fixed historical test window (2025-09-28, last day of the
       2025 regular season) so the test is reproducible any time of year.
Output: lane_intakes/baseballsavant/<date>_structure_test.csv + <date>.json
"""
import csv
import hashlib
import io
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TEST_GT, TEST_LT = "2025-09-28", "2025-09-28"
URL = (
    "https://baseballsavant.mlb.com/statcast_search/csv?all=true&hfPT=&hfAB=&hfBBT="
    "&hfPR=&hfZ=&stadium=&hfBBL=&hfNewZones=&hfGT=R%7C&hfC=&hfSea=2025%7C&hfSit="
    "&player_type=pitcher&hfOuts=&opponent=&pitcher_throws=&batter_stands=&hfSA="
    f"&game_date_gt={TEST_GT}&game_date_lt={TEST_LT}&team=&position=&hfRO=&home_road="
    "&hfFlag=&metric_1=&hfInn=&min_pitches=0&min_results=0&group_by=name"
    "&sort_by=pitch_percent&player_event_sort=api_p_release_speed&sort_dir=default&type=details"
)
OUT_DIR = Path(__file__).resolve().parent.parent / "lane_intakes" / "baseballsavant"
CT = ZoneInfo("America/Chicago")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (compatible; SportsEdge cross-check pull)"


def main() -> int:
    now_ct = datetime.now(CT)
    date_str = sys.argv[1] if len(sys.argv) > 1 else now_ct.strftime("%Y-%m-%d")
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()
        last_modified = resp.headers.get("Last-Modified")
    text = raw.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    header = [h.strip().strip('"') for h in rows[0]] if rows else []
    if len(rows) < 100 or "pitch_type" not in header:
        print(f"FAIL: unexpected Statcast response: {len(rows)} rows, header={rows[0][:6] if rows else None}")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / f"{date_str}_structure_test.csv"
    csv_path.write_bytes(raw)
    receipt = {
        "source": "baseballsavant",
        "url": URL,
        "test_window": f"{TEST_GT}..{TEST_LT}",
        "pulled_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "pull_local_time": now_ct.strftime("%H:%M"),
        "as_of_local_date": date_str,
        "as_of_timezone": "America/Chicago",
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "pitch_rows": len(rows) - 1,
        "columns": len(header),
        "evidence_state": "verified-by-pull",
        "route": "Owner order Dec 12 2026; structure test only, DORMANT until MLB Mar 2027",
        "last_modified": last_modified,
    }
    (OUT_DIR / f"{date_str}.json").write_text(json.dumps(receipt, indent=1))
    print(f"OK baseballsavant structure test: {len(rows)-1} pitch rows, {len(header)} cols -> {csv_path} sha256={receipt['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
