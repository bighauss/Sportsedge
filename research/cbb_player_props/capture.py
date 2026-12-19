"""Capture CBBD /games/players (documented endpoint) in bounded date windows. PAPER / 0u.

python research/cbb_player_props/capture.py --season 2025 --start 2024-11-01 --end 2025-04-10 --out DIR

Each window's original response bytes are written unchanged to DIR/<season>/<start>_<end>.json with a
receipt line (url without key, sha256, bytes, observed_utc) appended to DIR/receipts.jsonl.
The API key is read from CBBD_API_KEY (the session proxy may inject it); it is never written.
DIR must not be committed (player boxes are provider data). Requests are paced (--sleep seconds).
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://api.collegebasketballdata.com/games/players"


def windows(start, end, days):
    a = dt.date.fromisoformat(start)
    e = dt.date.fromisoformat(end)
    while a < e:
        b = min(a + dt.timedelta(days=days), e)
        yield a, b
        a = b


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--sleep", type=float, default=1.5)
    a = ap.parse_args(argv)
    out = Path(a.out)
    (out / str(a.season)).mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    key = os.environ.get("CBBD_API_KEY", "")
    for lo, hi in windows(a.start, a.end, a.days):
        f = out / str(a.season) / f"{lo}_{hi}.json"
        if f.exists():
            continue
        q = urllib.parse.urlencode({"season": a.season, "startDateRange": f"{lo}T00:00:00Z",
                                    "endDateRange": f"{hi}T00:00:00Z"})
        req = urllib.request.Request(f"{URL}?{q}", headers={"Authorization": f"Bearer {key}",
                                                            "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
        obs = dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")
        n = len(json.loads(raw))
        if n >= 1990:  # provider-cap guard: a capped window would silently drop games
            raise SystemExit(f"window {lo}..{hi} returned {n} team boxes; shrink --days")
        f.write_bytes(raw)
        rec = {"source": "cbbd_games_players", "url": f"{URL}?{q}", "file": str(f.relative_to(out)),
               "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "team_boxes": n,
               "observed_utc": obs}
        with open(out / "receipts.jsonl", "a") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        print(lo, hi, n, flush=True)
        time.sleep(a.sleep)


if __name__ == "__main__":
    main()
