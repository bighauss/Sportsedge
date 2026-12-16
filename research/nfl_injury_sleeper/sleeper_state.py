"""Fail-closed raw capture of Sleeper NFL state endpoint. PAPER / 0u.

Captures api.sleeper.app/v1/state/nfl as raw bytes into a private directory,
with sha256 receipt and observed UTC time. Nothing feeds a model.
No automatic promotion. Caller decides when to use it.

python research/nfl_injury_sleeper/sleeper_state.py --out DIR
"""
import argparse, hashlib, json, os, urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = "https://api.sleeper.app/v1/state/nfl"

class Reject(Exception):
    pass

def sha(b):
    return hashlib.sha256(b).hexdigest()

def _nfl_season(obs):
    # NFL season labeled by start year: Sep-Dec of year Y is season Y;
    # Jan-Feb of year Y+1 (playoffs / Super Bowl) is still season Y.
    if obs.month >= 9:
        return str(obs.year)
    return str(obs.year - 1)

def take(raw, observed_utc, out_dir):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise Reject("BAD_JSON")
    if not isinstance(data, dict) or len(data) == 0:
        raise Reject("EMPTY_PAYLOAD")
    if "season" not in data or "week" not in data:
        raise Reject("MISSING_KEYS")
    week = data["week"]
    if type(week) is not int or not (1 <= week <= 22):
        raise Reject("BAD_WEEK")
    season = data["season"]
    obs = datetime.fromisoformat(observed_utc.replace("Z", "+00:00"))
    if obs.tzinfo is None:
        raise Reject("NAIVE_TIME:" + observed_utc)
    obs = obs.astimezone(timezone.utc)
    if str(season) != _nfl_season(obs):
        raise Reject("SEASON_MISMATCH")
    # Validation complete; now write
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    stamp = obs.strftime("%Y%m%dT%H%M%SZ")
    name = f"sleeper_state_{stamp}.json"
    f = out / name
    if f.exists():
        raise Reject("DUPLICATE_CAPTURE_TIME")
    f.write_bytes(raw)
    os.chmod(f, 0o600)
    log = out / "state_receipts.jsonl"
    r = {
        "file": name,
        "source": URL,
        "sha256": sha(raw),
        "bytes": len(raw),
        "observed_utc": obs.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": data.get("season"),
        "week": data.get("week"),
        "display_week": data.get("display_week"),
        "label": "PAPER_0U_SLEEPER_STATE"
    }
    with log.open("a") as fh:
        fh.write(json.dumps(r, sort_keys=True) + "\n")
    os.chmod(log, 0o600)
    return r

def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    req = urllib.request.Request(URL, headers={"User-Agent": "sportsedge-paper-research"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    obs = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = take(raw, obs, x.out)
    print(json.dumps(r, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
