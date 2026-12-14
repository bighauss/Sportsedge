"""PGA point-in-time capture from the ESPN golf scoreboard JSON. Research only; PAPER / 0u.

Source status is LICENSE_HOLD (see docs/PGA_DATA_SOURCES.md): the route is reachable but
ESPN does not document it and its terms could not be reviewed from this environment.
Captures stay private (0600 files, 0700 dir, outside the repo) and are never committed.

  python research/pga_data/capture.py backfill --first 2001 --last 2026 --out DIR
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCE = "espn_site_api_golf_scoreboard"
BASE = "https://site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard"
REPO_ROOT = Path(__file__).resolve().parents[2]
_TZ = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
       "AKST": -9, "AKDT": -8, "HST": -10, "UTC": 0, "GMT": 0}


def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("ORIGINAL_DUPLICATE_JSON_KEY")
        out[k] = v
    return out


def _load(raw):
    return json.loads(raw, object_pairs_hook=_pairs)


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def tee_time_utc(text):
    """'Thu Apr 11 13:12:00 PDT 2024' -> '2024-04-11T20:12:00Z'; unknown zone -> None."""
    if not isinstance(text, str):
        return None
    parts = text.split()
    if len(parts) != 6 or parts[4] not in _TZ:
        return None
    try:
        local = datetime.strptime(" ".join(parts[:4] + parts[5:]), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None
    return (local - timedelta(hours=_TZ[parts[4]])).strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_par(text):
    if text in ("E", "e"):
        return 0
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def calendar(raw):
    out = []
    for c in _load(raw)["leagues"][0].get("calendar", []):
        out.append({"event_id": str(c["id"]), "label": c.get("label"), "start_utc": c.get("startDate"),
                    "end_utc": c.get("endDate"), "query_date": c["startDate"][:10].replace("-", "")})
    return out


def player_rounds(raw, event_id):
    """One row per (player, reported round). No CUT/WD/DQ is inferred: the route has no such field."""
    doc = _load(raw)
    ev = next((e for e in doc.get("events", []) if str(e.get("id")) == str(event_id)), None)
    if ev is None:
        raise ValueError("EVENT_NOT_IN_RESPONSE")
    comps = ev.get("competitions") or []
    if not comps:
        return []
    comp = comps[0]
    rows, seen = [], set()
    for p in comp.get("competitors", []):
        if not p.get("id"):
            raise ValueError("PLAYER_ID_MISSING")
        pid = str(p["id"])
        if pid in seen:
            raise ValueError("DUPLICATE_PLAYER")
        seen.add(pid)
        lines = p.get("linescores", [])
        played = sum(1 for ln in lines if isinstance(ln.get("value"), (int, float)))
        for ln in lines:
            tee_raw = None
            for cat in (ln.get("statistics") or {}).get("categories", []):
                for s in cat.get("stats", []):
                    if "value" not in s and isinstance(s.get("displayValue"), str):
                        tee_raw = s["displayValue"]
            v = ln.get("value")
            has = isinstance(v, (int, float))
            rows.append({
                "source": SOURCE, "event_id": str(ev["id"]), "event_name": ev.get("name"),
                "event_start_utc": ev.get("date"), "course": "NO_DATA", "course_par": "NO_DATA",
                "course_yardage": "NO_DATA", "player_id": pid,
                "player_name": (p.get("athlete") or {}).get("displayName"),
                "finish_order": p.get("order"), "total_to_par_raw": p.get("score"),
                "round": ln.get("period"), "strokes": int(v) if has else None,
                "to_par": _to_par(ln.get("displayValue")) if has else None,
                "holes_reported": len(ln.get("linescores") or []),
                "tee_time_raw": tee_raw, "tee_time_utc": tee_time_utc(tee_raw),
                "player_status": "UNREPORTED", "rounds_with_strokes": played,
            })
    return rows


def _private_dir(out_dir):
    out = Path(out_dir).resolve()
    if out == REPO_ROOT or REPO_ROOT in out.parents:
        raise ValueError("OUT_DIR_INSIDE_REPO")
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    return out


def _write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)


def store(raw, *, url, out_dir, observed_utc, http_status=200):
    out = _private_dir(out_dir)
    sha = hashlib.sha256(raw).hexdigest()
    body = out / f"{sha}.json"
    if not body.exists():
        _write_private(body, raw)
    man = {"source": SOURCE, "url": url, "http_status": http_status, "observed_utc": observed_utc,
           "captured_utc": now_utc(), "sha256": sha, "bytes": len(raw), "path": str(body)}
    mpath = out / f"{sha}.{observed_utc.replace(':', '')}.manifest.json"
    _write_private(mpath, json.dumps(man, sort_keys=True).encode())
    return {**man, "manifest_path": str(mpath)}


def verify(manifest_path):
    man = json.loads(Path(manifest_path).read_text())
    if hashlib.sha256(Path(man["path"]).read_bytes()).hexdigest() != man["sha256"]:
        raise ValueError("ORIGINAL_SHA_MISMATCH")
    return man


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    observed = now_utc()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.status, observed


def backfill(first, last, out_dir, pause=1.0):
    """Season calendar -> one scoreboard per event start date. Full attempted denominator kept."""
    out = _private_dir(out_dir)
    summary = []
    for year in range(first, last + 1):
        url = f"{BASE}?dates={year}"
        raw, code, obs = fetch(url)
        store(raw, url=url, out_dir=out, observed_utc=obs, http_status=code)
        cal = calendar(raw)
        for c in cal:
            time.sleep(pause)
            row = {"season": year, **c, "status": "OK", "players": 0, "rounds": 0, "rounds_with_strokes": 0,
                   "rounds_with_holes": 0, "rounds_with_tee_time": 0}
            try:
                eurl = f"{BASE}?dates={c['query_date']}"
                eraw, ecode, eobs = fetch(eurl)
                m = store(eraw, url=eurl, out_dir=out, observed_utc=eobs, http_status=ecode)
                rows = player_rounds(eraw, c["event_id"])
                row.update(sha256=m["sha256"], players=len({r["player_id"] for r in rows}), rounds=len(rows),
                           rounds_with_strokes=sum(r["strokes"] is not None for r in rows),
                           rounds_with_holes=sum(r["holes_reported"] > 0 for r in rows),
                           rounds_with_tee_time=sum(r["tee_time_utc"] is not None for r in rows))
                if not rows:
                    row["status"] = "NO_COMPETITORS"
            except Exception as exc:  # recorded, never dropped
                row["status"] = f"ERROR:{type(exc).__name__}:{exc}"[:200]
            summary.append(row)
        time.sleep(pause)
    _write_private(out / "backfill_summary.json", json.dumps(summary, indent=1).encode())
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill")
    b.add_argument("--first", type=int, required=True)
    b.add_argument("--last", type=int, required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--pause", type=float, default=1.0)
    a = ap.parse_args(argv)
    s = backfill(a.first, a.last, a.out, a.pause)
    print(json.dumps({"events_attempted": len(s), "ok": sum(r["status"] == "OK" for r in s),
                      "rounds_with_strokes": sum(r["rounds_with_strokes"] for r in s)}))


if __name__ == "__main__":
    sys.exit(main())
