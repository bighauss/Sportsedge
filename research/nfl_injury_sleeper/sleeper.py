"""Fail-closed raw capture of Sleeper players endpoint. PAPER / 0u.

Captures api.sleeper.app/v1/players/nfl as raw bytes into a private directory,
with sha256 receipt, observed UTC time, and pre/post-kickoff label per game.
Nothing feeds a model. No automatic promotion. Caller decides when to use it.

python research/nfl_injury_sleeper/sleeper.py --season 2026 --week 14 --games games.csv --out DIR
"""
import argparse, csv, hashlib, json, os, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://api.sleeper.app/v1/players/nfl"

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
    data = json.loads(raw)
    if not isinstance(data, dict) or len(data) == 0:
        raise Reject("EMPTY_PAYLOAD")
    if not kickoffs_utc:
        raise Reject("NO_GAMES")
    obs = _utc(observed_utc)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    stamp = obs.strftime("%Y%m%dT%H%M%SZ")
    name = f"sleeper_players_{season}_{stamp}.json"
    f = out / name
    if f.exists():
        raise Reject("DUPLICATE_CAPTURE_TIME")
    f.write_bytes(raw)
    os.chmod(f, 0o600)
    log = out / "receipts.jsonl"
    r = {
        "file": name,
        "source": URL,
        "sha256": sha(raw),
        "bytes": len(raw),
        "observed_utc": obs.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": season,
        "week": week,
        "player_count": len(data),
        "games": {g: ("PRE_KICKOFF" if obs < _utc(k) else "POST_KICKOFF_NOT_PREGAME")
                  for g, k in sorted(kickoffs_utc.items())},
        "label": "PAPER_0U_SLEEPER_FALLBACK"
    }
    with log.open("a") as fh:
        fh.write(json.dumps(r, sort_keys=True) + "\n")
    os.chmod(log, 0o600)
    return r

def kickoffs(games_csv, season, week):
    out = {}
    for g in csv.DictReader(open(games_csv)):
        if g["season"] != str(season) or g["week"] != str(week):
            continue
        if not g.get("gametime"):
            raise Reject("NO_KICKOFF:" + f"{g.get('away_team','')}@{g.get('home_team','')}")
        t = datetime.fromisoformat(f"{g['gameday']}T{g['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
        out[f"{g['away_team']}@{g['home_team']}"] = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out

def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--games", required=True)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    req = urllib.request.Request(URL, headers={"User-Agent": "sportsedge-paper-research"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    obs = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = take(raw, obs, x.season, x.week, kickoffs(x.games, x.season, x.week), x.out)
    print(json.dumps({k: v for k, v in r.items() if k != "games"}, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
