"""Fetch ESPN scoreboards + core odds for small, named sample windows (cross-check
reference for non-CBB sports).  Polite: robots-checked, 1 req/s/host, cached.
Never fetches CBB dates inside the spent holdout."""
from __future__ import annotations
import json, sys
from datetime import date, timedelta
from . import polite_fetch as pf
from .adapters._base import RAW

LEAGUE = {"NBA": "basketball/nba", "NHL": "hockey/nhl", "NFL": "football/nfl", "CFB": "football/college-football",
          "MLB": "baseball/mlb", "CBB": "basketball/mens-college-basketball"}
CORE = {"NBA": "basketball/leagues/nba", "NHL": "hockey/leagues/nhl", "NFL": "football/leagues/nfl",
        "CFB": "football/leagues/college-football", "MLB": "baseball/leagues/mlb",
        "CBB": "basketball/leagues/mens-college-basketball"}
WINDOWS = {
    "NBA": [("2026-01-10", "2026-01-16"), ("2026-10-21", "2026-10-25")],
    "NHL": [("2026-01-21", "2026-01-25"), ("2026-10-19", "2026-10-24")],
    "NFL": [("2023-09-07", "2023-09-18"), ("2025-09-04", "2025-09-15"), ("2026-10-22", "2026-10-26")],
    "MLB": [("2025-06-01", "2025-06-02"), ("2026-06-01", "2026-06-02"), ("2026-10-23", "2026-10-26")],
    "CFB": [("2025-10-23", "2025-10-25"), ("2026-10-22", "2026-10-25")],
}
HOLDOUT = ("2026-11-10", "2026-12-01")


def days(a, b):
    d, e = date.fromisoformat(a), date.fromisoformat(b)
    while d <= e:
        yield d
        d += timedelta(1)


def run(sports=None):
    for sp, wins in WINDOWS.items():
        if sports and sp not in sports:
            continue
        out = RAW / "espn" / sp.lower()
        (out / "sb").mkdir(parents=True, exist_ok=True)
        (out / "odds").mkdir(parents=True, exist_ok=True)
        n_ev = n_odds = 0
        for a, b in wins:
            for d in days(a, b):
                if sp == "CBB" and HOLDOUT[0] <= d.isoformat() <= HOLDOUT[1]:
                    continue
                ds = d.strftime("%Y%m%d")
                extra = "&groups=80" if sp == "CFB" else ""
                r = pf.get(f"https://site.api.espn.com/apis/site/v2/sports/{LEAGUE[sp]}/scoreboard?dates={ds}&limit=500{extra}", delay=1.0)
                if r["status"] != 200 or not r.get("body"):
                    print(sp, ds, r["status"]); continue
                sb = json.loads(r["body"])
                (out / "sb" / f"{ds}.json").write_bytes(r["body"])
                for e in sb.get("events", []):
                    n_ev += 1
                    p = out / "odds" / f"{e['id']}.json"
                    if p.exists():
                        continue
                    o = pf.get(f"https://sports.core.api.espn.com/v2/sports/{CORE[sp]}/events/{e['id']}/competitions/{e['id']}/odds", delay=1.0)
                    if o["status"] == 200 and o.get("body"):
                        p.write_bytes(o["body"]); n_odds += 1
        print(sp, "events", n_ev, "new odds files", n_odds, flush=True)


if __name__ == "__main__":
    run(set(sys.argv[1:]) or None)
