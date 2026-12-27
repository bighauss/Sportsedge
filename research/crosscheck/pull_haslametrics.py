#!/usr/bin/env python3
"""Haslametrics CBB ratings puller (cross-check source only — never a pricing input).

The public ratings page (haslametrics.com/ratings.php) renders client-side
from a public XML data file — the same file the site itself loads:
    https://haslametrics.com/ratings.xml
(Verified Dec 12 2026: ratings.xml Last-Modified that morning; the dated
ratings26.xml / ratings27.xml files are stale preseason copies from Sep/Oct
2026 and are NOT used.)

Extracts rank / team / conference / adjusted offensive efficiency (oe) /
adjusted defensive efficiency (de) / pace ((ou+du)/2) for all 365 D1 teams.
Saves a dated CSV snapshot + the raw XML + a JSON receipt (sha256, pull time
America/Chicago), mirroring the Torvik morning pull discipline in
lane_intakes/torvik_morning/.

Usage: python pull_haslametrics.py [YYYY-MM-DD]   (default: today, America/Chicago)
Output: lane_intakes/haslametrics_morning/<date>.csv, <date>_raw.xml, <date>.json
"""
import hashlib
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://haslametrics.com/ratings.xml"
OUT_DIR = Path(__file__).resolve().parent.parent / "lane_intakes" / "haslametrics_morning"
CT = ZoneInfo("America/Chicago")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (compatible; SportsEdge cross-check pull)"


def main() -> int:
    # Owner ruling 2026-12-26: Haslametrics is manual only, so this puller no longer makes a request.
    print("MANUAL_ONLY_OWNER_RULING haslametrics_ratings: not fetched automatically", file=sys.stderr)
    return 2
    # ---- retired fetch code, kept as the record of how the 2026-12-12 receipt was made ----
    now_ct = datetime.now(CT)
    date_str = sys.argv[1] if len(sys.argv) > 1 else now_ct.strftime("%Y-%m-%d")
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
        last_modified = resp.headers.get("Last-Modified")
    root = ET.fromstring(raw)
    teams = []
    for mr in root.findall("mr"):
        try:
            ou, du = float(mr.get("ou")), float(mr.get("du"))
            teams.append({
                "rank": int(mr.get("rk")),
                "team": mr.get("t"),
                "conf": mr.get("c"),
                "adj_oe": float(mr.get("oe")),
                "adj_de": float(mr.get("de")),
                "pace": round((ou + du) / 2.0, 3),
            })
        except (TypeError, ValueError):
            continue
    teams.sort(key=lambda r: r["rank"])
    if len(teams) < 300:
        print(f"FAIL: only {len(teams)} parsed team rows")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = OUT_DIR / f"{date_str}_raw.xml"
    raw_path.write_bytes(raw)
    csv_path = OUT_DIR / f"{date_str}.csv"
    with csv_path.open("w") as f:
        f.write("rank,team,conf,adj_oe,adj_de,pace\n")
        for t in teams:
            team = '"' + t["team"].replace('"', "'") + '"' if "," in t["team"] else t["team"]
            conf = '"' + t["conf"].replace('"', "'") + '"' if "," in t["conf"] else t["conf"]
            f.write(f"{t['rank']},{team},{conf},{t['adj_oe']:.3f},{t['adj_de']:.3f},{t['pace']:.3f}\n")
    data = csv_path.read_bytes()
    receipt = {
        "source": "haslametrics",
        "url": URL,
        "pulled_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "pull_local_time": now_ct.strftime("%H:%M"),
        "as_of_local_date": date_str,
        "as_of_timezone": "America/Chicago",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "raw_xml_bytes": len(raw),
        "raw_xml_sha256": hashlib.sha256(raw).hexdigest(),
        "team_rows": len(teams),
        "evidence_state": "verified-by-pull",
        "route": "Owner order Dec 12 2026; cross-check only, not a pricing input",
        "last_modified": last_modified,
    }
    (OUT_DIR / f"{date_str}.json").write_text(json.dumps(receipt, indent=1))
    print(f"OK haslametrics {date_str}: {len(teams)} teams -> {csv_path} sha256={receipt['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
