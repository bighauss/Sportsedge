#!/usr/bin/env python3
"""nfelo NFL power ratings puller (benchmark cross-check only — never a pricing input).

Fetches https://www.nfeloapp.com/nfl-power-ratings/ (public, server-rendered;
nfelo is an open-source model built on nflverse data) and extracts each team's
record and Elo rating. Saves a dated CSV snapshot + JSON receipt (sha256, pull
time America/Chicago) mirroring the Torvik morning pull discipline.

Usage: python pull_nfelo.py [YYYY-MM-DD]   (default: today, America/Chicago)
Output: lane_intakes/nfelo/<date>.csv + <date>.json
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

URL = "https://www.nfeloapp.com/nfl-power-ratings/"
OUT_DIR = Path(__file__).resolve().parent.parent / "lane_intakes" / "nfelo"
CT = ZoneInfo("America/Chicago")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (compatible; SportsEdge cross-check pull)"
RECORD_RE = re.compile(r"^\d{1,2}-\d{1,2}(-\d)?$")


def main() -> int:
    now_ct = datetime.now(CT)
    date_str = sys.argv[1] if len(sys.argv) > 1 else now_ct.strftime("%Y-%m-%d")
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", errors="replace")
        last_modified = resp.headers.get("Last-Modified")
    soup = BeautifulSoup(html, "lxml")
    rows = []
    # The power-ratings table: rows are [rank, team, abbrev, record, elo,
    # elo_change, spread_value, EPA splits...]. Find it via the record cells.
    for tr in soup.find_all("tr"):
        cells = [c.get_text(separator=" ").strip() for c in tr.find_all(["td", "th"])]
        cells = [re.sub(r"\s+", " ", c) for c in cells]
        # The team cell bundles "Chiefs KC 9-3"; tokenize the whole row.
        tokens = []
        for c in cells:
            tokens.extend(c.split(" "))
        if tokens and re.fullmatch(r"\d{1,2}", tokens[0]):
            tokens = tokens[1:]  # drop rank cell
        rec = [i for i, t in enumerate(tokens) if RECORD_RE.match(t)]
        if not rec or rec[0] < 2:
            continue
        ri = rec[0]
        try:
            elo = int(tokens[ri + 1])
        except (IndexError, ValueError):
            continue
        chg = tokens[ri + 2] if len(tokens) > ri + 2 else ""
        rows.append({
            "team": " ".join(tokens[:ri - 1]),
            "abbrev": tokens[ri - 1],
            "record": tokens[ri],
            "elo": elo,
            "elo_change": int(chg) if re.fullmatch(r"[+-]\d+", chg or "") else None,
            "extra_cells": " | ".join(tokens[ri + 3:]),
        })
    rows = [r for r in rows if r["elo"] is not None]
    if len(rows) < 30:
        print(f"FAIL: only {len(rows)} teams parsed with Elo")
        return 1
    rows.sort(key=lambda r: -r["elo"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / f"{date_str}.csv"
    with csv_path.open("w") as f:
        f.write("rank,team,abbrev,record,elo,elo_change,extra_cells\n")
        for r in rows:
            extra = '"' + r["extra_cells"].replace('"', "'") + '"'
            chg = "" if r["elo_change"] is None else r["elo_change"]
            f.write(f"{r['rank']},{r['team']},{r['abbrev']},{r['record']},{r['elo']},{chg},{extra}\n")
    data = csv_path.read_bytes()
    receipt = {
        "source": "nfelo",
        "url": URL,
        "pulled_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "pull_local_time": now_ct.strftime("%H:%M"),
        "as_of_local_date": date_str,
        "as_of_timezone": "America/Chicago",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "team_rows": len(rows),
        "evidence_state": "verified-by-pull",
        "route": "Owner order Dec 12 2026; benchmark cross-check only, not a pricing input",
        "last_modified": last_modified,
    }
    (OUT_DIR / f"{date_str}.json").write_text(json.dumps(receipt, indent=1))
    print(f"OK nfelo {date_str}: {len(rows)} teams -> {csv_path} sha256={receipt['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
