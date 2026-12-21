#!/usr/bin/env python3
"""Point-in-time C1 totals for C431-A's recentring window (RESEARCH ONLY, PAPER / 0u).

Projects every one of the last 150 completed FBS-vs-FBS games with the C1 definition: CFBD advanced
stats through the week before the game, and league points per team-game before that game's date. A
bowl uses stats through the last regular week (CFBD leaves postseason plays out when endWeek is
given; checked Dec 21 2026: Tulsa 741 plays at endWeek=15, 814 for the full season). No betting line
is read. A game that cannot be projected stops the build; it is never skipped.

Files are cached in --cache-dir and fetched only when absent (CFBD's free tier is 1,000 calls a
month). The postseason game list is refetched each time unless --offline. For early-season use of the previous
season, use a new cache dir: the file must be fetched on or after Feb 1. Usage:
  python research/cfb_bias/c431a_history.py --season 2026 --cache-dir DIR --out HISTORY.json
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import c431a as C  # noqa: E402  (also puts models/cfb on the path)
import cfb_run_it as R  # noqa: E402

M = C.M
SCHEMA = "sportsedge-cfb-c431a-history-v1"


def c1_context(advanced, games, before_utc):
    adv = R.with_games(advanced, R.games_played(games, before_utc))
    return {"adv": M.by(adv, "team"), "lm": M.league_means(adv), "talent": {}, "ret": {}, "ratings": {},
            "teams": {}, "venues": {}, "injuries": [], "weather": {}, "rest": {}, "cross": {}, "usage": []}


def build(games, season, prediction_utc, advanced_through):
    """games: R.merge_postseason output (bowls numbered last regular week + 1).
    advanced_through(week) -> CFBD advanced rows for weeks 1..week."""
    use, window = C.recentre_window(games, prediction_utc, season)
    if use != season:
        raise C.C431ARefused("C431A_HISTORY_SHORT: build the previous season's file instead")
    rows = []
    for week in sorted({g["week"] for g in window}):
        first = min(C._utc(g["startDate"]) for g in games if g.get("season") == season and g["week"] == week)
        ctx = c1_context(advanced_through(week - 1), games, first)
        first_target = min(C._utc(g["startDate"]) for g in window if g["week"] == week)
        if any(g.get("season") == season and g["week"] < week and C._utc(g["startDate"]) >= first_target
               for g in games):
            raise C.C431ARefused(f"C431A_HISTORY_WEEK_OUT_OF_ORDER: an earlier-week game kicked off during week {week}")
        for g in (g for g in window if g["week"] == week):
            for t in (g["homeTeam"], g["awayTeam"]):
                a = ctx["adv"].get(t)
                if not a or not a.get("games") or R.missing_adv(a):
                    raise C.C431ARefused(f"C431A_HISTORY_INPUT_MISSING: {t} before week {week}")
            total = C.c1_project(g, ctx, C.pit_ppg(games, g["startDate"]))["total"]
            rows.append({"game_id": g["id"], "c1_total": total})
    keep = ("id", "season", "seasonType", "week", "startDate", "completed", "homeTeam", "awayTeam",
            "homeClassification", "awayClassification", "homePoints", "awayPoints")
    done = [{k: g.get(k) for k in keep} for g in C.fbs_games(games).values()
            if g.get("completed") and C._utc(g["startDate"]) < C._utc(prediction_utc)]
    return {"schema": SCHEMA, "season": season, "built_through_utc": C._utc(prediction_utc).isoformat(),
            "c1_context": "advanced stats only (no SP+, talent, returning, weather, injuries)",
            "rows": rows, "games": done}


def main(argv=None):
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--cache-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", action="store_true")
    x = ap.parse_args(argv)
    cache = Path(x.cache_dir)
    cache.mkdir(parents=True, exist_ok=True)

    def load(name, path, refresh=False, **q):
        f = cache / name
        if not x.offline and (refresh or not f.exists()):
            key = os.environ.get("CFBD_API_KEY")
            if not key:
                raise C.C431ARefused("CFBD_API_KEY_ABSENT")
            time.sleep(6)       # CFBD refuses bursts
            raw = R.http_bytes(f"{R.CFBD}{path}?" + urllib.parse.urlencode({"year": x.season, **q}), key)
            json.loads(raw)
            f.write_bytes(raw)
        return json.loads(f.read_bytes())

    try:
        games = R.merge_postseason(
            load("games_regular.json", "/games", seasonType="regular", classification="fbs"),
            load("games_postseason.json", "/games", refresh=True, seasonType="postseason", classification="fbs"))
        # The file is only as current as the older of its two schedule files.
        built = dt.datetime.fromtimestamp(min((cache / f"games_{k}.json").stat().st_mtime
                                              for k in ("regular", "postseason")), dt.timezone.utc)
        doc = build(games, x.season, built, lambda w: load(
            f"advanced_through_{w}.json", "/stats/season/advanced", excludeGarbageTime="true",
            startWeek=1, endWeek=w))
    except (C.C431ARefused, OSError, ValueError, R.Fail) as exc:
        print(f"BLOCKED {type(exc).__name__} {exc}", file=sys.stderr)
        return 2
    Path(x.out).write_text(json.dumps(doc, sort_keys=True))
    print(f"history: {len(doc['rows'])} C1 rows, {len(doc['games'])} completed games")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
