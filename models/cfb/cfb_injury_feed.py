#!/usr/bin/env python3
"""CFB injury / opt-out feed: receipted, point-in-time, fail-closed snapshot ingester.

PAPER / 0u / NON_COUNTED. Free public sources only. Never calls CFBD.

  * Reads a sportsdataverse ESPN CFB injury daily-snapshot file (release tag
    espn_cfb_injuries, asset injuries_<season>.parquet), a local copy or a fresh download
    whose exact bytes are hashed. Parquet needs pyarrow; a JSON export of the same rows
    (a list, or {"rows": [...]}) is also accepted.
  * Optionally reads the live ESPN league-wide CFB injuries JSON
    (site.api.espn.com/apis/site/v2/sports/football/college-football/injuries).
  * Receipt: source URL, download/read time, SHA-256 and byte count of the raw bytes, the
    snapshot as-of dates present, and the as-of date selected for each game.
  * Point in time: for each game only rows whose as_of_date is strictly before the game's
    kickoff UTC date are eligible. Snapshots dated on or after the kickoff date are rejected
    for that game (LOOKAHEAD_REJECTED): a same-day snapshot's capture time within the day is
    unknown. Snapshot dates after the download date are refused.
  * Maps ESPN rows to sportsedge-cfb-injuries-v1. "School Mascot" display names map to the
    school name by longest match against the known team list (or ESPN team_id -> location
    when an ESPN teams file is given). Unknown or ambiguous teams stay unmatched.
  * Merges with the manual JSON; manual rows win for the same team+player. Only the manual
    file's teams_reviewed can make a team COVERED. Feed rows never add coverage.
  * Coverage per team and game: COVERED (fresh manual review), STALE (manual review older
    than 6 h, or future/unparseable), MISSING (no manual review). STALE and MISSING are HOLD
    flags. A missing report is never treated as healthy. Feed rows are listed, not applied,
    unless --apply-feed-rows; even then only OUT rows whose injury_date is within
    FEED_ROW_MAX_AGE_DAYS of the snapshot, on a team without a manual review.
  * Opt-outs and portal departures are manual entries: optional field availability in
    {injury, opt_out, portal}; opt_out and portal rows need a nonblank source. Status
    OPT_OUT is accepted in the manual file and written as OUT with [opt_out] in its source.

Outputs in --out:
  manual_merged_injuries.json  sportsedge-cfb-injuries-v1 for cfb_run_it.py --injuries
  injury_feed_receipt.json     receipts, per-game selection, per-team coverage, listed rows
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import cfb_injury_intake as INJ  # noqa: E402  (existing manual schema; read-only use)

SCHEMA_OUT = "sportsedge-cfb-injury-feed-receipt-v1"
SDV_URL = ("https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
           "espn_cfb_injuries/injuries_{season}.parquet")
ESPN_LEAGUE_URL = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/injuries"
MANUAL_MAX_AGE_H = 6          # same threshold as cfb_run_it.INJURY_MAX_AGE_H
FEED_ROW_MAX_AGE_DAYS = 21   # a feed row whose injury_date is older than this is a leftover
AVAILABILITY = {"injury", "opt_out", "portal"}
OPT_OUT_STATUSES = {"OPT_OUT", "OPTED_OUT", "OPT-OUT", "OPTOUT"}
STATUS_MAP = {"OUT": "OUT", "DOUBTFUL": "DOUBTFUL", "QUESTIONABLE": "QUESTIONABLE",
              "PROBABLE": "PROBABLE", "ACTIVE": "ACTIVE", "DAY-TO-DAY": "QUESTIONABLE",
              "DAY TO DAY": "QUESTIONABLE"}
PARQUET_MAGIC = b"PAR1"


class FeedError(ValueError):
    pass


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _utc(value, label):
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise FeedError(f"{label}_INVALID") from None
    if t.utcoffset() is None:
        raise FeedError(f"{label}_REQUIRES_OFFSET")
    return t.astimezone(dt.timezone.utc)


def _date(value, label):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        raise FeedError(f"{label}_INVALID") from None


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def fetch(url, timeout=60):
    """Download public bytes. Returns (bytes, downloaded_utc). No credentials are sent."""
    if not str(url).startswith("https://"):
        raise FeedError("FEED_URL_NOT_HTTPS")
    req = urllib.request.Request(url, headers={"User-Agent": "SportsEdge-paper-research"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            b = resp.read()
    except OSError as e:
        raise FeedError(f"FEED_DOWNLOAD_FAILED: {type(e).__name__}") from None
    return b, dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _parquet_rows(b):
    import io
    try:
        import pyarrow.parquet as pq
    except ImportError:
        raise FeedError("PARQUET_READER_UNAVAILABLE: install pyarrow, or pass a JSON export") from None
    try:
        return pq.read_table(io.BytesIO(b)).to_pylist()
    except Exception:
        raise FeedError("PARQUET_UNREADABLE") from None


def parse_snapshot(b):
    """sportsdataverse snapshot bytes -> (normalized rows, format)."""
    if b[:4] == PARQUET_MAGIC:
        raw, fmt = _parquet_rows(b), "parquet"
    else:
        try:
            doc = json.loads(b)
        except ValueError:
            raise FeedError("SNAPSHOT_NOT_PARQUET_OR_JSON") from None
        raw = doc.get("rows") if isinstance(doc, dict) else doc
        fmt = "json"
    if not isinstance(raw, list):
        raise FeedError("SNAPSHOT_ROWS_NOT_A_LIST")
    rows = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            raise FeedError(f"SNAPSHOT_ROW_{i}_NOT_OBJECT")
        league = str(r.get("league") or "cfb").lower()
        if league != "cfb":
            raise FeedError(f"SNAPSHOT_ROW_{i}_LEAGUE_{league}")
        for k in ("as_of_date", "team_display_name", "athlete_display_name", "status"):
            if r.get(k) is None or str(r.get(k)).strip() == "":
                raise FeedError(f"SNAPSHOT_ROW_{i}_MISSING_{k}")
        rows.append({
            "as_of_date": _date(r["as_of_date"], f"SNAPSHOT_ROW_{i}_AS_OF_DATE").isoformat(),
            "team_display_name": str(r["team_display_name"]).strip(),
            "team_id": None if r.get("team_id") is None else str(r["team_id"]),
            "player": str(r["athlete_display_name"]).strip(),
            "position": None if r.get("athlete_position") is None else str(r["athlete_position"]).strip(),
            "status_raw": str(r["status"]).strip(),
            "injury_date": None if not r.get("injury_date") else str(r["injury_date"]),
        })
    return rows, fmt


def parse_espn_league(b):
    """Live ESPN league-wide JSON -> (rows stamped with the provider timestamp date, stamp)."""
    try:
        doc = json.loads(b)
    except ValueError:
        raise FeedError("ESPN_LEAGUE_NOT_JSON") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("injuries"), list):
        raise FeedError("ESPN_LEAGUE_SHAPE")
    if not doc.get("timestamp"):
        raise FeedError("ESPN_LEAGUE_TIMESTAMP_MISSING")
    stamp = _utc(doc["timestamp"], "ESPN_LEAGUE_TIMESTAMP")
    rows = []
    for t in doc["injuries"]:
        if not isinstance(t, dict) or not isinstance(t.get("injuries"), list):
            raise FeedError("ESPN_LEAGUE_TEAM_SHAPE")
        for r in t["injuries"]:
            if not isinstance(r, dict):
                raise FeedError("ESPN_LEAGUE_ROW_SHAPE")
            a = r.get("athlete") or {}
            rows.append({
                "as_of_date": stamp.date().isoformat(),
                "team_display_name": str(t.get("displayName") or "").strip(),
                "team_id": None if t.get("id") is None else str(t["id"]),
                "player": str(a.get("displayName") or "").strip(),
                "position": (a.get("position") or {}).get("abbreviation"),
                "status_raw": str(r.get("status") or "").strip(),
                "injury_date": r.get("date"),
            })
            if not rows[-1]["team_display_name"] or not rows[-1]["player"] or not rows[-1]["status_raw"]:
                raise FeedError("ESPN_LEAGUE_ROW_INCOMPLETE")
    return rows, stamp.isoformat()


def team_mapper(known_teams, espn_locations=None):
    """ESPN display name -> school name, or None when unknown or ambiguous."""
    known = {}
    for t in known_teams:
        known.setdefault(_norm(t), t)
    locs = {str(k): v for k, v in (espn_locations or {}).items()}

    def resolve(display, team_id=None):
        if team_id is not None and str(team_id) in locs:
            hit = known.get(_norm(locs[str(team_id)]))
            if hit:
                return hit
        n = _norm(display)
        if n in known:
            return known[n]
        best_len, best = 0, []
        for k, v in known.items():
            if k and n.startswith(k) and len(n) > len(k):
                if len(k) > best_len:
                    best_len, best = len(k), [v]
                elif len(k) == best_len and v not in best:
                    best.append(v)
        return best[0] if len(best) == 1 else None
    return resolve


def _row_age_days(injury_date, as_of):
    if not injury_date:
        return None
    try:
        d = dt.date.fromisoformat(str(injury_date)[:10])
    except ValueError:
        return None
    return (dt.date.fromisoformat(as_of) - d).days


def load_manual(path):
    """Validate the manual file with the existing loader. Status OPT_OUT is accepted here and
    validated as OUT; the original bytes stay the receipt."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        raise FeedError("INJURY_FILE_UNREADABLE") from None
    try:
        d = json.loads(raw)
    except ValueError:
        d = None
    kinds = {}
    check_path = path
    tmp = None
    if isinstance(d, dict) and isinstance(d.get("injuries"), list):
        changed = False
        for i, r in enumerate(d["injuries"]):
            if not isinstance(r, dict):
                continue
            kind = str(r.get("availability", "injury")).strip().lower()
            if str(r.get("status", "")).upper() in OPT_OUT_STATUSES:
                r["status"] = "OUT"
                kind = "opt_out" if kind == "injury" else kind
                changed = True
            if kind not in AVAILABILITY:
                raise FeedError(f"MANUAL_ROW_{i}_AVAILABILITY_{kind}")
            if kind in ("opt_out", "portal") and not str(r.get("source") or "").strip():
                raise FeedError(f"MANUAL_ROW_{i}_{kind.upper()}_REQUIRES_SOURCE")
            kinds[i] = kind
        if changed:
            tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
            json.dump(d, tmp)
            tmp.close()
            check_path = tmp.name
    try:
        doc, _, _ = INJ.load_manual_capture(check_path)
    except INJ.InjuryFileError as e:
        raise FeedError(str(e)) from None
    finally:
        if tmp:
            os.unlink(tmp.name)
    for i, r in enumerate(doc["injuries"]):
        r["_availability"] = kinds.get(i, "injury")
    receipt = {"source": "manual_injuries", "path": path, "bytes": len(raw), "sha256": sha256(raw),
               "observed_utc": doc.get("reviewed_utc")}
    return doc, receipt


def _manual_rows(doc, path, resolve):
    out = []
    for r in doc["injuries"]:
        kind = r.get("_availability", "injury")
        team = resolve(r["team"])
        note = f"manual:{path}" + (f" ({r['source']})" if r.get("source") else "")
        if kind != "injury":
            note += f" [{kind}]"
        row = {"team": team or r["team"], "player": r["player"], "position": r.get("position"),
               "status": str(r["status"]).upper(), "source": note}
        for k in ("starter", "impact"):
            if k in r:
                row[k] = r[k]
        if kind != "injury":
            row["availability"] = kind
        out.append((row, kind, bool(team)))
    return out


def build(games, feeds, manual=None, manual_receipt=None, manual_path=None, known_teams=(),
          espn_locations=None, now_utc=None, apply_feed_rows=False):
    """games: [{"game": id, "kickoff_utc": iso, "home": t, "away": t}]
    feeds: [{"name", "url", "bytes", "downloaded_utc", "kind": "snapshot"|"espn_league"}]
    Returns (merged_manual_doc, receipt)."""
    now = _utc(now_utc, "NOW_UTC") if now_utc else dt.datetime.now(dt.timezone.utc)
    if not games:
        raise FeedError("NO_GAMES")
    card_teams = []
    for g in games:
        for k in ("kickoff_utc", "home", "away"):
            if not g.get(k):
                raise FeedError(f"GAME_MISSING_{k}")
        _utc(g["kickoff_utc"], "GAME_KICKOFF")
        card_teams += [g["away"], g["home"]]
    known = list(dict.fromkeys(list(known_teams) + card_teams +
                               (list(manual["teams_reviewed"]) if manual else [])))
    resolve = team_mapper(known, espn_locations)
    known_norm = {_norm(t): t for t in known}

    def resolve_manual(name):
        return known_norm.get(_norm(name)) or resolve(name)

    receipts, parsed = [], []
    for f in feeds:
        b = f["bytes"]
        dl = _utc(f["downloaded_utc"], "DOWNLOADED_UTC")
        if dl > now + dt.timedelta(minutes=5):
            raise FeedError("FEED_DOWNLOADED_IN_FUTURE")
        if f["kind"] == "snapshot":
            rows, fmt = parse_snapshot(b)
            stamp = None
        elif f["kind"] == "espn_league":
            rows, stamp = parse_espn_league(b)
            fmt = "espn_league_json"
            if _utc(stamp, "ESPN_LEAGUE_TIMESTAMP") > dl + dt.timedelta(minutes=5):
                raise FeedError("ESPN_LEAGUE_TIMESTAMP_AFTER_DOWNLOAD")
        else:
            raise FeedError("FEED_KIND_UNKNOWN")
        dates = sorted({r["as_of_date"] for r in rows})
        future = [d for d in dates if dt.date.fromisoformat(d) > dl.date()]
        if future:
            raise FeedError("SNAPSHOT_AS_OF_AFTER_DOWNLOAD: " + ", ".join(future))
        receipts.append({"source": f["name"], "url": f["url"], "downloaded_utc": dl.isoformat(),
                         "sha256": sha256(b), "bytes": len(b), "format": fmt,
                         "rows": len(rows), "as_of_dates": dates,
                         "as_of_min": dates[0] if dates else None,
                         "as_of_max": dates[-1] if dates else None,
                         **({"provider_timestamp_utc": stamp} if stamp else {})})
        parsed.append((f["name"], rows))

    manual_rows, manual_reviewed, manual_state = [], {}, None
    if manual:
        rv = _utc(manual["reviewed_utc"], "MANUAL_REVIEWED_UTC")
        manual_state = ("FUTURE" if rv > now else
                        "STALE" if (now - rv).total_seconds() > MANUAL_MAX_AGE_H * 3600 else "FRESH")
        for t in manual["teams_reviewed"]:
            rt = resolve_manual(t)
            if rt:
                manual_reviewed[rt] = t
        for row, kind, matched in _manual_rows(manual, manual_path or "manual", resolve_manual):
            manual_rows.append(dict(row, origin="manual", **({} if matched else {"unmatched_team": True})))

    per_game, holds = [], []
    for g in games:
        ko = _utc(g["kickoff_utc"], "GAME_KICKOFF")
        selections, feed_rows = [], []
        for (name, rows), _rc in zip(parsed, receipts):
            dates = sorted({r["as_of_date"] for r in rows})
            eligible = [d for d in dates if dt.date.fromisoformat(d) < ko.date()]
            rejected = [d for d in dates if dt.date.fromisoformat(d) >= ko.date()]
            chosen = eligible[-1] if eligible else None
            selections.append({"source": name, "selected_as_of_date": chosen,
                               "rejected_lookahead_as_of_dates": rejected,
                               "state": "SELECTED" if chosen else
                               ("LOOKAHEAD_REJECTED" if rejected else "NO_SNAPSHOT")})
            if chosen:
                feed_rows += [(name, r) for r in rows if r["as_of_date"] == chosen]
        game_teams = [g["away"], g["home"]]
        listed = [m for m in manual_rows if m["team"] in game_teams or m.get("unmatched_team")]
        manual_keys = {(m["team"], _norm(m["player"])) for m in listed}
        seen = set()
        applied = []
        for name, r in feed_rows:
            team = resolve(r["team_display_name"], r["team_id"])
            if team is not None and team not in game_teams:
                continue
            key = (team, _norm(r["player"]))
            if key in seen:
                continue
            seen.add(key)
            st = STATUS_MAP.get(r["status_raw"].upper(), "UNKNOWN")
            age = _row_age_days(r["injury_date"], r["as_of_date"])
            leftover = age is None or age > FEED_ROW_MAX_AGE_DAYS or age < 0
            row = {"team": team or r["team_display_name"], "player": r["player"],
                   "position": r["position"], "status": st, "origin": "feed", "feed": name,
                   "as_of_date": r["as_of_date"], "injury_date": r["injury_date"],
                   "injury_age_days": age, "leftover_row": leftover,
                   "source": f"feed:{name}@{r['as_of_date']}", "applied": False}
            if team is None:
                row["unmatched_team"] = True
            if key in manual_keys:
                row["superseded_by_manual"] = True
            if (apply_feed_rows and st == "OUT" and team in game_teams and not leftover
                    and key not in manual_keys and team not in manual_reviewed
                    and INJ.role_for(r["position"], None)):
                row["applied"] = True
                applied.append({"team": team, "player": r["player"], "position": r["position"],
                                "status": "OUT", "source": row["source"] + " (feed, operator opted in)"})
            listed.append(row)
        coverage = {}
        for t in game_teams:
            if t in manual_reviewed:
                state = "COVERED" if manual_state == "FRESH" else "STALE"
                why = "manual teams_reviewed" + ("" if manual_state == "FRESH" else
                                                 f"; manual review {manual_state.lower()}")
            else:
                state, why = "MISSING", "no manual review for this team; feed rows are not a coverage report"
            coverage[t] = {"state": state, "why": why, "hold": state != "COVERED",
                           "feed_players_listed": sorted({x["player"] for x in listed
                                                          if x.get("origin") == "feed" and x["team"] == t})}
            if state != "COVERED":
                holds.append(f"{g.get('game') or ''}: {t}: INJURY_COVERAGE_{state}".lstrip(": "))
        per_game.append({"game": g.get("game"), "kickoff_utc": ko.isoformat(),
                         "away": g["away"], "home": g["home"], "snapshot_selection": selections,
                         "coverage": coverage, "rows": listed, "feed_rows_applied": applied})

    merged_rows = [{k: v for k, v in m.items() if k not in ("origin", "unmatched_team")}
                   for m in manual_rows if not m.get("unmatched_team") or True]
    if apply_feed_rows:
        done = set()
        for pg in per_game:
            for a in pg["feed_rows_applied"]:
                k = (a["team"], _norm(a["player"]))
                if k not in done:
                    done.add(k)
                    merged_rows.append(a)
    merged = {"schema": INJ.SCHEMA,
              "reviewed_utc": manual["reviewed_utc"] if manual else now.replace(microsecond=0).isoformat(),
              "teams_reviewed": list(manual["teams_reviewed"]) if manual else [],
              "injuries": merged_rows}
    receipt = {"schema": SCHEMA_OUT, "paper_only": True, "stake_units": 0, "counted": False,
               "generated_utc": now.replace(microsecond=0).isoformat(),
               "apply_feed_rows": bool(apply_feed_rows),
               "manual": (dict(manual_receipt or {}, review_state=manual_state) if manual else None),
               "feeds": receipts, "games": per_game, "holds": holds,
               "rules": ["snapshot as_of_date must be strictly before the kickoff UTC date",
                         "only manual teams_reviewed gives COVERED",
                         "MISSING or STALE is a HOLD flag, never healthy",
                         "manual rows take precedence over feed rows for the same team+player",
                         "feed rows are listed only unless --apply-feed-rows"]}
    return merged, receipt


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--games", required=True,
                   help='JSON list: [{"game": id, "kickoff_utc": iso, "home": t, "away": t}]')
    a.add_argument("--snapshot", help="local sportsdataverse injuries_<season>.parquet or JSON export")
    a.add_argument("--snapshot-downloaded-utc", help="when --snapshot was downloaded (ISO with offset)")
    a.add_argument("--download-snapshot", action="store_true", help="download the public snapshot")
    a.add_argument("--season", type=int, default=2026)
    a.add_argument("--espn-league", help="local copy of the ESPN league-wide CFB injuries JSON")
    a.add_argument("--espn-league-downloaded-utc")
    a.add_argument("--download-espn-league", action="store_true")
    a.add_argument("--manual", help="manual models/cfb/injuries/<date>.json (takes precedence)")
    a.add_argument("--teams", help="JSON list of known school names for team mapping")
    a.add_argument("--espn-teams", help="local ESPN teams JSON (site API) for team_id -> location")
    a.add_argument("--now", help="run clock (ISO UTC with offset); default now")
    a.add_argument("--apply-feed-rows", action="store_true",
                   help="also write fresh, mapped feed OUT rows into the merged manual file")
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    raw_dir = {}
    try:
        games = json.load(open(x.games))
        feeds = []
        for path, when, name, kind, label in (
                (x.snapshot, x.snapshot_downloaded_utc, "sportsdataverse_espn_cfb_injuries", "snapshot", "SNAPSHOT"),
                (x.espn_league, x.espn_league_downloaded_utc, "espn_league_cfb_injuries", "espn_league", "ESPN_LEAGUE")):
            if path:
                if not when:
                    raise FeedError(f"{label}_DOWNLOADED_UTC_REQUIRED for a local file")
                feeds.append({"name": name, "url": "file:" + os.path.basename(path), "bytes": open(path, "rb").read(),
                              "kind": kind, "downloaded_utc": when})
        if x.download_snapshot:
            url = SDV_URL.format(season=x.season)
            b, when = fetch(url)
            feeds.append({"name": "sportsdataverse_espn_cfb_injuries", "url": url, "bytes": b,
                          "kind": "snapshot", "downloaded_utc": when})
            raw_dir["snapshot_raw" + (".parquet" if b[:4] == PARQUET_MAGIC else ".json")] = b
        if x.download_espn_league:
            b, when = fetch(ESPN_LEAGUE_URL)
            feeds.append({"name": "espn_league_cfb_injuries", "url": ESPN_LEAGUE_URL, "bytes": b,
                          "kind": "espn_league", "downloaded_utc": when})
            raw_dir["espn_league_raw.json"] = b
        manual = mrec = None
        if x.manual:
            manual, mrec = load_manual(x.manual)
        known = json.load(open(x.teams)) if x.teams else []
        locs = None
        if x.espn_teams:
            td = json.load(open(x.espn_teams))
            locs = {t["team"]["id"]: t["team"].get("location")
                    for t in td["sports"][0]["leagues"][0]["teams"]}
        merged, receipt = build(games, feeds, manual, mrec, x.manual, known, locs, x.now, x.apply_feed_rows)
    except (FeedError, OSError, ValueError, KeyError, TypeError) as e:
        print(f"BLOCKED {e}", file=sys.stderr)
        return 2
    os.makedirs(x.out, exist_ok=True)
    for name, b in raw_dir.items():
        with open(os.path.join(x.out, name), "wb") as fh:
            fh.write(b)
    mp = os.path.join(x.out, "manual_merged_injuries.json")
    with open(mp, "w") as fh:
        json.dump(merged, fh, indent=1, sort_keys=True)
    receipt["merged_manual_sha256"] = sha256(open(mp, "rb").read())
    with open(os.path.join(x.out, "injury_feed_receipt.json"), "w") as fh:
        json.dump(receipt, fh, indent=1, sort_keys=True, default=str)
    print(json.dumps({"holds": len(receipt["holds"]), "feeds": [
        {k: r[k] for k in ("source", "sha256", "rows", "as_of_min", "as_of_max")} for r in receipt["feeds"]],
        "merged_manual_sha256": receipt["merged_manual_sha256"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

