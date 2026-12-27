"""Point-in-time snapshot archiver for free public rating/forecast pages. PAPER / 0u.

One explicitly invoked run per source: check robots.txt for the
"sportsedge-research" agent, then ONE no-redirect GET per page on the same
host. Original bytes, sha256 and capture UTC go to a private (0700/0600),
create-only directory outside the repository; a normalized CSV is parsed from
those bytes. Any schema change, census drift, redirect, non-200 or robots
disallow fails closed with a named state. Nothing here is scheduled, feeds a
model, prices a market or certifies provider publication time.

    python -m sportsedge.data.public_snapshot_archiver list
    python -m sportsedge.data.public_snapshot_archiver archive SOURCE --out PRIVATE_DIR --execute
    python -m sportsedge.data.public_snapshot_archiver reparse CAPTURE_DIR
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib import error as urlerror
from urllib import request as http
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parents[2]
UA = "sportsedge-research"
MAX_BYTES = 8_000_000
SCHEMA = "sportsedge-public-snapshot-v1"


class SnapshotError(ValueError):
    pass


# ---------------------------------------------------------------- parsers ---
def _num(text, lo, hi, label):
    try:
        v = float(str(text).strip().replace("%", ""))
    except (TypeError, ValueError):
        raise SnapshotError("BAD_NUMBER:" + label) from None
    if not math.isfinite(v) or not lo <= v <= hi:
        raise SnapshotError("OUT_OF_RANGE:" + label)
    return v


def _census(rows, lo, hi, key):
    names = [r[key].casefold() for r in rows]
    if len(set(names)) != len(names):
        raise SnapshotError("DUPLICATE_IDENTITY")
    if not lo <= len(rows) <= hi:
        raise SnapshotError(f"CENSUS_OUT_OF_RANGE:{len(rows)}")
    return rows


def parse_torvik(raw):
    if raw[:200].lstrip().startswith(b"<"):
        raise SnapshotError("HTML_NOT_CSV")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader)
        need = ("team", "conf", "adjoe", "adjde", "adjt", "barthag")
        if any(header.count(k) != 1 for k in need):
            raise SnapshotError("CSV_SCHEMA")
        ix = {k: header.index(k) for k in need}
        rows = []
        for r in reader:
            if len(r) != len(header):
                raise SnapshotError("CSV_ROW_WIDTH")
            team = r[ix["team"]].strip()
            if not team:
                raise SnapshotError("EMPTY_TEAM")
            rows.append({"team": team, "conf": r[ix["conf"]].strip(),
                         "adj_oe": _num(r[ix["adjoe"]], 20, 250, "adjoe"),
                         "adj_de": _num(r[ix["adjde"]], 20, 250, "adjde"),
                         "adj_tempo": _num(r[ix["adjt"]], 20, 120, "adjt"),
                         "barthag": _num(r[ix["barthag"]], 0, 1, "barthag")})
    except (UnicodeError, csv.Error, StopIteration):
        raise SnapshotError("INVALID_CSV") from None
    return _census(rows, 350, 420, "team")


def parse_haslametrics(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise SnapshotError("INVALID_XML") from None
    rows = []
    for mr in root.findall("mr"):
        attrs = {k: mr.get(k) for k in ("rk", "t", "c", "oe", "de", "ou", "du")}
        if any(v is None for v in attrs.values()):
            raise SnapshotError("XML_SCHEMA")
        rows.append({"rank": int(_num(attrs["rk"], 1, 500, "rk")), "team": attrs["t"].strip(),
                     "conf": attrs["c"].strip(),
                     "adj_oe": _num(attrs["oe"], 20, 250, "oe"), "adj_de": _num(attrs["de"], 20, 250, "de"),
                     "pace": round((_num(attrs["ou"], 20, 120, "ou") + _num(attrs["du"], 20, 120, "du")) / 2, 3)})
    return _census(rows, 350, 420, "team")


class _Tables(HTMLParser):
    """Collect every <table> as rows of cell text (stdlib only)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self._row, self._cell, self._depth = [], None, None, 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._depth += 1
            self.tables.append([])
        elif tag == "tr" and self._depth:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row and self.tables:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _tables(raw):
    p = _Tables()
    try:
        p.feed(raw.decode("utf-8"))
    except UnicodeError:
        raise SnapshotError("HTML_NOT_UTF8") from None
    return [t for t in p.tables if t]


NFELO_TEAM = re.compile(r"^(.+?)([A-Z]{2,3})(\d{1,2}-\d{1,2}(?:-\d{1,2})?)$")


def parse_nfelo(raw):
    """nfelo power-ratings table: '#', 'Team' (name+abbrev+record in one cell), 'nfelo', 'QB Adj', 'Value'."""
    hits = []
    for t in _tables(raw):
        for i, row in enumerate(t[:3]):
            if row[:5] == ["", "Team", "nfelo", "QB Adj", "Value"]:
                hits.append((t, i))
    if len(hits) != 1:
        raise SnapshotError("NFELO_TABLE_NOT_UNIQUE")
    table, hi = hits[0]
    width = len(table[hi])
    rows = []
    for row in table[hi + 1:]:
        if len(row) != width:
            raise SnapshotError("NFELO_ROW_WIDTH")
        m = NFELO_TEAM.fullmatch(row[1])
        if not m:
            raise SnapshotError("NFELO_TEAM_CELL")
        rows.append({"rank": int(_num(row[0], 1, 32, "rank")), "team": m.group(1), "abbrev": m.group(2),
                     "record": m.group(3), "nfelo": _num(row[2], 1000, 2000, "nfelo"),
                     "qb_adj": _num(row[3], -200, 200, "qb_adj"), "value": _num(row[4], -30, 30, "value")})
    _census(rows, 32, 32, "abbrev")
    return _census(rows, 32, 32, "team")


DR_HEADER = ("Time", "Teams", "Win")
PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)%")
SCORE = re.compile(r"-?\d{1,3}(?:\.\d+)?")


def parse_dratings(raw):
    """DRatings upcoming-games table: time, teams (away first), win %, predicted points."""
    cands = [t for t in _tables(raw)
             if all(any(c.startswith(k) for c in t[0]) for k in DR_HEADER) and "Points" in t[0]]
    if len(cands) != 1:
        raise SnapshotError("DRATINGS_UPCOMING_TABLE_NOT_UNIQUE")
    t = cands[0]
    header = t[0]
    def col(prefix):
        m = [i for i, c in enumerate(header) if c.startswith(prefix)]
        if len(m) != 1:
            raise SnapshotError("DRATINGS_HEADER:" + prefix)
        return m[0]
    ti, tm, wi = col("Time"), col("Teams"), col("Win")
    pts = [header.index("Points")]
    rows = []
    for r in t[1:]:
        if len(r) != len(header):
            raise SnapshotError("DRATINGS_ROW_WIDTH")
        pcts = PCT.findall(r[wi])
        if len(pcts) < 2:
            raise SnapshotError("DRATINGS_WIN_PCT")
        p_away, p_home = (_num(x, 0, 100, "win") for x in pcts[:2])
        if abs(p_away + p_home + (float(pcts[2]) if len(pcts) > 2 else 0) - 100) > 1.0:
            raise SnapshotError("DRATINGS_WIN_PCT_SUM")
        sc = SCORE.findall(r[pts[0]])
        rows.append({"time_as_published": r[ti], "teams_as_published": r[tm],
                     "win_pct_first": p_away, "win_pct_second": p_home,
                     "points_first": sc[0] if len(sc) >= 2 else "",
                     "points_second": sc[1] if len(sc) >= 2 else ""})
    ids = [(r["time_as_published"], r["teams_as_published"]) for r in rows]
    if len(set(ids)) != len(ids):
        raise SnapshotError("DUPLICATE_IDENTITY")
    if not 1 <= len(rows) <= 400:
        raise SnapshotError(f"CENSUS_OUT_OF_RANGE:{len(rows)}")
    return rows


SAVANT_NEED = ("player_id", "year", "pa", "est_woba", "woba")


def parse_savant_expected(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise SnapshotError("INVALID_CSV") from None
    if text.lstrip().startswith("<"):
        raise SnapshotError("HTML_NOT_CSV")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    hdr = [h.strip().strip('"') for h in (reader.fieldnames or [])]
    if any(hdr.count(k) != 1 for k in SAVANT_NEED):
        raise SnapshotError("CSV_SCHEMA")
    reader.fieldnames = hdr
    name_key = next((k for k in hdr if "name" in k), None)
    rows = []
    for r in reader:
        if None in r:
            raise SnapshotError("CSV_ROW_WIDTH")
        rows.append({"player_id": str(int(_num(r["player_id"], 1, 10**7, "player_id"))),
                     "name": (r.get(name_key) or "").strip(),
                     "year": int(_num(r["year"], 2015, 2100, "year")),
                     "pa": int(_num(r["pa"], 0, 1000, "pa")),
                     "woba": _num(r["woba"], 0, 2, "woba"), "est_woba": _num(r["est_woba"], 0, 2, "est_woba")})
    return _census(rows, 50, 2000, "player_id")


def parse_nws_points(raw):
    doc = _json(raw)
    props = doc.get("properties")
    url = props.get("forecastHourly") if isinstance(props, dict) else None
    if not isinstance(url, str) or not url.startswith("https://api.weather.gov/gridpoints/"):
        raise SnapshotError("NWS_POINTS_SCHEMA")
    return url


def parse_nws_hourly(raw):
    doc = _json(raw)
    props = doc.get("properties")
    periods = props.get("periods") if isinstance(props, dict) else None
    if not isinstance(periods, list) or not 1 <= len(periods) <= 400:
        raise SnapshotError("NWS_HOURLY_SCHEMA")
    rows, seen = [], set()
    for p in periods:
        if not isinstance(p, dict) or p.get("temperatureUnit") != "F":
            raise SnapshotError("NWS_PERIOD_SCHEMA")
        start = p.get("startTime")
        try:
            t = datetime.fromisoformat(start).astimezone(timezone.utc)
        except (TypeError, ValueError):
            raise SnapshotError("NWS_TIME") from None
        if t in seen:
            raise SnapshotError("DUPLICATE_IDENTITY")
        seen.add(t)
        wind = re.fullmatch(r"(\d{1,3})(?: to (\d{1,3}))? mph", str(p.get("windSpeed", "")))
        if not wind:
            raise SnapshotError("NWS_WIND_FORMAT")
        pop = (p.get("probabilityOfPrecipitation") or {}).get("value")
        rows.append({"valid_start_utc": t.isoformat().replace("+00:00", "Z"),
                     "temperature_f": _num(p.get("temperature"), -80, 140, "temp"),
                     "wind_mph_high": int(wind.group(2) or wind.group(1)),
                     "wind_direction": str(p.get("windDirection", "")),
                     "precip_prob_pct": "" if pop is None else _num(pop, 0, 100, "pop"),
                     "short_forecast": str(p.get("shortForecast", ""))})
    return rows


def _json(raw):
    def strict(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                raise SnapshotError("DUPLICATE_JSON_KEY")
            d[k] = v
        return d

    def bad(_):
        raise SnapshotError("NONFINITE_JSON")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=strict, parse_constant=bad)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise SnapshotError("INVALID_JSON") from None
    if not isinstance(doc, dict):
        raise SnapshotError("JSON_SCHEMA")
    return doc


# --------------------------------------------------------------- registry ---
def _cbb_season(today):
    return today.year + (today.month >= 9)


def _mlb_season(today):
    return today.year if today.month >= 4 else today.year - 1


def sources(today=None):
    today = today or datetime.now(timezone.utc).date()
    cbb, mlb = _cbb_season(today), _mlb_season(today)
    sv = ("https://baseballsavant.mlb.com/leaderboard/expected_statistics?type={t}&year={y}"
          "&position=&team=&filterType=bip&min=q&csv=true")
    return {
        "torvik_team_results": {"sport": "CBB", "url": f"https://barttorvik.com/{cbb}_team_results.csv",
                                "ext": "csv", "parse": parse_torvik, "license": "NO_STATED_TERMS_PRIVATE_ONLY",
                                "manual_only": True},
        "haslametrics_ratings": {"sport": "CBB", "url": "https://haslametrics.com/ratings.xml",
                                 "ext": "xml", "parse": parse_haslametrics,
                                 "license": "ALL_RIGHTS_RESERVED_PRIVATE_RESEARCH_ONLY", "manual_only": True},
        "nfelo_power_ratings": {"sport": "NFL", "url": "https://www.nfeloapp.com/nfl-power-ratings/",
                                "ext": "html", "parse": parse_nfelo, "license": "PUBLIC_PAGE_NO_REDISTRIBUTION"},
        "dratings_nfl": {"sport": "NFL", "url": "https://www.dratings.com/predictor/nfl-football-predictions/",
                         "ext": "html", "parse": parse_dratings, "license": "PUBLIC_PAGE_NO_REDISTRIBUTION"},
        "dratings_cfb": {"sport": "CFB", "url": "https://www.dratings.com/predictor/ncaa-football-predictions/",
                         "ext": "html", "parse": parse_dratings, "license": "PUBLIC_PAGE_NO_REDISTRIBUTION"},
        "dratings_cbb": {"sport": "CBB", "url": "https://www.dratings.com/predictor/ncaa-basketball-predictions/",
                         "ext": "html", "parse": parse_dratings, "license": "PUBLIC_PAGE_NO_REDISTRIBUTION"},
        "savant_expected_batter": {"sport": "MLB", "url": sv.format(t="batter", y=mlb), "ext": "csv",
                                   "parse": parse_savant_expected, "license": "MLBAM_TERMS_PERSONAL_NONCOMMERCIAL"},
        "savant_expected_pitcher": {"sport": "MLB", "url": sv.format(t="pitcher", y=mlb), "ext": "csv",
                                    "parse": parse_savant_expected, "license": "MLBAM_TERMS_PERSONAL_NONCOMMERCIAL"},
    }


def nws_source(venue_id, lat, lon):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", venue_id):
        raise SnapshotError("BAD_VENUE_ID")
    lat, lon = _num(lat, 18, 72, "lat"), _num(lon, -180, -60, "lon")
    return {"sport": "NFL/CFB/MLB", "url": f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}",
            "ext": "json", "parse": parse_nws_points, "follow": parse_nws_hourly,
            "license": "US_GOVERNMENT_PUBLIC_DOMAIN", "venue_id": venue_id}


# -------------------------------------------------------------- transport ---
class _NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _get(url, opener):
    req = http.Request(url, method="GET", headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with opener.open(req, timeout=30) as r:
            if r.geturl() != url:
                return "REDIRECT", b""
            if getattr(r, "status", None) != 200:
                return getattr(r, "status", None), b""
            return 200, r.read(MAX_BYTES + 1)
    except urlerror.HTTPError as e:
        return e.code, b""
    except (urlerror.URLError, OSError, TimeoutError):
        return None, b""


def robots_verdict(robots_status, robots_raw, url):
    """ALLOWED / DISALLOWED for UA; missing robots (404) is allowed, other failures block."""
    if robots_status == 404:
        return "ALLOWED_NO_ROBOTS", None
    if robots_status != 200:
        return "BLOCKED_ROBOTS_UNREADABLE", None
    rp = RobotFileParser()
    rp.parse(robots_raw.decode("utf-8", "replace").splitlines())
    if not rp.can_fetch(UA, url):
        return "DISALLOWED", None
    return "ALLOWED", rp.crawl_delay(UA)


# ---------------------------------------------------------------- storage ---
def _stamp(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _private_dir(path):
    p = Path(os.path.abspath(path))
    if p == ROOT or ROOT in p.parents:
        raise SnapshotError("PUBLIC_REPOSITORY_PATH_FORBIDDEN")
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    if p.stat().st_mode & 0o077:
        raise SnapshotError("PRIVATE_DIR_0700_REQUIRED")
    return p


def _write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _sha(b):
    return "sha256:" + hashlib.sha256(b).hexdigest()


def _csv_bytes(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def archive(name, spec, out, *, opener=None, clock=None, sleep=time.sleep):
    """Fetch robots + page(s) once, keep originals privately, parse, write receipt. Returns receipt."""
    if spec.get("manual_only"):
        # Owner ruling 2026-12-26: no automated fetch (Torvik robots names AI bots and now answers 403;
        # Haslametrics is all-rights-reserved). Owner-downloaded files go through `reparse` only.
        raise PermissionError(f"MANUAL_ONLY_OWNER_RULING: {name} is not fetched automatically")
    opener = opener or http.build_opener(_NoRedirect())
    clock = clock or (lambda: datetime.now(timezone.utc))
    host = urlsplit(spec["url"]).netloc
    started = clock()
    folder = _private_dir(out) / name / started.strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    rec = {"schema": SCHEMA, "source": name, "sport": spec["sport"], "url": spec["url"],
           "license_basis": spec["license"], "user_agent": UA, "request_started_utc": _stamp(started),
           "provider_published_utc": None, "official_counted": 0, "approved_stake_u": 0,
           "consumed_by_official_model": False, "pages": []}
    robots_url = f"https://{host}/robots.txt"
    rs, rraw = _get(robots_url, opener)
    verdict, delay = robots_verdict(rs, rraw, spec["url"])
    rec["robots"] = {"url": robots_url, "http_status": rs, "verdict": verdict,
                     "sha256": _sha(rraw) if rs == 200 else None, "crawl_delay": delay}
    if rraw:
        _write(folder / "robots.txt", rraw)

    def finish(state):
        rec["state"] = state
        rec["finished_utc"] = _stamp(clock())
        _write(folder / "receipt.json", (json.dumps(rec, indent=2, sort_keys=True) + "\n").encode())
        return rec

    if not verdict.startswith("ALLOWED"):
        return finish("BLOCKED_ROBOTS_" + verdict)
    urls = [spec["url"]]
    bodies = []
    while urls:
        url = urls.pop(0)
        if urlsplit(url).netloc != host:
            return finish("BLOCKED_CROSS_HOST_URL")
        if delay:
            sleep(float(delay))
        status, body = _get(url, opener)
        observed = clock()
        page = {"url": url, "http_status": status, "observed_utc": _stamp(observed), "bytes": len(body)}
        rec["pages"].append(page)
        if status != 200 or not body:
            return finish(f"BLOCKED_HTTP_{status}")
        if len(body) > MAX_BYTES:
            return finish("BLOCKED_BODY_TOO_LARGE")
        fname = f"page{len(rec['pages'])}.original.{spec['ext']}"
        _write(folder / fname, body)
        page.update(file=fname, sha256=_sha(body))
        bodies.append(body)
        if "follow" in spec and len(bodies) == 1:
            try:
                urls.append(spec["parse"](body))
            except SnapshotError as e:
                return finish("BLOCKED_SCHEMA_" + str(e))
    parser = spec.get("follow", spec["parse"])
    try:
        rows = parser(bodies[-1])
    except SnapshotError as e:
        return finish("BLOCKED_SCHEMA_" + str(e))
    data = _csv_bytes(rows)
    _write(folder / "normalized.csv", data)
    rec.update(normalized_file="normalized.csv", normalized_sha256=_sha(data), row_count=len(rows))
    return finish("CAPTURED")


def reparse(folder, today=None, *, write=False, clock=None):
    """Re-run the current parser on the saved original bytes (hash-checked; no network).

    With write=True a separate create-only normalized.reparse.csv + reparse.json is added;
    the original receipt is never modified. Observation time stays the original capture's.
    """
    folder = Path(folder)
    rec = json.loads((folder / "receipt.json").read_text())
    # The Torvik and Savant URLs carry a season: read the registry as it stood on the capture date.
    captured = today or datetime.fromisoformat(rec["request_started_utc"].replace("Z", "+00:00")).date()
    spec = sources(captured).get(rec["source"])
    if spec is None or spec["url"] != rec["url"] or not rec.get("pages"):
        raise SnapshotError("RECEIPT_SOURCE_UNKNOWN")
    page = rec["pages"][-1]
    if "file" not in page:
        raise SnapshotError("NO_ORIGINAL_BYTES_CAPTURED")
    body = (folder / page["file"]).read_bytes()
    if _sha(body) != page["sha256"]:
        raise SnapshotError("ORIGINAL_BYTES_HASH_MISMATCH")
    rows = spec["parse"](body)
    if write:
        data = _csv_bytes(rows)
        _write(folder / "normalized.reparse.csv", data)
        out = {"schema": SCHEMA + "-reparse", "source": rec["source"], "original_sha256": page["sha256"],
               "original_observed_utc": page["observed_utc"], "original_state": rec["state"],
               "reparsed_utc": _stamp((clock or (lambda: datetime.now(timezone.utc)))()),
               "normalized_file": "normalized.reparse.csv", "normalized_sha256": _sha(data),
               "row_count": len(rows), "official_counted": 0, "approved_stake_u": 0}
        _write(folder / "reparse.json", (json.dumps(out, indent=2, sort_keys=True) + "\n").encode())
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a = sub.add_parser("archive")
    a.add_argument("source", help="registry name, 'all', or 'nws'")
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--execute", action="store_true", help="without it: dry run, no requests")
    a.add_argument("--venue", action="append", default=[], help="nws only: VENUE_ID,LAT,LON")
    r = sub.add_parser("reparse")
    r.add_argument("capture_dir", type=Path)
    r.add_argument("--write", action="store_true", help="add normalized.reparse.csv + reparse.json")
    args = p.parse_args(argv)
    reg = sources()
    if args.cmd == "list":
        for k, v in reg.items():
            print(k, v["sport"], v["url"], v["license"], "MANUAL_ONLY" if v.get("manual_only") else "")
        print("nws", "NFL/CFB/MLB", "https://api.weather.gov/points/{lat},{lon} -> forecastHourly",
              "US_GOVERNMENT_PUBLIC_DOMAIN")
        return 0
    if args.cmd == "reparse":
        print(len(reparse(args.capture_dir, write=args.write)), "rows")
        return 0
    if args.source == "nws":
        todo = []
        for v in args.venue:
            vid, lat, lon = v.split(",")
            todo.append((f"nws_{vid}", nws_source(vid, lat, lon)))
    elif args.source == "all":
        todo = [(k, v) for k, v in reg.items() if not v.get("manual_only")]
    elif args.source in reg and reg[args.source].get("manual_only"):
        print("MANUAL_ONLY_OWNER_RULING", args.source, file=sys.stderr)
        return 2
    elif args.source in reg:
        todo = [(args.source, reg[args.source])]
    else:
        print("UNKNOWN_SOURCE", file=sys.stderr)
        return 2
    if not args.execute:
        for name, spec in todo:
            print("DRY_RUN", name, spec["url"])
        return 0
    if os.getenv("GITHUB_ACTIONS") == "true":
        print("BLOCKED_NOT_FOR_CI", file=sys.stderr)
        return 2
    ok = True
    for name, spec in todo:
        rec = archive(name, spec, args.out)
        ok &= rec["state"] == "CAPTURED"
        print(name, rec["state"], rec["robots"]["verdict"], rec.get("row_count", 0),
              rec.get("normalized_sha256", ""))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
