"""Pre-kickoff NFL injury snapshot from nflverse's public injury release. PAPER / 0u.

The nflverse file has no publish timestamp, so its pre-game value comes only from OUR capture time:
each capture keeps the original bytes (0600, in a 0700 folder outside the repo), a sha256 and the
UTC observation, and marks every game PRE_KICKOFF or POST_KICKOFF_NOT_PREGAME as instants.
Coverage records whether each team has report rows; even two reported teams are not
an official inactive list or a starter confirmation. Nothing here changes a price.

python research/nfl_injury_snapshot/snapshot.py --season 2026 --week 14 --games games.csv --out DIR
"""
import argparse, csv, hashlib, io, json, os, sys, urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"
HEADER = ["season", "season_type", "game_type", "team", "week", "gsis_id", "position", "full_name",
          "first_name", "last_name", "report_primary_injury", "report_secondary_injury", "report_status",
          "practice_primary_injury", "practice_secondary_injury", "practice_status"]


class Reject(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _utc(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise Reject("NAIVE_TIME:" + s)
    return t.astimezone(timezone.utc)


def take(raw, observed_utc, season, week, kickoffs_utc, out_dir):
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    hdr = next(csv.reader(io.StringIO(raw.decode("utf-8-sig"))), [])
    if hdr != HEADER:
        raise Reject("HEADER_CHANGED")
    if {r["season"] for r in rows} != {str(season)}:
        raise Reject("SEASON_MISMATCH")
    wk = [r for r in rows if r["week"] == str(week)]
    if not wk:
        raise Reject(f"WEEK_{week}_ABSENT")
    obs = _utc(observed_utc)
    reported_teams = {r["team"] for r in wk if r["team"]}
    games, coverage = {}, {}
    for game, kickoff in sorted(kickoffs_utc.items()):
        teams = game.split("@")
        if len(teams) != 2 or not all(teams) or teams[0] == teams[1]:
            raise Reject("INVALID_FIXTURE")
        pre = obs < _utc(kickoff)
        games[game] = "PRE_KICKOFF" if pre else "POST_KICKOFF_NOT_PREGAME"
        n = len(set(teams) & reported_teams)
        state = ("NO_TEAM_REPORTS", "PARTIAL_TEAM_REPORT", "BOTH_TEAMS_REPORTED_NOT_INACTIVES")[n]
        coverage[game] = {"state": state if pre else games[game],
                          "teams_with_report": n}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    stamp = obs.strftime("%Y%m%dT%H%M%S.%fZ" if obs.microsecond else "%Y%m%dT%H%M%SZ")
    name = f"injuries_{season}_{stamp}.csv"
    f = out / name
    try:
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise Reject("DUPLICATE_CAPTURE_TIME") from exc
    with os.fdopen(fd, "wb") as fh:
        fh.write(raw)
    log = out / "receipts.jsonl"
    prev = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    r = {"file": name, "source": URL.format(season=season), "sha256": sha(raw), "bytes": len(raw),
         "observed_utc": obs.isoformat().replace("+00:00", "Z"), "season": season, "week": week,
         "rows": len(rows), "week_rows": len(wk),
         "status_counts": dict(Counter(r["report_status"] for r in wk if r["report_status"])),
         "games": games, "game_report_coverage": coverage, "official_inactives_verified": False,
         "unchanged_since_previous": bool(prev) and prev[-1]["sha256"] == sha(raw),
         "label": "PAPER_0U_CAPTURE_ONLY"}
    with log.open("a") as fh:
        fh.write(json.dumps(r, sort_keys=True) + "\n")
    os.chmod(log, 0o600)
    return r


def kickoffs(games_csv, season, week):
    out = {}
    for g in csv.DictReader(open(games_csv)):
        if g["season"] == str(season) and g["week"] == str(week) and g["gametime"]:
            t = datetime.fromisoformat(f"{g['gameday']}T{g['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
            key = f"{g['away_team']}@{g['home_team']}"
            if key in out:
                raise Reject("DUPLICATE_FIXTURE")
            out[key] = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--season", type=int, required=True); a.add_argument("--week", type=int, required=True)
    a.add_argument("--games", required=True, help="nflverse schedules games.csv"); a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    req = urllib.request.Request(URL.format(season=x.season), headers={"User-Agent": "sportsedge-paper-research"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    obs = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    r = take(raw, obs, x.season, x.week, kickoffs(x.games, x.season, x.week), x.out)
    aggregate = {k: v for k, v in r.items() if k not in {"games", "game_report_coverage"}}
    aggregate["game_report_coverage"] = dict(Counter(v["state"] for v in r["game_report_coverage"].values()))
    print(json.dumps(aggregate, sort_keys=True))
    pre = sum(v == "PRE_KICKOFF" for v in r["games"].values())
    print(f"games pre-kickoff {pre} of {len(r['games'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
