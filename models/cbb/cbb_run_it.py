#!/usr/bin/env python3
"""CBB RUN IT: live capture -> frozen CBBD-native model (via the existing paper-card builder)
-> paper ledger -> sanitized card. PAPER / 0u.

Reuses, unchanged: daily_ratings_capture (CBBD adjusted ratings + receipt),
cbbd_prospective_capture.capture_games (original /games bytes + manifest),
cbbd_paper_card.build_card (frozen model, venue gate, quote gate, no-vig pricing),
cbbd_paper_ledger.card_entries/append (hash-chained ledger).

New here (adapters only, no model code):
  * /games/teams capture -> prior finals with possessions (rows without both teams'
    possessions are dropped; never estimated)
  * slate from CBBD /games for the Central-time date
  * ESPN scoreboard -> venue registry rows (neutral flag must AGREE with CBBD in build_card)
  * DraftKings board CSV -> quotes keyed by exact CBBD game_id (exact normalized names +
    explicit aliases; unmatched rows are listed, never guessed). price_a = home / over.
"""
from __future__ import annotations
from collections import Counter
import argparse, csv, hashlib, io, json, os, re, sys, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbbd_paper_card as PC                       # noqa: E402
import cbbd_paper_ledger as LG                     # noqa: E402
import cbb_pricing as PR                           # noqa: E402
import cbb_c1h_shadow as C1H                       # noqa: E402
from cbbd_native_score_model import stamp          # noqa: E402
sys.path.insert(0, str(HERE.parent / "common"))
import owner_price_scope as OS                     # noqa: E402
import cbb_r1_challenger as R1                     # noqa: E402

CT = ZoneInfo("America/Chicago")
BOX_URL = "https://api.collegebasketballdata.com/games/teams"
ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
ALIASES = {"saintpeters": ["saintpeters", "stpeters"], "albanyny": ["ualbany", "albany"],
           "queensnc": ["queens", "queensuniversity"], "amcorpuschristi": ["texasamcorpuschristi"],
           "saintthomasmn": ["stthomasminnesota", "stthomas"], "pennsylvania": ["penn", "pennsylvania"],
           "utriograndevalley": ["utriograndevalley", "utrgv"], "etsu": ["easttennesseestate", "etsu"],
           "uncgreensboro": ["uncgreensboro", "ncgreensboro"], "uncwilmington": ["uncwilmington"],
           "uscupstate": ["southcarolinaupstate", "uscupstate"], "umass": ["massachusetts", "umass"],
           "littlerock": ["littlerock", "arkansaslittlerock"], "detroitmercy": ["detroitmercy"],
           "californiabaptist": ["californiabaptist", "calbaptist"], "nichollsstate": ["nicholls", "nichollsstate"]}

class Hold(Exception):
    pass

def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", ""))

# Explicit board-to-CBBD spellings observed in the Nov 24 board and
# independent slate report (run 45445318093). No fuzzy names or mascot matching.
# These additional aliases require a dated, identified sportsbook event.
DATED_BOARD_ALIASES = {
    "illinoischicago": "uic", "appalachianstate": "appstate",
    "mountsaintmarys": "mountstmarys", "semissouristate": "southeastmissouristate",
    "ulm": "ulmonroe", "alcorn": "alcornstate", "umkc": "kansascity",
    # DK event 35083406, Nov 25 15:00Z; CBBD run 45607636169.
    "saintbonaventure": "stbonaventure",
}

def cands(name, *, dated=False):
    n = norm(name)
    out = [n] + [a for a in ALIASES.get(n, []) if a != n]
    if dated and n in DATED_BOARD_ALIASES:
        out.append(DATED_BOARD_ALIASES[n])
    return out

def sha(b):
    return hashlib.sha256(b).hexdigest()

def utcz(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def parse_z(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

# ---------------------------------------------------------------- captures (live only)
def _get(url, key=None):
    h = {"Accept": "application/json", "User-Agent": "SportsEdgeResearchCapture/1.0"}
    if key: h["Authorization"] = "Bearer " + key
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
        if r.status != 200: raise Hold(f"HTTP_{r.status}")
        b = r.read()
    if key and key.encode() in b: raise Hold("SECRET_ECHO")
    return b

def capture_raw(name, url, private_dir, key=None, get=_get):
    """One GET; original bytes create-only in private_dir; public receipt returned."""
    b = get(url, key)
    obs = datetime.now(timezone.utc)
    p = Path(private_dir) / f"{name}.raw.json"
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(b)
    return json.loads(b), {"source": name, "bytes": len(b), "sha256": sha(b), "observed_utc": utcz(obs),
                           "url_without_credentials": url}

PROVIDER_ROW_CAP = 3000   # CBBD returns at most 3000 rows per request; a full page may be truncated
CHUNK_DAYS = 7

def capture_chunked(name, base_url, params, start_utc, end_utc, private_dir, key=None, get=_get, days=CHUNK_DAYS):
    """Season-to-date capture in date windows (one GET each, original bytes archived as
    `{name}.partNN.raw.json`). Fails closed if any window returns a full provider page.
    Rows are de-duplicated on identity; the merged list is archived as `{name}.raw.json`,
    whose receipt lists every part."""
    start, end = parse_z(start_utc), parse_z(end_utc)
    if not start < end: raise Hold(f"{name.upper()}_EMPTY_OR_REVERSED_RANGE")
    rows, seen, parts, i = [], {}, [], 0
    while start < end:
        stop = min(start + timedelta(days=days), end)
        q = urllib.parse.urlencode({**params, "startDateRange": utcz(start), "endDateRange": utcz(stop)})
        part, rec = capture_raw(f"{name}.part{i:02d}", f"{base_url}?{q}", private_dir, key, get=get)
        if not isinstance(part, list): raise Hold(f"{name.upper()}_NOT_A_LIST")
        if len(part) >= PROVIDER_ROW_CAP: raise Hold(f"{name.upper()}_WINDOW_TRUNCATED_AT_PROVIDER_ROW_CAP")
        for r in part:
            if not isinstance(r, dict): raise Hold(f"{name.upper()}_ROW_NOT_AN_OBJECT")
            ident = (r.get("gameId", r.get("id")), r.get("teamId"))
            if ident[0] is None: raise Hold(f"{name.upper()}_ROW_WITHOUT_IDENTITY")
            if ident in seen:
                # an identical repeat at a window edge is kept once; a differing repeat is never resolved silently
                if seen[ident] != r: raise Hold(f"{name.upper()}_CONFLICTING_DUPLICATE")
                continue
            seen[ident] = r; rows.append(r)
        parts.append(rec); start = stop; i += 1
    merged = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    _archive(private_dir, name, merged)
    return rows, {"source": name, "bytes": len(merged), "sha256": sha(merged), "observed_utc": parts[-1]["observed_utc"],
                  "url_without_credentials": base_url, "derived": "MERGED_DEDUPED_PARTS", "parts": parts}

# ---------------------------------------------------------------- adapters (pure)
DUP_MATCHUP_WINDOW_S = 6 * 3600


def prior_games(games, boxes, observed_utc, season):
    """Finals before observation with possessions = mean of both teams' teamStats.possessions."""
    poss = {}
    for b in boxes:
        gid, tid, p = b.get("gameId"), b.get("teamId"), (b.get("teamStats") or {}).get("possessions")
        if gid is not None and tid is not None and type(p) in (int, float):
            poss.setdefault(str(gid), []).append((str(tid), float(p)))
    ids = {}
    for g in games:
        ids[str(g.get("id"))] = ids.get(str(g.get("id")), 0) + 1
    out, census = [], {"finals": 0, "no_possessions": 0, "duplicate_game_id": 0, "team_mismatch": 0,
                       "duplicate_matchup": 0}
    obs = parse_z(observed_utc)
    # The same two teams within DUP_MATCHUP_WINDOW_S under different game ids is one game recorded twice:
    # quarantine every copy (it would otherwise count twice in pace, HCA and SD).
    tips = {}
    for g in games:
        if g.get("status") == "final" and g.get("startTimeTbd") is False and parse_z(g["startDate"]) < obs:
            tips.setdefault(frozenset((str(g.get("homeTeamId")), str(g.get("awayTeamId")))), []).append(
                (parse_z(g["startDate"]), str(g.get("id"))))
    for g in games:
        if g.get("status") != "final" or g.get("startTimeTbd") is not False:
            continue
        if parse_z(g["startDate"]) >= obs:
            continue
        if ids[str(g["id"])] > 1:
            census["duplicate_game_id"] += 1; continue
        tip = parse_z(g["startDate"])
        if any(i != str(g["id"]) and abs((t - tip).total_seconds()) < DUP_MATCHUP_WINDOW_S
               for t, i in tips[frozenset((str(g.get("homeTeamId")), str(g.get("awayTeamId"))))]):
            census["duplicate_matchup"] += 1; continue
        # An unknown neutral flag cannot be treated as a true home game:
        # HCA is fitted from non-neutral prior finals.
        if type(g.get("neutralSite")) is not bool:
            census["neutral_unknown"] = census.get("neutral_unknown", 0) + 1; continue
        rows = poss.get(str(g["id"]), [])
        if len(rows) != 2:
            census["no_possessions"] += 1; continue
        if {t for t, _ in rows} != {str(g["homeTeamId"]), str(g["awayTeamId"])}:
            census["team_mismatch"] += 1; continue
        ps = [p for _, p in rows]
        census["finals"] += 1
        out.append({"game_id": str(g["id"]), "season": season, "tipoff_utc": utcz(parse_z(g["startDate"])),
                    "final_captured_utc": observed_utc, "home_team_id": str(g["homeTeamId"]),
                    "away_team_id": str(g["awayTeamId"]), "neutral": g["neutralSite"],
                    "home_points": g.get("homePoints"), "away_points": g.get("awayPoints"),
                    "possessions": sum(ps) / 2})
    return out, census

def slate(games, day_ct, now_utc, season, misses=None):
    rows = []
    for g in games:
        tip = parse_z(g["startDate"])
        if tip.astimezone(CT).date() != day_ct or tip <= now_utc or g.get("startTimeTbd") is not False:
            continue
        if type(g.get("neutralSite")) is not bool:
            if misses is not None:
                misses.append((str(g["id"]), "CBBD neutral-site flag unknown"))
            continue
        rows.append({"game_id": str(g["id"]), "season": str(season), "tipoff_utc": utcz(tip),
                     "home_team_id": str(g["homeTeamId"]), "away_team_id": str(g["awayTeamId"]),
                     "neutral": "1" if g.get("neutralSite") else "0",
                     "_home": g.get("homeTeam"), "_away": g.get("awayTeam")})
    return rows

TIP_WINDOW_S = 900

def board_tip(row):
    """Board tip time (UTC) from optional columns, None if absent; ValueError if present but bad."""
    raw = next((str(row[k]).strip() for k in ("tip_utc", "start_utc") if row and str(row.get(k) or "").strip()), "")
    if not raw: return None
    d = parse_z(raw)
    if d.tzinfo is None: raise ValueError("TIP_NOT_UTC")
    return d

def board_event_id(row):
    return next((str(row[k]).strip() for k in ("dk_event_id", "event_id") if row and str(row.get(k) or "").strip()), None)

def _match(slate_rows, home, away, row=None):
    """Names must match exactly; when the board carries a tip time it must be within 15 min of the
    CBBD tip (this also separates same-name doubleheaders). DK event IDs are bound in board_quotes."""
    try:
        tip = board_tip(row)
    except (ValueError, TypeError, AttributeError):
        return None, "board tip time unparsable"
    dated = tip is not None and bool(board_event_id(row))
    hs, as_ = set(cands(home, dated=dated)), set(cands(away, dated=dated))
    if not norm(home) or not norm(away) or hs & as_:
        return None, "invalid or overlapping board team identities"
    direct = [r for r in slate_rows if norm(r["_home"]) in hs and norm(r["_away"]) in as_]
    reverse = [r for r in slate_rows if norm(r["_home"]) in as_ and norm(r["_away"]) in hs]
    hits, rev = direct, reverse
    if tip is not None:
        def in_window(r):
            return abs((parse_z(r["tipoff_utc"]) - tip).total_seconds()) <= TIP_WINDOW_S
        hits = [r for r in direct if in_window(r)]
        rev = [r for r in reverse if in_window(r)]
    if len(hits) == 1 and not rev:
        return hits[0], None
    if hits:
        return None, "ambiguous CBBD game"
    if rev:
        return None, "home/away orientation mismatch"
    if tip is not None and (direct or reverse):
        return None, "no CBBD game within 15 min of board tip time"
    return None, "no unique CBBD game for names"


def registry(slate_rows, espn, espn_sha, captured_utc):
    """Venue-only reconciliation. Reverse team designation is admissible ONLY when
    both providers explicitly say neutral; no odds orientation or quote is changed.
    All candidate games still require exact normalized teams, a unique ESPN
    competition and the existing 15-minute window. Ambiguous reuse fails closed.
    """
    rows, miss, evs, proposed = [], [], [], []
    for e in espn.get("events", []):
        competitions = e.get("competitions") or []
        if len(competitions) != 1:
            continue
        c = competitions[0]
        competitors = c.get("competitors") or []
        if len(competitors) != 2 or {x.get("homeAway") for x in competitors} != {"home", "away"}:
            continue
        teams = {x["homeAway"]: x.get("team") or {} for x in competitors}
        try:
            tip = parse_z(c["date"])
            if tip.utcoffset() is None:
                continue
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
        names = {side: {norm(t.get(k, "")) for k in ("location", "shortDisplayName", "displayName")
                        if isinstance(t.get(k), str) and norm(t[k])} for side, t in teams.items()}
        evs.append((names, tip, c))
    for r in slate_rows:
        tip = parse_z(r["tipoff_utc"])
        h, a = norm(r["_home"]), norm(r["_away"])
        hit = []
        if h and a and h != a:
            for i, (names, etip, c) in enumerate(evs):
                if abs((etip - tip).total_seconds()) > TIP_WINDOW_S:
                    continue
                direct = h in names["home"] and a in names["away"]
                reverse = h in names["away"] and a in names["home"]
                if direct or reverse:
                    hit.append((i, c, direct, reverse))
        if len(hit) != 1:
            miss.append((r["game_id"], "ESPN event not uniquely matched"))
            continue
        i, c, direct, reverse = hit[0]
        if direct and reverse:
            miss.append((r["game_id"], "ESPN team orientation ambiguous"))
            continue
        if type(c.get("neutralSite")) is not bool:
            miss.append((r["game_id"], "ESPN neutral-site flag missing or not boolean"))
            continue
        if reverse and not (r.get("neutral") == "1" and c["neutralSite"] is True):
            miss.append((r["game_id"], "ESPN reversed designation requires both providers neutral"))
            continue
        proposed.append((i, r, c))
    used = Counter(i for i, _, _ in proposed)
    for i, r, c in proposed:
        if used[i] != 1:
            miss.append((r["game_id"], "ESPN event reused across CBBD games"))
            continue
        rows.append({"game_id": r["game_id"], "neutral": "1" if c["neutralSite"] else "0",
                     "source": "ESPN", "source_sha256": espn_sha, "published_utc": captured_utc,
                     "captured_utc": captured_utc, "tipoff_utc": r["tipoff_utc"]})
    return rows, miss


VENUE_SOURCES = ("espn", "cbbd")
CBBD_LOCAL_CLOCK = "LOCAL_OBSERVATION_UNVERIFIED_PRE_PUBLICATION"


def _cbbd_id(value):
    return type(value) is int and value > 0


def _slate_id(value):
    return type(value) is str and re.fullmatch(r"[1-9][0-9]*", value) is not None


def _cbbd_tip(value):
    if type(value) is not str or not value or value != value.strip():
        raise ValueError("CBBD tip must be a timestamp string")
    tip = parse_z(value)
    if tip.utcoffset() is None:
        raise ValueError("CBBD tip has no timezone")
    return tip.astimezone(timezone.utc)


def _cbbd_name(value):
    return type(value) is str and bool(norm(value))


def _cbbd_match_identity(g, r):
    if not _cbbd_id(g.get("id")) or not _slate_id(r.get("game_id")) or str(g["id"]) != r["game_id"]:
        return False
    home, away = g.get("homeTeamId"), g.get("awayTeamId")
    if not _cbbd_id(home) or not _cbbd_id(away) or home == away:
        return False
    if (not _slate_id(r.get("home_team_id")) or not _slate_id(r.get("away_team_id"))
            or str(home) != r["home_team_id"] or str(away) != r["away_team_id"]):
        return False
    for gk, rk in (("homeTeam", "_home"), ("awayTeam", "_away")):
        if not _cbbd_name(g.get(gk)) or not _cbbd_name(r.get(rk)) or norm(g[gk]) != norm(r[rk]):
            return False
    return norm(g["homeTeam"]) != norm(g["awayTeam"])


def _cbbd_schedule_problem(g, tip, season):
    if (type(season) is not int or type(g.get("season")) is not int
            or g["season"] != season):
        return "CBBD schedule season missing or different from requested season"
    utc_tip = tip.astimezone(timezone.utc)
    if utc_tip.year + int(utc_tip.month >= 8) != season:
        return "CBBD schedule tip does not belong to the requested season"
    if type(g.get("status")) is not str or g["status"] != "scheduled":
        return "CBBD schedule game is not scheduled (postponed, cancelled, started or unknown)"
    return None


def slate_cbbd(games, day_ct, now_utc, season, misses=None):
    """CBBD-mode slate. Each invalid row is recorded and excluded without affecting its siblings."""
    rows = []

    def hold(gid, why):
        if misses is not None:
            misses.append((gid, why))

    for index, g in enumerate(games):
        if not isinstance(g, dict):
            hold(f"input-row-{index}", "CBBD schedule row is not an object")
            continue
        gid = str(g.get("id")) if _cbbd_id(g.get("id")) else f"input-row-{index}"
        try:
            tip = _cbbd_tip(g.get("startDate"))
            local_day = tip.astimezone(CT).date()
            tip_utc = utcz(tip)
        except (ValueError, TypeError, AttributeError, OverflowError):
            hold(gid, "CBBD schedule tip missing or malformed")
            continue
        if local_day != day_ct or tip <= now_utc:
            continue
        if not _cbbd_id(g.get("id")):
            hold(gid, "CBBD schedule game id missing or invalid")
            continue
        problem = _cbbd_schedule_problem(g, tip, season)
        if problem:
            hold(gid, problem)
            continue
        if g.get("startTimeTbd") is not False:
            continue
        if type(g.get("neutralSite")) is not bool:
            hold(gid, "CBBD neutral-site flag unknown")
            continue
        if (not _cbbd_id(g.get("homeTeamId")) or not _cbbd_id(g.get("awayTeamId"))
                or g["homeTeamId"] == g["awayTeamId"]
                or not _cbbd_name(g.get("homeTeam")) or not _cbbd_name(g.get("awayTeam"))
                or norm(g["homeTeam"]) == norm(g["awayTeam"])):
            hold(gid, "CBBD schedule teams disagree with required team identity")
            continue
        rows.append({"game_id": gid, "season": str(season), "tipoff_utc": tip_utc,
                     "home_team_id": str(g["homeTeamId"]), "away_team_id": str(g["awayTeamId"]),
                     "neutral": "1" if g["neutralSite"] else "0",
                     "_home": g["homeTeam"], "_away": g["awayTeam"]})
    return rows


def _cbbd_prior_input(games):
    """Exclude malformed rows from prior-finals processing while preserving duplicate id counts."""
    out = []
    for g in games:
        if not isinstance(g, dict):
            continue
        if g.get("status") == "final" and g.get("startTimeTbd") is False:
            try:
                _cbbd_tip(g.get("startDate"))
                if type(g.get("neutralSite")) is bool and any(
                        k not in g for k in ("homeTeamId", "awayTeamId", "homePoints", "awayPoints")):
                    raise KeyError("incomplete final")
            except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
                out.append({"id": g.get("id"), "status": "invalid"})
                continue
        out.append(g)
    return out


def _merge_cbbd_schedule(season_rows, today_rows):
    """Today's rows win on overlap; non-object rows remain visible for per-row rejection."""
    by_id, malformed = {}, []
    for source in (season_rows, today_rows):
        for g in source:
            if isinstance(g, dict):
                by_id[str(g.get("id"))] = g
            else:
                malformed.append(g)
    return list(by_id.values()) + malformed


def registry_cbbd(slate_rows, games, games_sha, captured_utc):
    """Venue registry from the CBBD schedule capture alone (no ESPN).

    A slate game gets a row only when exactly one CBBD schedule row carries its game id, that row
    names the same typed home and away teams and tip, its neutralSite flag is boolean and equals the
    slate flag, and a non-neutral game names its venue as a string. Anything missing, duplicated or
    inconsistent is held and listed, never guessed. CBBD /games gives no supplier publication time:
    published_utc stays empty and captured_utc records only the local observation.
    """
    rows, miss = [], []
    by_id = {}
    for g in games if isinstance(games, list) else []:
        if isinstance(g, dict) and g.get("id") is not None:
            by_id.setdefault(str(g["id"]), []).append(g)
    slate_ids = Counter(r.get("game_id") for r in slate_rows
                        if isinstance(r, dict) and type(r.get("game_id")) is str)
    for r in slate_rows:
        if not isinstance(r, dict) or not _slate_id(r.get("game_id")):
            miss.append(("", "CBBD slate game id missing or invalid"))
            continue
        gid = r["game_id"]
        if slate_ids[gid] != 1:
            miss.append((gid, "CBBD schedule game id duplicated on slate"))
            continue
        hits = by_id.get(gid, [])
        if len(hits) != 1:
            miss.append((gid, "CBBD schedule row missing or duplicated for game id"))
            continue
        g = hits[0]
        if type(g.get("neutralSite")) is not bool:
            miss.append((gid, "CBBD neutral-site flag missing or not boolean"))
            continue
        flag = "1" if g["neutralSite"] else "0"
        if r.get("neutral") not in ("0", "1") or flag != r.get("neutral"):
            miss.append((gid, "CBBD neutral-site flag disagrees with slate"))
            continue
        if not _cbbd_match_identity(g, r):
            miss.append((gid, "CBBD schedule teams disagree with slate or identity is invalid"))
            continue
        try:
            tip = _cbbd_tip(g["startDate"])
            same_tip = utcz(tip) == r["tipoff_utc"]
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            same_tip = False
        if not same_tip or g.get("startTimeTbd") is not False:
            miss.append((gid, "CBBD schedule tip disagrees with slate or is TBD"))
            continue
        slate_season = r.get("season")
        season = (int(slate_season) if type(slate_season) is str
                  and re.fullmatch(r"[0-9]{4}", slate_season) else None)
        problem = _cbbd_schedule_problem(g, tip, season)
        if problem:
            miss.append((gid, problem))
            continue
        venue = g.get("venue")
        if flag == "0" and (venue is None or (type(venue) is str and not venue.strip())):
            miss.append((gid, "CBBD venue missing for non-neutral game"))
            continue
        if venue is not None and (type(venue) is not str or any(ord(c) < 32 or ord(c) == 127 for c in venue)):
            miss.append((gid, "CBBD venue must be a text name"))
            continue
        rows.append({"game_id": gid, "neutral": flag, "source": "CBBD",
                     "source_sha256": games_sha, "published_utc": "",
                     "captured_utc": captured_utc, "tipoff_utc": r["tipoff_utc"],
                     "publication_status": CBBD_LOCAL_CLOCK,
                     "local_observed_utc": captured_utc})
    return rows, miss


MK = {"SPREAD": "spread", "TOTAL": "total", "ML": "moneyline"}

# Spread/ML price_a = home was verified 43/43 (spread sign vs moneyline favourite) on the
# 11/21 Drive board. Total order was checked against same-morning screenshots: 30 agree,
# 4 reversed -> unverified, so totals are withheld until a board format proves it.
TOTALS_ORDER_VERIFIED = False

def _totals_order(row, verified):
    """Totals price order is bound to the BOARD FORMAT, never a global flip: a run-level
    verified flag or a per-row totals_order column ('over_under' = verified, 'under_over' = swap)."""
    t = str(row.get("totals_order") or "").strip().lower()
    if t == "under_over": return "swap"
    if t == "over_under" or (not t and verified): return "ok"
    return None

def align_neutral_totals(board_rows, slate_rows, registry_rows, freeze_utc):
    """Reconcile only orientation-invariant FG game totals on confirmed neutral sites.

    Exact team identity, a dated DK event, a unique CBBD candidate, a unique
    pre-freeze ESPN registry entry and both neutral flags are required. The
    total line and over/under prices are never modified. Side-dependent markets
    remain held; input rows and original evidence remain unchanged.
    """
    reg_counts = Counter(r["game_id"] for r in registry_rows)
    eligible = set()
    for r in registry_rows:
        if reg_counts[r["game_id"]] != 1 or r.get("neutral") != "1" or r.get("source") != "ESPN":
            continue
        try:
            if parse_z(r["captured_utc"]) <= freeze_utc < parse_z(r["tipoff_utc"]):
                eligible.add(r["game_id"])
        except (ValueError, TypeError, KeyError):
            continue
    ev_games, game_evs, candidates = {}, {}, {}
    for i, b in enumerate(board_rows):
        if (b.get("sport") != "CBB" or not PR.full_game_period(b)
                or b.get("market") not in (*MK, *PR.LADDER_MARKETS)):
            continue
        e = board_event_id(b)
        if not e:
            continue
        g, why = _match(slate_rows, b["home"], b["away"], b)
        if not g and why == "home/away orientation mismatch":
            # Explicit date/time is mandatory for reversed designation.
            try:
                if board_tip(b) is None:
                    continue
            except (ValueError, TypeError, AttributeError):
                continue
            g, _ = _match(slate_rows, b["away"], b["home"], b)
            if not g or g.get("neutral") != "1" or g["game_id"] not in eligible:
                continue
            if b["market"] in ("TOTAL", "ALT_TOTAL"):
                candidates[i] = (g, e)
        if g:
            ev_games.setdefault(e, set()).add(g["game_id"])
            game_evs.setdefault(g["game_id"], set()).add(e)
    out, audit = list(board_rows), []
    for i, (g, e) in candidates.items():
        gid = g["game_id"]
        if len(ev_games[e]) != 1 or len(game_evs[gid]) != 1:
            continue
        b = board_rows[i]
        out[i] = dict(b, home=b["away"], away=b["home"])
        audit.append({"input_index": i, "game_id": gid, "dk_event_id": e, "market": b["market"]})
    return out, audit


SCREENSHOT_TT_TOLERANCE = 2.0   # points; DK team totals sit within ~1.5 of DK's own spread/total


def bind_screenshot_events(board_rows):
    """Screenshot boards carry no DK event id. Bind one game's FG rows to an audited SCREENSHOT- key
    (never a DK id) only when every row says source=screenshot with a tip time, the game has exactly
    one SPREAD, TOTAL, TT_HOME and TT_AWAY, and DK's own team totals agree with DK's spread and total
    within SCREENSHOT_TT_TOLERANCE. Rows with a real event id, other sources, or failed checks are
    returned unchanged. Input rows are never mutated."""
    groups = {}
    for i, b in enumerate(board_rows):
        if (b.get("sport") != "CBB" or str(b.get("source") or "").strip().lower() != "screenshot"
                or board_event_id(b) or not PR.full_game_period(b)):
            continue
        try:
            tip = board_tip(b)
        except (ValueError, TypeError, AttributeError):
            continue
        if tip is None:
            continue
        groups.setdefault((norm(b["away"]), norm(b["home"]), utcz(tip)), []).append(i)
    out, audit = list(board_rows), []
    for (away, home, tip), idx in sorted(groups.items()):
        name = f"{board_rows[idx[0]]['away']} @ {board_rows[idx[0]]['home']}"
        by = {}
        for i in idx:
            by.setdefault(board_rows[i]["market"], []).append(i)
        status = None
        for m in ("SPREAD", "TOTAL", "TT_HOME", "TT_AWAY"):
            if len(by.get(m, [])) == 0:
                status = status or "NOT_BOUND:MISSING_" + m
            elif len(by[m]) > 1:
                status = status or "NOT_BOUND:DUPLICATE_" + m
        if any(len(v) > 1 for v in by.values()):
            status = status or "NOT_BOUND:DUPLICATE_" + next(k for k, v in by.items() if len(v) > 1)
        if status is None:
            try:
                sp, tot, th, ta = (float(board_rows[by[m][0]]["line"]) for m in ("SPREAD", "TOTAL", "TT_HOME", "TT_AWAY"))
            except (TypeError, ValueError):
                status = "NOT_BOUND:LINE_UNPARSABLE"
            else:
                d_margin, d_total = abs((th - ta) + sp), abs((th + ta) - tot)
                if max(d_margin, d_total) > SCREENSHOT_TT_TOLERANCE:
                    status = f"NOT_BOUND:TT_INCONSISTENT(margin {d_margin:.1f}, total {d_total:.1f})"
        key = None
        if status is None:
            key = "SCREENSHOT-" + hashlib.sha256(f"{away}|{home}|{tip}".encode()).hexdigest()[:12]
            for i in idx:
                out[i] = dict(board_rows[i], event_id=key)
            status = "BOUND"
        audit.append({"game": name, "tip_utc": tip, "status": status, "key": key, "rows": len(idx)})
    return out, audit


def align_neutral_sides(board_rows, slate_rows, registry_rows, freeze_utc):
    """Side-dependent companion to align_neutral_totals. On a game BOTH providers call neutral (same
    pre-freeze ESPN registry evidence), a board row with a bound event id and tip whose home/away
    designation is the reverse of CBBD's is re-expressed exactly in CBBD orientation: SPREAD line sign
    flips and prices swap, ML prices swap, TT_HOME <-> TT_AWAY. Neutral site => no HCA, so the bet is
    unchanged. Totals are left to align_neutral_totals; input rows are never mutated."""
    reg_counts = Counter(r["game_id"] for r in registry_rows)
    eligible = set()
    for r in registry_rows:
        if reg_counts[r["game_id"]] != 1 or r.get("neutral") != "1" or r.get("source") != "ESPN":
            continue
        try:
            if parse_z(r["captured_utc"]) <= freeze_utc < parse_z(r["tipoff_utc"]):
                eligible.add(r["game_id"])
        except (ValueError, TypeError, KeyError):
            continue
    out, audit = list(board_rows), []
    for i, b in enumerate(board_rows):
        if (b.get("sport") != "CBB" or not PR.full_game_period(b)
                or b.get("market") not in ("SPREAD", "ML", "TT_HOME", "TT_AWAY") or not board_event_id(b)):
            continue
        try:
            if board_tip(b) is None:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        g, why = _match(slate_rows, b["home"], b["away"], b)
        if g or why != "home/away orientation mismatch":
            continue
        g, _ = _match(slate_rows, b["away"], b["home"], b)
        if not g or g.get("neutral") != "1" or g["game_id"] not in eligible:
            continue
        n = dict(b, home=b["away"], away=b["home"])
        if b["market"] == "SPREAD":
            try:
                line = -float(b["line"])
            except (TypeError, ValueError):
                continue
            n.update(line=f"{line:g}", price_a=b["price_b"], price_b=b["price_a"])
        elif b["market"] == "ML":
            n.update(price_a=b["price_b"], price_b=b["price_a"])
        else:
            n["market"] = "TT_AWAY" if b["market"] == "TT_HOME" else "TT_HOME"
        out[i] = n
        audit.append({"input_index": i, "game_id": g["game_id"], "market": b["market"],
                      "realigned_as": n["market"], "event_id": board_event_id(b)})
    return out, audit


def resolve_cbbd_neutral(slate_rows, games, registry_rows):
    """CBBD neutral=False is corrected to neutral only when (a) ESPN's registry row for that game says
    neutral and (b) CBBD itself flags another game at the same venue (venue+city+state) on the same
    Central-time day neutral. Any other disagreement still fails closed in build_card."""
    esp = {r["game_id"]: r.get("neutral") for r in registry_rows}
    def vkey(g):
        v = tuple(str(g.get(k) or "").strip().lower() for k in ("venue", "city", "state"))
        return v if all(v) else None
    neutral_venue_days = Counter()
    for g in games:
        k = vkey(g)
        if k and g.get("neutralSite") is True and g.get("startDate"):
            neutral_venue_days[(k, parse_z(g["startDate"]).astimezone(CT).date())] += 1
    by_id = {str(g.get("id")): g for g in games}
    out, audit = [], []
    for r in slate_rows:
        g = by_id.get(r["game_id"])
        k = vkey(g) if g else None
        if (r.get("neutral") == "0" and esp.get(r["game_id"]) == "1" and k
                and neutral_venue_days[(k, parse_z(g["startDate"]).astimezone(CT).date())] >= 1):
            out.append(dict(r, neutral="1"))
            audit.append({"game_id": r["game_id"], "venue": " / ".join(k),
                          "evidence": "ESPN neutral + CBBD flags another game at this venue today neutral"})
        else:
            out.append(r)
    return out, audit


def main_quote_sanity(pa, pb):
    """Same price-pair admission rules ladder rungs already get (PR._rung).

    Main spread/total/moneyline quotes previously skipped these checks, so an
    impossible pair (negative overround, +20000 typo) was priced and could top
    the card with an inflated paper EV. Returns a reason code or None.
    Never looks at the model.
    """
    try:
        a, b = int(str(pa).strip()), int(str(pb).strip())
        PR.NM.decimal_odds(a); PR.NM.decimal_odds(b)
    except (TypeError, ValueError, PR.NM.Pass):
        return "INVALID_PRICE: main quote price not valid American odds"
    if abs(a) > PR.MAX_ABS_PRICE or abs(b) > PR.MAX_ABS_PRICE:
        return "IMPLAUSIBLE_PRICE_MAGNITUDE: implausible main quote price magnitude"
    _, _, over = PR.NM.no_vig(a, b)
    if not PR.OVERROUND_RANGE[0] <= over <= PR.OVERROUND_RANGE[1]:
        return f"NOVIG_SUM_OUT_OF_RANGE: main quote overround {over:.3f}"
    return None


def _quote_line(v):
    """Keep a numeric zero (pick'em) line; only a missing/blank line becomes None."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return v

def board_quotes(board_rows, slate_rows, captured_utc, book="DraftKings",
                 totals_order_verified=TOTALS_ORDER_VERIFIED):
    matched, unmatched = [], []
    for b in board_rows:
        if b.get("sport") != "CBB" or b.get("market") not in MK: continue
        if not PR.full_game_period(b):
            unmatched.append((f"{b['away']} @ {b['home']}", b["market"],
                              "UNSUPPORTED_PERIOD: full-game model cannot price period quote"))
            continue
        order = _totals_order(b, totals_order_verified) if b["market"] == "TOTAL" else "ok"
        if order is None:
            unmatched.append((f"{b['away']} @ {b['home']}", "TOTAL",
                              "over/under price order not verified for this board format")); continue
        g, why = _match(slate_rows, b["home"], b["away"], b)
        if not g:
            unmatched.append((f"{b['away']} @ {b['home']}", b["market"], why)); continue
        matched.append((b, g, order))
    # Bind across ALL recognized full-game market families, even when an
    # individual row is not priceable. A ladder must not contradict a main.
    ev_games, game_evs = {}, {}
    for b in board_rows:
        if (b.get("sport") != "CBB" or not PR.full_game_period(b)
                or b.get("market") not in (*MK, *PR.LADDER_MARKETS)):
            continue
        e = board_event_id(b)
        if not e:
            continue
        g, _ = _match(slate_rows, b["home"], b["away"], b)
        if g:
            ev_games.setdefault(e, set()).add(g["game_id"])
            game_evs.setdefault(g["game_id"], set()).add(e)
    # The bridge reconciles legitimate updates before this adapter. A direct
    # board must have at most one full-game quote per matched primary market,
    # including copies that would later fail price validation.
    slot_counts = Counter((g["game_id"], b["market"]) for b, g, _ in matched)
    out = []
    for b, g, order in matched:
        market = b["market"]
        if slot_counts[(g["game_id"], market)] > 1:
            unmatched.append((f"{b['away']} @ {b['home']}", market,
                              f"DUPLICATE_FG_{market}_SLOT: all copies withheld"))
            continue
        e = board_event_id(b)
        if (e and (len(ev_games[e]) > 1 or len(game_evs[g["game_id"]]) > 1)) or (
                not e and game_evs.get(g["game_id"])):
            unmatched.append((f"{b['away']} @ {b['home']}", b["market"], "DK event id conflict")); continue
        pa, pb = (b["price_b"], b["price_a"]) if order == "swap" else (b["price_a"], b["price_b"])
        bad = main_quote_sanity(pa, pb)
        if bad:
            unmatched.append((f"{b['away']} @ {b['home']}", b["market"], bad)); continue
        out.append({"game_id": g["game_id"], "market": MK[b["market"]], "book": book,
                    "line": _quote_line(b.get("line")), "price_a": pa, "price_b": pb,
                    "captured_utc": str(b.get("captured_utc") or captured_utc)})
    return out, unmatched

def write_csv(path, header, rows):
    buf = io.StringIO(); w = csv.DictWriter(buf, header, extrasaction="ignore", lineterminator="\n")
    w.writeheader(); w.writerows(rows); Path(path).write_text(buf.getvalue(), encoding="utf-8")

# ---------------------------------------------------------------- orchestration
def diagnostic_ledger_entries(card):
    """Under the existing ledger lock: preserve first freezes; append only unseen games.

    The full current diagnostic card remains unchanged and is NOT a second freeze.
    The frozen subset carries its parent digest and its own exact row census.
    """
    def build(entries, now):
        if card.get("schema") != PC.CARD_SCHEMA or card.get("status") != PC.CARD_STATUS or \
                card.get("card_sha256") != PC.card_digest(card) or \
                card.get("official_counted") != 0 or card.get("approved_stake_u") != 0:
            raise LG.LedgerError("DIAGNOSTIC_CARD_INVALID")
        previous = {}
        for entry in entries:
            if entry["kind"] != "CARD_FROZEN":
                continue
            for row in entry["payload"]["rows"]:
                gid = row["game_id"]
                if gid in previous:
                    raise LG.LedgerError("DIAGNOSTIC_LEDGER_DUPLICATE_GAME")
                previous[gid] = row
        current_ids = [r["game_id"] for r in card["rows"]]
        if len(current_ids) != len(set(current_ids)):
            raise LG.LedgerError("DIAGNOSTIC_CARD_DUPLICATE_GAME")
        unseen, overlap = [], []
        for row in card["rows"]:
            old = previous.get(row["game_id"])
            if old is None:
                unseen.append(row)
                continue
            if any(str(old.get(k)) != str(row.get(k)) for k in
                   ("season", "home_team_id", "away_team_id")):
                raise LG.LedgerError("DIAGNOSTIC_GAME_IDENTITY_CONFLICT")
            overlap.append(row["game_id"])
        report = {"state": "DIAGNOSTIC_ONLY_EXISTING_GAMES" if not unseen else "CARD_FROZEN",
                  "rows": len(unseen), "already_frozen": len(overlap),
                  "newly_frozen": len(unseen), "source_card_sha256": card["card_sha256"]}
        if not unseen:
            return [], report
        if not overlap:
            payloads, _ = LG.card_entries(card)(entries, now)
            report["ledger_card_sha256"] = card["card_sha256"]
            return payloads, report
        subset = dict(card)
        subset["rows"] = [dict(row, input_index=i) for i, row in enumerate(unseen)]
        subset["row_count"] = len(unseen)
        subset["projected_rows"] = sum(r["status"] == "PROJECTED" for r in unseen)
        subset["priced_market_rows"] = sum(m["status"] == "PRICED_PAPER"
                                            for r in unseen for m in r["markets"])
        subset["pass_reason_counts"] = dict(sorted(Counter(r["pass_reason"] for r in unseen
                                                           if r["status"] == "PASS").items()))
        subset["ledger_subset"] = {"parent_card_sha256": card["card_sha256"],
                                   "parent_row_count": len(card["rows"]),
                                   "excluded_already_frozen": len(overlap),
                                   "parent_input_indices": [r["input_index"] for r in unseen],
                                   "quote_census_scope": "FULL_PARENT_INPUT"}
        subset["card_sha256"] = PC.card_digest(subset)
        payloads, _ = LG.card_entries(subset)(entries, now)
        report["ledger_card_sha256"] = subset["card_sha256"]
        return payloads, report
    return build


def board_coverage(board_rows):
    """Count every input row, including unimplemented periods and player markets.
    This is an intake census, not a market count or a claim of capture completeness.
    """
    census = Counter()
    for row in board_rows:
        sport = row.get("sport")
        market = row.get("market")
        period = row.get("period", "FG")
        if sport != "CBB":
            state = "OTHER_SPORT"
        elif period != "FG":
            state = "PERIOD_NOT_IMPLEMENTED"
        elif market not in MK and market not in PR.LADDER_MARKETS:
            state = "MARKET_NOT_IMPLEMENTED"
        else:
            state = "FULL_GAME_ADAPTER_ATTEMPT"
        census[(str(period), str(market), state)] += 1
    return [{"period": p, "market": m, "state": s, "rows": n}
            for (p, m, s), n in sorted(census.items())]


# Owner pricing scope for CBB (2026-12-12): full-game and 1H spread, total, team totals, ML.
SCOPE_FAMILIES = tuple((p, m) for p in ("FG", "1H") for m in ("SPREAD", "TOTAL", "ML", "TT_HOME", "TT_AWAY"))


def missing_families(board_rows):
    """In-scope (period, market) families with no CBB row on the board: reported NOT_SUPPLIED,
    so an absent family is named instead of vanishing from the census. Report only."""
    seen = set()
    for b in board_rows:
        if b.get("sport") != "CBB":
            continue
        period = "FG" if PR.full_game_period(b) else b.get("period")
        seen.add((period, b.get("market")))
    return [f for f in SCOPE_FAMILIES if f not in seen]


# Dec 21 2026 audit C1 (#687): DK CBB families outside the owner pricing scope stay visible on every
# card with a named reason (CLAUDE.md coverage inventory), whether or not the board carries them.
NO_PROPS_REASON = "NO_PRICE: DK player-prop quotes are not read from the board; player history is research only"
NO_SGP_REASON = "BLOCK: SGP needs an exact DK SGP receipt; legs are never priced as independent"


def coverage_inventory(board_rows):
    """(period, market, state) for out-of-scope families: absent 2H/COMBO families are NOT_SUPPLIED;
    player props and SGP are always listed with their reason. Report only."""
    seen = {(b.get("period"), b.get("market")) for b in board_rows if b.get("sport") == "CBB"}
    combo = any(p == "COMBO" for p, _ in seen)
    out = [("2H", m, "NOT_SUPPLIED") for m in ("SPREAD", "TOTAL", "ML", "TT_HOME", "TT_AWAY")
           if ("2H", m) not in seen]
    if not combo:
        out.append(("COMBO", "ANY", "NOT_SUPPLIED"))
    return out + [("PLAYER", "PROPS", NO_PROPS_REASON), ("SGP", "ANY", NO_SGP_REASON)]


def build(*, work, season, now_utc, games, boxes, observed_utc, ratings_body, ratings_receipt,
          espn, espn_sha, espn_captured, board_rows, board_captured_utc, ledger_path=None,
          totals_order_verified=False, config=None, diagnostic_repeat=False,
          venue_source="espn", games_sha=None, games_captured=None, venue_games=None):
    if venue_source not in VENUE_SOURCES:
        raise Hold("VENUE_SOURCE_UNSUPPORTED")
    if venue_source == "cbbd" and not games_sha:
        raise Hold("CBBD_GAMES_SHA_REQUIRED_FOR_VENUE_REGISTRY")
    cfg = PR.make_config(**(config or {}))
    work = Path(work); work.mkdir(parents=True, exist_ok=True)
    day = now_utc.astimezone(CT).date()
    slate_miss = []
    if venue_source == "cbbd":
        s = slate_cbbd(games, day, now_utc, season, slate_miss)
        # A rejected copy must not let another copy of the same game through.
        counts = Counter(str(g["id"]) for g in games if isinstance(g, dict) and _cbbd_id(g.get("id")))
        reported = {gid for gid, _ in slate_miss}
        duplicates = sorted({r["game_id"] for r in s if counts[r["game_id"]] > 1 and r["game_id"] in reported})
        for gid in duplicates:
            slate_miss.append((gid, "CBBD schedule game id duplicated; all copies withheld"))
        s = [r for r in s if r["game_id"] not in duplicates]
        pg, pcensus = prior_games(_cbbd_prior_input(games), boxes, observed_utc, season)
    else:
        s = slate(games, day, now_utc, season, slate_miss)
        pg, pcensus = prior_games(games, boxes, observed_utc, season)
    if venue_source == "cbbd":
        # CBBD schedule is the registry source; the ESPN capture is not read.
        _registry = lambda rows: registry_cbbd(rows, games if venue_games is None else venue_games,
                                               games_sha, games_captured or observed_utc)
    else:
        _registry = lambda rows: registry(rows, espn, espn_sha, espn_captured)
    reg, reg_miss = _registry(s)
    if venue_source == "espn":
        # The CBBD-neutral correction needs ESPN's independent neutral flag; with CBBD as the
        # registry source there is no second provider, so no correction is attempted.
        s, neutral_resolved = resolve_cbbd_neutral(s, games, reg)
    else:
        neutral_resolved = []
    if neutral_resolved:
        reg, reg_miss = _registry(s)
    reg_miss = slate_miss + reg_miss
    bound_board, screenshot_bindings = bind_screenshot_events(board_rows)
    aligned_board, neutral_total_audit = align_neutral_totals(bound_board, s, reg, now_utc)
    aligned_board, neutral_side_audit = align_neutral_sides(aligned_board, s, reg, now_utc)
    aligned_board, scope_refused = (apply_owner_price_scope(aligned_board) if APPLY_OWNER_PRICE_SCOPE
                                    else (aligned_board, []))
    quotes, unmatched = board_quotes(aligned_board, s, board_captured_utc,
                                     totals_order_verified=totals_order_verified)
    unmatched = scope_refused + list(unmatched)
    write_csv(work / "slate.csv", list(PC.SLATE_COLUMNS), s)
    registry_columns = ["game_id", "neutral", "source", "source_sha256", "published_utc",
                        "captured_utc", "tipoff_utc"]
    if venue_source == "cbbd":
        registry_columns += ["publication_status", "local_observed_utc"]
    write_csv(work / "registry.csv", registry_columns, reg)
    freeze = stamp(now_utc)
    with PR.patched_card(cfg):
        card = PC.build_card(freeze_utc=freeze, built_utc=freeze, season=season,
                             slate_path=work / "slate.csv", registry_path=work / "registry.csv",
                             ratings_body=ratings_body, ratings_receipt=ratings_receipt,
                             prior_games=pg, quotes=[(q, "OPERATOR") for q in quotes],
                             input_sha256=({"cbbd_games_venue_registry": games_sha} if venue_source == "cbbd"
                                                    else {"espn_scoreboard": espn_sha}))
    ladder_board, alts_refused = (aligned_board, []) if PRICE_CBB_ALTS else exclude_cbb_alts(aligned_board)
    ladders, ladders_skipped = PR.price_ladders(
        ladder_board, _match, s, card, cfg, board_captured_utc, event_id=board_event_id,
        totals_order=lambda b: _totals_order(b, totals_order_verified))
    ladders_skipped = alts_refused + list(ladders_skipped)
    # C1H shadow (not card): priced in the board's own orientation (FG anchor and 1H rows together),
    # so it reads the bound board before neutral realignment, after the owner price scope.
    c1h_board = apply_owner_price_scope(bound_board)[0] if APPLY_OWNER_PRICE_SCOPE else bound_board
    c1h_board = [dict(b, captured_utc=str(b.get("captured_utc") or board_captured_utc)) for b in c1h_board]
    c1h_why = {}
    for b in c1h_board:
        is_1h = b.get("period") == "1H"
        is_anchor = PR.full_game_period(b) and b.get("market") in ("SPREAD", "TOTAL")
        if b.get("sport") == "CBB" and (is_1h or is_anchor):
            g, why = _match(s, b.get("home"), b.get("away"), b)
            if g:
                b["game_id"] = g["game_id"]   # one key for the FG anchor and its 1H rows
            elif is_1h:
                c1h_why[(b.get("away"), b.get("home"))] = why
    c1h_all, c1h_skipped = C1H.price(c1h_board, totals_order=lambda b: _totals_order(b, totals_order_verified))
    c1h_rows = [r for r in c1h_all if r.get("game_id")]
    c1h_skipped += [{"game": r["game"], "market": r["market"], "line": r["line"],
                     "reason": "NO_SLATE_MATCH: " + str(c1h_why.get(tuple(r["game"].split(" @ ", 1)), "unmatched"))}
                    for r in c1h_all if not r.get("game_id")]
    ledger = None
    if ledger_path:
        entry_builder = diagnostic_ledger_entries(card) if diagnostic_repeat else LG.card_entries(card)
        ledger = LG.append(ledger_path, entry_builder, clock=lambda: now_utc)
    names = {r["game_id"]: (r["_away"], r["_home"], r["tipoff_utc"]) for r in s}
    extra = {"prior_census": pcensus, "registry_unmatched": reg_miss, "quotes_unmatched": unmatched,
             "slate_games": len(s), "ledger": ledger, "config": cfg, "ladders": ladders,
             "ladders_skipped": ladders_skipped, "board_rows": len(board_rows),
             "board_coverage": board_coverage(board_rows),
             "missing_families": missing_families(board_rows),
             "coverage_inventory": coverage_inventory(board_rows), "neutral_total_realignments": neutral_total_audit,
             "neutral_side_realignments": neutral_side_audit, "neutral_resolved": neutral_resolved,
             "screenshot_bindings": screenshot_bindings,
             "challenger_r1": R1.reprice(card, ladders, cfg),
             "c1h_shadow": {"status": C1H.STATUS, "fit_sha256": C1H.FIT_SHA256,
                            "rows": c1h_rows, "skipped": c1h_skipped}}
    if venue_source == "cbbd":
        extra["venue_source_clock"] = {
            "source": "CBBD", "source_sha256": games_sha,
            "supplier_published_utc": None,
            "local_observed_utc": games_captured or observed_utc,
            "publication_status": CBBD_LOCAL_CLOCK,
            "verification_basis": "LOCAL_CAPTURE_BEFORE_FREEZE_AND_TIP",
        }
    return card, names, extra

NO_ALTS_REASON = "OWNER_RULE_NO_CBB_ALTS: owner ruling Dec 8 2026, CBB alternate lines are not priced"
ALT_MARKETS = ("ALT_SPREAD", "ALT_TOTAL")
APPLY_OWNER_PRICE_SCOPE = True   # owner rule: stays True. Only the ladder-validator test module sets it False.
PRICE_CBB_ALTS = False   # owner rule: stays False. Only the alt-mechanics test module sets it True.


def exclude_cbb_alts(board_rows):
    """Split board rows: alternate spread/total rungs are refused (counted with a reason, never priced)."""
    kept, refused = [], []
    for b in board_rows:
        if b.get("market") in ALT_MARKETS:
            refused.append((f"{b.get('away')} @ {b.get('home')}", b["market"], NO_ALTS_REASON))
        else:
            kept.append(b)
    return kept, refused


def apply_owner_price_scope(board_rows):
    """Owner scope: moneylines only in -179..+199; no price longer than +250; games of excluded teams
    (Tennessee, Illinois colleges; checked on every alias the matcher would accept) are not priced.
    Refusals carry a reason."""
    kept, refused = [], []
    for b in board_rows:
        names = [c for t in (b.get("away"), b.get("home")) if t for c in cands(t, dated=True)]
        why = (OS.EXCLUSION_REASON if any(OS.excluded(c) for c in names) else
               OS.refusal((b.get("price_a"), b.get("price_b")), moneyline=b.get("market") == "ML"))
        if why:
            refused.append((f"{b.get('away')} @ {b.get('home')}", b.get("market"), why))
        else:
            kept.append(b)
    return kept, refused


def _best(m):
    ev = m["paper_ev_per_1u_at_price"]; side = max(ev, key=ev.get)
    return side, ev[side]

# Nov 29 2026: moneyline win % is anchored to the book's no-vig price (cbb_pricing.
# market_anchored_ml), so its EV is NOT an independent model estimate. Label it.
EV_BASIS = {"moneyline": "MARKET_ANCHORED"}
# Dec 21 2026 owner request (#687): raw model EV ran 30-52% on ranked plays and over-weighted the
# model's totals disagreement with DK. Point-in-time season-2026 screen: model-vs-DK signal slope ~0,
# CI upper ~0.10-0.15 (research/cbb_pace_p1/RESULTS_2026.md). Plays are selected and ranked by EV at
# this model weight; raw independent EV stays on every row as a diagnostic. PAPER / 0u.
# Dec 21 2026 review (#687): weight set to 0.0 (blend deleted from selection). No screen supports a
# positive model weight. Season-2026 hold-out, ridge-replica ratings, slope of (actual - DK) on
# (model - DK): margins -0.192 [-0.386, -0.009] (research/cbb_hca_h1/RESULTS_2026.md), wrong way;
# totals +0.018 [-0.113, +0.155] (research/cbb_pace_p1/RESULTS_2026.md), no signal. Team totals and
# 1H have no slope test. At 0.0 the card selects ZERO plays (see the hold in render_ev_report) and
# CBB markets are RESEARCH until a challenger passes its preregistered forward window.
CARD_EV_WEIGHT_MODEL = 0.0
CARD_RESEARCH_LINE = ("CBB card status RESEARCH: model weight 0, zero plays selected. Evidence (season-2026 hold-out, "
                      "replica ratings): the model's margin disagreement with DK pointed the wrong way (slope -0.19, "
                      "95% CI -0.39 to -0.01); its totals disagreement showed no signal (+0.02, CI -0.11 to +0.16). "
                      "Team totals and first half are untested.")
C1H_MARKETS = {"SPREAD": "1h_spread", "TOTAL": "1h_total", "TT_HOME": "1h_team_total_home",
               "TT_AWAY": "1h_team_total_away", "ML": "1h_ml"}


def ev_report_rows(card, extra):
    """Read-only presentation of existing estimates, never change the frozen card.
    Every side is retained, including negative EV and guard-excluded spreads.
    The market input here is the offered book's own two-sided no-vig price,
    NOT independent external consensus.
    """
    from cbbd_native_score_model import ev_per_unit
    import math
    rows = []
    def append(gid, market, line, side, price, pm, push, mk, ev, captured, book, excluded):
        grid = [ev_per_unit(PR.blend(pm, mk, w, push=push), push, price)
                for w in PR.CANDIDATE_BLEND_WEIGHTS]
        if not math.isclose(grid[-1], ev, rel_tol=1e-10, abs_tol=1e-12):
            raise ValueError("REPORT_INDEPENDENT_EV_PARITY_FAILED")
        card_ev = ev_per_unit(PR.blend(pm, mk, CARD_EV_WEIGHT_MODEL, push=push), push, price)
        rows.append(dict(game_id=gid, market=market, line=line, side=side, price=price,
                         captured_utc=captured, book=book, independent_ev=ev, grid=grid, card_ev=card_ev,
                         model_prob=pm, push=push, market_novig=mk,
                         ev_basis=EV_BASIS.get(market, "MODEL_INDEPENDENT"),
                         state="ESTIMATED_POSITIVE_WITHHELD" if ev > 0 else "NO_POSITIVE_INDEPENDENT_EV",
                         guard="BLOWOUT_EXCLUDED" if excluded else "UNVALIDATED",
                         external_consensus="BLOCKED_NO_EXTERNAL_CONSENSUS", approved_stake_u=0))
    for r in card["rows"]:
        for m in r["markets"]:
            if m["status"] != "PRICED_PAPER":
                continue
            q = m["quote"]
            for i, side in enumerate(m["sides"]):
                line = q["line"]
                if line is not None and m["market"] == "spread" and side == "away":
                    line = -line
                append(r["game_id"], m["market"], line, side, q["price_a"] if i == 0 else q["price_b"],
                       m["model_prob"][side], m["model_prob"]["push"], m["market_novig_prob"][side],
                       m["paper_ev_per_1u_at_price"][side], q["captured_utc"], q["book"], m.get("blowout_excluded"))
    for m in extra.get("ladders", []):
        for i, side in enumerate(m["sides"]):
            line = -m["line"] if m["kind"] == "alt_spread" and side == "away" else m["line"]
            append(m["game_id"], m["kind"], line, side, m["price"][i], m["model_prob"][i],
                   m["push"], m["market_novig"][i], m["paper_ev"][i], m["captured_utc"],
                   "DraftKings (board)", m["blowout_excluded"])
    # First half (C1H): on the card by owner ruling Dec 13 2026; UNVALIDATED, anchored on DK's FG lines.
    for m in (extra.get("c1h_shadow") or {}).get("rows", []):
        for i, side in enumerate(m["sides"]):
            line = m["line"]
            if line is not None and m["market"] == "SPREAD" and side == "away":
                line = -line
            price = m["price_" + side]
            append(m["game_id"], C1H_MARKETS[m["market"]], line, side, int(price) if price == int(price) else price,
                   m["p_a"] if i == 0 else m["p_b"], m["p_push"], m["market_a"] if i == 0 else 1 - m["market_a"],
                   m["ev_a"] if i == 0 else m["ev_b"], m["captured_utc"], "DraftKings (board)", False)
            rows[-1]["ev_basis"] = "DK_FG_LINE_ANCHORED"
    return sorted(rows, key=lambda r: (-r["independent_ev"], r["game_id"], r["market"], r["side"]))


# Owner lane caps (Dec 12 2026, #687): among ranked positive-EV plays, at most 3 per game and one per
# (game, cluster). Capped plays are listed with a named reason; the all-priced-sides table is unchanged.
MAX_PLAYS_PER_GAME = 3


def cbb_cluster(row):
    side = row["side"]
    if side in ("home", "away"):
        return row["game_id"], f"SIDE|{side}"
    # Owner ruling Dec 21 2026 (#687): at most one points play per game (game total, team totals and
    # alt totals of either direction share one cluster): they win or lose together.
    return row["game_id"], "PTS"


def cbb_lane_caps(rows, key="independent_ev"):
    """rows best-first by key. Returns (ranked positive plays, [(row, reason)])."""
    ranked, capped, seen, per_game = [], [], set(), {}
    for x in rows:
        if x[key] <= 0:
            continue
        if x.get("guard") == "BLOWOUT_EXCLUDED":  # owner blowout rule: |spread| > 15 never ranked
            capped.append((x, "BLOWOUT_EXCLUDED: |spread| above owner blowout limit")); continue
        c = cbb_cluster(x)
        if c in seen:
            capped.append((x, "STACK_CAP_CLUSTER: same game and cluster as a higher-ranked play")); continue
        if per_game.get(x["game_id"], 0) >= MAX_PLAYS_PER_GAME:
            capped.append((x, f"STACK_CAP_GAME: game already has {MAX_PLAYS_PER_GAME} ranked plays")); continue
        seen.add(c); per_game[x["game_id"]] = per_game.get(x["game_id"], 0) + 1
        ranked.append(x)
    return ranked, capped


def render_ev_report(card, names, extra):
    rows = ev_report_rows(card, extra)
    positive = sum(r["independent_ev"] > 0 for r in rows)
    o = ["## Estimated EV delivery (PAPER / 0u)", "",
         f"Priced sides: {len(rows)}; estimated positive independent EV: {positive}; "
         f"nonpositive independent EV: {len(rows)-positive}; approved bets: 0.",
         "Quotes are historical at their displayed capture times, not verified live prices. "
         "Independent EV uses the existing unvalidated model; the nine weights below are "
         "same-book diagnostics, NOT independent external Vegas consensus.",
         "Moneyline EV is MARKET_ANCHORED (starts from the book's no-vig price and moves only by the "
         "model-vs-market margin gap), so it is not independent of the market. Spreads, totals and ladders are MODEL_INDEPENDENT.",
         "External-consensus hybrid EV: BLOCKED_NO_EXTERNAL_CONSENSUS. No stars or staking authorization.", ""]
    def name(r):
        a,h,tip=names.get(r["game_id"], ("?", "?", None))
        return f"{a} @ {h}", parse_z(tip).astimezone(CT).strftime("%-I:%M %p") if tip else "—"
    def line(r):
        return "—" if r["line"] is None else f"{r['line']:g}"
    def pct(v):
        return f"{100*v:+.2f}%"
    w = CARD_EV_WEIGHT_MODEL
    ranked, capped = cbb_lane_caps(sorted(rows, key=lambda r: (-r["card_ev"], r["game_id"], r["market"], r["side"])),
                                   key="card_ev")
    held = []
    if w <= 0:
        # RESEARCH hold: with no model weight a positive card EV can only come from the book's own
        # no-vig input (e.g. an interpolated ladder), not from the model. Fail closed: zero plays.
        held, ranked = ranked, []
    o += [f"### Ranked plays by card EV at model weight {w:g} ({len(ranked)} positive after owner lane caps; "
          "not recommendations)", "",
          f"Card EV = EV at {round(100*w)}/{round(100*(1-w))} model/DK no-vig blend. "
          "Raw model EV is diagnostic only and does not select or rank plays.", "",
          "| Game | Tip CT | Market | Side | Line | Book | Price | Captured UTC | Card EV | Raw model EV | EV basis | Validation |",
          "|---|---|---|---|---:|---|---:|---|---:|---:|---|---|"]
    for r in ranked:
        g,t=name(r)
        o.append(f"| {g} | {t} | {r['market']} | {r['side']} | {line(r)} | {r['book']} | {r['price']:+d} | "
                 f"{r['captured_utc']} | {pct(r['card_ev'])} | {pct(r['independent_ev'])} | {r['ev_basis']} | "
                 f"{r['state']} / {r['guard']} |")
    if not ranked and w <= 0:
        o.append(CARD_RESEARCH_LINE)
    elif not ranked:
        o.append("No positive card EV among priced sides.")
    if not positive:
        o.append("No positive independent EV among priced sides. Unpriced markets are not evaluated.")
    if held:
        o += ["", f"Research hold ({len(held)}; positive only from DK's own no-vig input, not selected):", ""]
        o += [f"- {name(r)[0]} {r['market']} {r['side']} {line(r)}: RESEARCH_HOLD_MODEL_WEIGHT_0" for r in held]
    if capped:
        o += ["", f"Capped by owner lane rules ({len(capped)}; blowout limit, max {MAX_PLAYS_PER_GAME} per game, one per game and cluster):", ""]
        o += [f"- {name(r)[0]} {r['market']} {r['side']} {line(r)}: {why}" for r, why in capped]
    o += ["", "### All priced sides — nine same-book model/market weights", "",
          "| Game | Tip CT | Market | Side | Line | Book | Price | Captured UTC | Model EV | EV basis | "
          + " | ".join(f"{round(100*w)}/{round(100*(1-w))}" for w in PR.CANDIDATE_BLEND_WEIGHTS) + " | Validation |",
          "|---|---|---|---|---:|---|---:|---|---:|---|" + "---:|"*len(PR.CANDIDATE_BLEND_WEIGHTS) + "---|"]
    for r in rows:
        g,t=name(r)
        o.append(f"| {g} | {t} | {r['market']} | {r['side']} | {line(r)} | {r['book']} | {r['price']:+d} | "
                 f"{r['captured_utc']} | {pct(r['independent_ev'])} | {r['ev_basis']} | "
                 + " | ".join(pct(v) for v in r["grid"]) + f" | {r['state']} / {r['guard']} |")
    return o + [""]


def render(card, names, extra):
    o = ["# SportsEdge CBB RUN IT card", "",
         f"**PAPER / 0u — research only.** status {card['status']} · model {card['model_version']} "
         f"(sha {card['model_code_sha256'][:12]}) · card sha {card['card_sha256'][:12]}", "",
         f"Freeze {parse_z(card['freeze_utc']).astimezone(CT):%Y-%m-%d %-I:%M %p} CT · slate {extra['slate_games']} games · "
         f"projected {card['projected_rows']} · priced markets {card['priced_market_rows']} · "
         f"prior finals used {(card.get('context') or {}).get('prior_games_used')}", ""]
    if (extra.get("ledger") or {}).get("already_frozen", 0):
        report = extra["ledger"]
        o += [f"**Repeat diagnostic:** {report['already_frozen']} games retain their original ledger freeze; "
              f"{report['newly_frozen']} newly frozen. Current projections are not replacement records.", ""]
    o += render_ev_report(card, names, extra)
    cx = card.get("context") or {}
    if cx:
        h, sd = cx.get("hca") or {}, cx.get("sd") or {}
        o += [f"Model context: HCA {h.get('value')} (n {h.get('n')}, sd {h.get('sd')}) · predictive SD margin "
              f"{sd.get('margin')} / total {sd.get('total')} (basis {sd.get('basis')}, n {sd.get('n')}) · "
              f"league pace {cx.get('league_pace')} · league ORtg {cx.get('league_mean_ortg')}", ""]
    cfg = extra.get("config") or PR.DEFAULT_CONFIG
    o += [f"Config: SD margin {cfg['sd_margin']} / total {cfg['sd_total']} (constants, not fitted) · model-vs-market blend "
          f"weight on model {cfg['blend_weight_model']} (EXPERIMENTAL, chronological test pending; candidates "
          f"{[int(w*100) for w in PR.CANDIDATE_BLEND_WEIGHTS]}%) · spreads with |line| > {cfg['blowout_spread_abs']:g} excluded from best plays", ""]
    sides = [(_best(m)[0]) for r in card["rows"] for m in r["markets"] if m["status"] == "PRICED_PAPER"]
    if sides:
        from collections import Counter as _C
        o += [f"Side balance of best-EV picks: {dict(_C(sides))}", ""]
    if card.get("context_error"):
        o += [f"**Context error (all games PASS):** {card['context_error']}", ""]
    o += ["## Independent full-game score projections (before sportsbook prices)", "",
          "Home margin = projected home minus away score; team totals are expected team scores. "
          "No sportsbook line is needed for this section. No player-prop forecast is implied.", "",
          "| Game | Tip (CT) | Away points | Home points | Home margin | Total | Possessions | Status |",
          "|---|---|---:|---:|---:|---:|---:|---|"]
    for r in card["rows"]:
        a, h, tip = names.get(r["game_id"], ("?", "?", r["tipoff_utc"]))
        when = parse_z(tip).astimezone(CT).strftime("%-I:%M %p")
        if r["status"] != "PROJECTED":
            o.append(f"| {a} @ {h} | {when} | — | — | — | — | — | PASS: {r['pass_reason']} |")
            continue
        p = r["projection"]
        o.append(f"| {a} @ {h} | {when} | {p['away_points']:.2f} | {p['home_points']:.2f} | "
                 f"{p['margin']:+.2f} | {p['total']:.2f} | {p['possessions']:.2f} | PROJECTED |")
    if "half_fit" in extra:
        fit = extra["half_fit"]
        o += ["", "## First-half independent expected scores (research only)", "",
              f"Fit state: {fit['status']}; admitted {fit.get('admitted', 0)} of {fit.get('input_rows', 0)} source rows; "
              f"share of full final points {fit.get('share_of_final_points')}.",
              "No H1 probability, variance, betting line or calibrated edge is inferred.", "",
              "| Game | Tip (CT) | H1 away | H1 home | H1 total | Status |",
              "|---|---|---:|---:|---:|---|"]
        for r in extra["half_projections"]:
            a, h, tip = names[r["game_id"]]
            when = parse_z(tip).astimezone(CT).strftime("%-I:%M %p")
            if r["status"] == "PASS":
                o.append(f"| {a} @ {h} | {when} | — | — | — | PASS: {r['reason']} |")
            else:
                ap, hp = r["away_points"], r["home_points"]
                o.append(f"| {a} @ {h} | {when} | {ap:.2f} | {hp:.2f} | {ap+hp:.2f} | {r['status']} |")
    if "second_half_fit" in extra:
        fit = extra["second_half_fit"]
        o += ["", "## Second-half independent expected scores (pregame research only)", "",
              f"Fit state: {fit['status']}; admitted {fit.get('admitted', 0)} of {fit.get('input_rows', 0)} source rows; "
              f"regulation H2 share of full final points {fit.get('share_of_final_points')}.",
              "Overtime excluded from H2 numerator. No halftime updates, probabilities or calibrated edge.", "",
              "| Game | Tip (CT) | H2 away | H2 home | H2 total | Status |",
              "|---|---|---:|---:|---:|---|"]
        for r in extra["second_half_projections"]:
            a, h, tip = names[r["game_id"]]
            when = parse_z(tip).astimezone(CT).strftime("%-I:%M %p")
            if r["status"] == "PASS":
                o.append(f"| {a} @ {h} | {when} | — | — | — | PASS: {r['reason']} |")
            else:
                pa, ph = r["away_points"], r["home_points"]
                o.append(f"| {a} @ {h} | {when} | {pa:.2f} | {ph:.2f} | {pa+ph:.2f} | {r['status']} |")
    if "player_history" in extra:
        ph = extra["player_history"]
        o += ["", "## Player historical participation census (not live props)", "",
              f"State: {ph['label']}; historical players {ph.get('historical_players', 0)}; "
              f"player-games {ph.get('accepted_player_games', 0)}; "
              f"any-team represented finals {ph.get('represented_final_games', 0)} of {ph.get('expected_final_games', 0)}.",
              f"Both-team represented: {ph.get('both_teams_represented_final_games', 'UNMEASURED')}; "
              f"one-team represented: {ph.get('one_team_represented_final_games', 'UNMEASURED')}; "
              f"unrepresented: {ph.get('unrepresented_final_games', 'UNMEASURED')}; "
              f"repeated team boxes: {ph.get('duplicate_team_boxes_across_batches', 'UNMEASURED')}. "
              "Representation is not complete roster coverage.",
              "No confirmed game-day activity, player projection or player-prop price inferred."]
        plan = ph.get("capture_plan")
        if plan:
            o += [f"Player capture plan: {len(plan['windows'])} bounded windows, "
                  f"{plan['planned_games']} of {plan['known_games']} known schedule games targeted; "
                  f"{plan['omitted_games']} outside the request budget. Targeted is not represented."]
    if "slate_player_history" in extra:
        sp = extra["slate_player_history"]
        o += ["", f"Slate player-history coverage: {sp['team_rows_with_history']} of {sp['team_rows']} team-game rows "
              f"have eligible historical candidates; {sp['team_rows_without_history']} have none.",
              "Historical team IDs are not confirmed rosters or game-day availability; no prop forecasts or prices."]
    if "conditional_player_means" in extra:
        cp = extra["conditional_player_means"]
        o += ["", f"Conditional player mean research: {cp['conditional_mean_rows']} of "
              f"{cp['candidate_player_game_rows']} historical player-game candidates; "
              "minutes, points, rebounds, assists, threes and PRA conditional on participation.",
              "No confirmed activity, calibrated probabilities, matchup adjustment or prop prices."]
    o += ["", "**Pricing diagnostics below are not recommendations or validated positive EV.** "
          "The same-book blend is experimental, not independent market consensus. "
          "Large model-market disagreement, particularly longshots, requires calibration and event review.", ""]
    priced, blowouts = [], []
    for r in card["rows"]:
        for m in r["markets"]:
            if m["status"] == "PRICED_PAPER":
                side, ev = _best(m)
                (blowouts if m.get("blowout_excluded") else priced).append((ev, r, m, side))
    priced.sort(key=lambda x: -x[0])
    o += ["## Priced markets (diagnostic side by paper EV)", "",
          "| # | Game | Tip (CT) | Market | Side | Line | Price | p model | p no-vig | Paper EV | Blend EV (exp.) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, (ev, r, m, side) in enumerate(priced, 1):
        a, h, tip = names.get(r["game_id"], ("?", "?", r["tipoff_utc"]))
        q = m["quote"]; price = q["price_a"] if side == m["sides"][0] else q["price_b"]
        line = "" if q["line"] is None else (f"{q['line']:g}" if m["market"] == "total"
                                             else f"{(q['line'] if side == 'home' else -q['line']):+g}")
        o.append(f"| {i} | {a} @ {h} | {parse_z(tip).astimezone(CT):%-I:%M %p} | {m['market']} | {side} | {line} | "
                 f"{price:+d} | {m['model_prob'][side]:.3f} | {m['market_novig_prob'][side]:.3f} | {ev*100:+.1f}% | "
                 f"{m['blend']['paper_ev_per_1u_at_price'][side]*100:+.1f}% |")
    if blowouts:
        o += ["", f"## Spreads excluded from best plays (|line| > {cfg['blowout_spread_abs']:g}: blowout-margin compression)", ""]
        for ev, r, m, side in blowouts:
            a, h, _ = names.get(r["game_id"], ("?", "?", ""))
            o.append(f"- {a} @ {h} spread {m['quote']['line']:+g}: model-best {side}, paper EV {ev*100:+.1f}% (not a best play)")
    if extra.get("ladders"):
        o += ["", "## Alt ladders and team totals (same projected mean/SD, normal; PAPER)", "",
              "| Game | Market | Line | Side | Price | p model | Paper EV | Blend EV (exp.) |", "|---|---|---|---|---|---|---|---|"]
        for L in sorted(extra["ladders"], key=lambda x: -max(x["paper_ev"])):
            a, h, _ = names.get(L["game_id"], ("?", "?", ""))
            i = 0 if L["paper_ev"][0] >= L["paper_ev"][1] else 1
            flag = " (blowout-excluded)" if L["blowout_excluded"] else ""
            o.append(f"| {a} @ {h} | {L['kind']}{flag} | {L['line']:g} | {L['sides'][i]} | {L['price'][i]:+d} | "
                     f"{L['model_prob'][i]:.3f} | {L['paper_ev'][i]*100:+.1f}% | {L['blend_ev'][i]*100:+.1f}% |")
    c1h = extra.get("c1h_shadow") or {}
    if c1h.get("rows") or c1h.get("skipped"):
        o += ["", "## First half detail: C1H (on card, unvalidated; PAPER / 0u)", "",
              "Frozen C1H (research/cbb_first_half, PREREG_cbb_1h.md): 1H mean = fitted share of DK's own FG main "
              "spread/total; fitted SDs. On the card by owner ruling (Dec 13 2026) and pooled with the full-game rows; "
              "the card selects plays only when the model weight is above 0. "
              "UNVALIDATED: the Dec 5-11 exploratory DK check showed no edge; the forward test starts Dec 13. "
              "1H moneyline assumes a tied half pushes.", "",
              "| Game | Market | Line | Best side | Price | p model | p DK no-vig | Paper EV |", "|---|---|---|---|---|---|---|---|"]
        for r in sorted(c1h.get("rows", []), key=lambda r: -max(r["ev_a"], r["ev_b"])):
            sa, sb_ = r["sides"]
            i = r["ev_a"] >= r["ev_b"]
            side, pr = (sa, r["price_" + sa]) if i else (sb_, r["price_" + sb_])
            pm, pmk = (r["p_a"], r["market_a"]) if i else (r["p_b"], 1 - r["market_a"])
            o.append(f"| {r['game']} | 1H {r['market']} | {'—' if r['line'] is None else format(r['line'], '+g')} | {side} | {pr:+.0f} | {pm:.3f} | {pmk:.3f} | "
                     f"{max(r['ev_a'], r['ev_b'])*100:+.1f}% |")
        for k in sorted({x["reason"] for x in c1h.get("skipped", [])}):
            o.append(f"- 1H not priced ({k}): {sum(x['reason'] == k for x in c1h['skipped'])} rows")
    o += ["", "## Market intake coverage (all supplied rows)", "",
          "Counts describe input rows, not unique markets. No absent market is assumed captured.",
          "PERIOD_NOT_IMPLEMENTED means the full-game adapter does not read the row: 1H rows are priced by the first-half model "
          "when the card shows First half detail, 2H/COMBO rows go to the second-half research sidecar, and player props are not priced here.", "",
          "| Period | Market | Admission state | Input rows |", "|---|---|---|---:|"]
    for c in extra.get("board_coverage", []):
        clean = lambda v: str(v).replace("|", "/").replace("\\n", " ").replace("\\r", " ")
        o.append(f"| {clean(c['period'])} | {clean(c['market'])} | {c['state']} | {c['rows']} |")
    o += [f"| {p} | {m} | NOT_SUPPLIED | 0 |" for p, m in extra.get("missing_families", [])]
    o += [f"| {p} | {m} | {st} | 0 |" for p, m, st in extra.get("coverage_inventory", [])]
    o += ["", f"Confirmed-neutral total row realignments (before price gates): {len(extra.get('neutral_total_realignments', []))}. "
          f"Confirmed-neutral side-dependent realignments (spread sign/prices, ML prices, TT home/away swapped exactly): "
          f"{len(extra.get('neutral_side_realignments', []))}."]
    for a in extra.get("neutral_resolved", []):
        o.append(f"- Neutral resolved for game {a['game_id']} ({a['venue']}): {a['evidence']}.")
    sb = extra.get("screenshot_bindings", [])
    if sb:
        o.append(f"Screenshot bindings (audited SCREENSHOT- keys, never DK ids; team totals must agree with the spread "
                 f"and total within {SCREENSHOT_TT_TOLERANCE:g} pts): "
                 f"{sum(a['status'] == 'BOUND' for a in sb)} of {len(sb)} games bound.")
        o += [f"- {a['game']}: {a['status']}" for a in sb if a["status"] != "BOUND"]
    o += ["", "## Withheld", ""]
    o += [f"- {g} {mk}: ladder row skipped ({why})" for g, mk, why in extra.get("ladders_skipped", [])]
    for r in card["rows"]:
        a, h, _ = names.get(r["game_id"], ("?", "?", ""))
        if r["status"] == "PASS":
            o.append(f"- {a} @ {h}: {r['pass_reason']}")
        else:
            o += [f"- {a} @ {h} {m['market']}: {m['pass_reason']}" for m in r["markets"] if m["status"] == "PASS"]
    o += [f"- {g} {mk}: board row unmatched ({why})" for g, mk, why in extra["quotes_unmatched"]]
    o += [f"- game {g}: venue registry: {why}" for g, why in extra["registry_unmatched"]]
    o += ["", f"Prior-game census: {extra['prior_census']} · quote census: {card['quote_census']}",
          f"Ledger: {extra['ledger']}" if extra.get("ledger") else "Ledger: not written (no --ledger)", ""]
    return "\n".join(o)

def _archive(priv, name, b):
    p = Path(priv) / f"{name}.raw.json"
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(b)

def replay(evidence_dir, season, out_dir):
    """SHADOW REPLAY: rebuild a card from a stored, decrypted evidence bundle.
    Read-only: never opens a ledger, never makes provider requests, reuses the original freeze
    time, and reports whether the replayed card matches the frozen original."""
    ev = Path(evidence_dir); cap = ev / "capture"
    def one(pattern):
        hits = sorted(cap.rglob(pattern))
        if len(hits) != 1: raise Hold(f"REPLAY_SOURCE_{pattern}_COUNT_{len(hits)}")
        return hits[0]
    original = json.loads((ev / "card" / "cbb_card.json").read_text())
    receipts = {r["source"]: r for r in json.loads((ev / "card" / "receipts.json").read_text())}
    rrec = json.loads(one("receipt.json").read_text())
    rec = [r for r in rrec["receipts"] if r.get("source") == "cbbd_ratings_adjusted"]
    ratings = one("cbbd_ratings_adjusted.json").read_bytes()
    today_raw = [p for p in cap.rglob("cbbd_games_*.raw.json") if not p.name.startswith(("cbbd_games_season", "cbbd_games_teams"))]
    if len(today_raw) != 1: raise Hold("REPLAY_SOURCE_TODAY_GAMES")
    man = json.loads(today_raw[0].with_name(today_raw[0].name.replace(".raw.json", ".manifest.json")).read_text())
    cbbd_venue = "cbbd_games_venue_registry" in (original.get("input_sha256") or {})
    raws = {"today": today_raw[0].read_bytes(), "season": one("cbbd_games_season.raw.json").read_bytes(),
            "boxes": one("cbbd_games_teams.raw.json").read_bytes(),
            "board": (ev / "board.csv").read_bytes()}
    if not cbbd_venue:
        raws["espn"] = one("espn_scoreboard.raw.json").read_bytes()
    checks = {"today": man.get("source_sha256"), "season": receipts.get("cbbd_games_season", {}).get("sha256"),
              "boxes": receipts.get("cbbd_games_teams", {}).get("sha256"),
              "board": receipts.get("dk_board", {}).get("sha256")}
    if cbbd_venue:
        if sha(raws["today"]) != str(original["input_sha256"]["cbbd_games_venue_registry"]).replace("sha256:", ""):
            raise Hold("REPLAY_SOURCE_HASH_MISMATCH_CBBD_VENUE")
    else:
        checks["espn"] = receipts.get("espn_scoreboard", {}).get("sha256")
    for k, want in checks.items():
        if sha(raws[k]) != str(want).replace("sha256:", ""): raise Hold(f"REPLAY_SOURCE_HASH_MISMATCH_{k.upper()}")
    if cbbd_venue:
        merged = _merge_cbbd_schedule(json.loads(raws["season"]), json.loads(raws["today"]))
        by_id = dict(enumerate(merged))
    else:
        by_id = {str(g.get("id")): g for g in json.loads(raws["season"])}
        by_id.update({str(g.get("id")): g for g in json.loads(raws["today"])})
    freeze = parse_z(original["freeze_utc"])
    card, names, extra = build(work=Path(out_dir) / "work", season=season, now_utc=freeze, games=list(by_id.values()),
                               boxes=json.loads(raws["boxes"]), observed_utc=man["local_observed_utc"],
                               ratings_body=ratings, ratings_receipt=rec[0] if len(rec) == 1 else None,
                               espn=None if cbbd_venue else json.loads(raws["espn"]),
                               espn_sha=None if cbbd_venue else receipts["espn_scoreboard"]["sha256"],
                               espn_captured=None if cbbd_venue else receipts["espn_scoreboard"]["observed_utc"],
                               **({"venue_source": "cbbd", "games_sha": sha(raws["today"]),
                                   "games_captured": man["local_observed_utc"],
                                   "venue_games": json.loads(raws["today"])} if cbbd_venue else {}),
                               board_rows=list(csv.DictReader(io.StringIO(raws["board"].decode("utf-8-sig")))),
                               board_captured_utc=receipts["dk_board"]["observed_utc"], ledger_path=None)
    strip = lambda c: [{k: v for k, v in r.items()} for r in c["rows"]]
    same = strip(card) == strip(original)
    md = ("# SHADOW REPLAY / 0u — not a pick, not frozen, no ledger write\n\n"
          f"Replay of card {original['card_sha256'][:12]} at its original freeze · rows identical to frozen card: **{same}**\n\n"
          + render(card, names, extra).replace("# SportsEdge CBB RUN IT card", "## Replayed card"))
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "cbb_replay.md").write_text(md)
    (out / "cbb_replay.json").write_text(json.dumps({"label": "SHADOW_REPLAY_0U", "matches_frozen": same, "card": card}, indent=1, sort_keys=True))
    return same

def _err_code(e):
    """Receipt-safe error: exception type plus the reason only when it is a plain upper-case code."""
    m = re.fullmatch(r"[A-Z][A-Z0-9_:]{2,80}", str(e))
    return f"{type(e).__name__}: {e}" if m else type(e).__name__

def _write_receipt(out_dir, run_id, now, card, extra, errors, ledger_path, sources=None):
    """run_receipt.json: what ran and what came out, including failures. Counts only; no provider bodies."""
    try:
        n_ledger = len(LG.read(ledger_path)) if ledger_path and Path(ledger_path).exists() else 0
    except Exception:  # a broken ledger is reported by the run itself
        n_ledger = None
    rec = {"input_coverage": sources, "label": "PAPER_0U", "run_id": str(run_id), "date_ct": now.astimezone(CT).date().isoformat(),
           "generated_utc": utcz(now), "ok": not errors and card is not None,
           "rows_pulled": None if extra is None else {"board_rows": extra["board_rows"], "slate_games": extra["slate_games"],
                                                     "prior_finals_used": extra["prior_census"].get("finals")},
           "games_projected": None if card is None else card["projected_rows"],
           "priced_markets": None if card is None else card["priced_market_rows"],
           "ladder_rows_priced": None if extra is None else len(extra["ladders"]),
           "ledger_rows": n_ledger, "errors": errors,
           "card_weight_model": CARD_EV_WEIGHT_MODEL,
           "card_status": "RESEARCH_ZERO_PLAYS" if CARD_EV_WEIGHT_MODEL <= 0 else "RANKED",
           "ledger_reconciliation": None if extra is None else extra.get("ledger"),
           "ladders_rejected_by_code": None if extra is None else dict(sorted(
               Counter(w.split(":")[0] for _, _, w in extra["ladders_skipped"]).items())),
           "unmatched": None if extra is None else {"quotes": len(extra["quotes_unmatched"]),
                                                    "registry": len(extra["registry_unmatched"]),
                                                    "ladders": len(extra["ladders_skipped"])}}
    try:
        out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
        (out / "run_receipt.json").write_text(json.dumps(rec, indent=1, sort_keys=True))
    except OSError:
        pass

def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--replay-evidence", help="decrypted evidence dir: SHADOW REPLAY, read-only, no ledger")
    a.add_argument("--board"); a.add_argument("--board-captured-utc")
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--private-dir"); a.add_argument("--out", required=True)
    a.add_argument("--ledger")
    a.add_argument("--factorial-sidecar", action="store_true", help="opt-in prospective research; no parent or ledger mutation")
    a.add_argument("--diagnostic-repeat", action="store_true",
                   help="retain previous game freezes; append unseen games only; report full current diagnostic")
    a.add_argument("--season-start-utc", help="UTC Z start of the prior-finals window; default Nov 1 of the season's start year (2026-11-01 for season 2027)")
    a.add_argument("--venue-source", choices=VENUE_SOURCES, default="espn",
                   help="venue registry source: espn (default, unchanged) or cbbd (CBBD schedule capture, no ESPN pull)")
    a.add_argument("--fixture-dir", help="offline captures (tests only): ratings.json receipt.json games.json boxes.json espn.json")
    a.add_argument("--now", help="ISO UTC override (tests only)")
    a.add_argument("--totals-order-verified", action="store_true",
                   help="this BOARD FORMAT is verified price_a=over; otherwise totals are withheld "
                        "unless rows carry totals_order=over_under/under_over")
    a.add_argument("--sd-margin", type=float); a.add_argument("--sd-total", type=float)
    a.add_argument("--blend-weight-model", type=float,
                   help="EXPERIMENTAL model weight in [0,1] (default 0.25; chronological test pending)")
    a.add_argument("--blowout-spread-abs", type=float)
    a.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", "local"))
    a.add_argument("--ratings-snapshots", help="owner-delivered Torvik/Haslametrics daily folders: CROSS-CHECK block "
                                               "only (ratings_crosscheck.json + card.md section); never the card")
    x = a.parse_args(argv)
    if x.replay_evidence:
        if x.ledger: print("BLOCKED Hold: REPLAY_NEVER_WRITES_LEDGER", file=sys.stderr); return 2
        try:
            same = replay(x.replay_evidence, x.season, x.out)
        except (Hold, PC.Pass, ValueError, OSError, KeyError) as e:
            print(f"BLOCKED {type(e).__name__}: {e}", file=sys.stderr); return 2
        print(f"SHADOW REPLAY done; matches frozen card: {same}")
        if not same:
            print("BLOCKED Hold: REPLAY_CARD_MISMATCH", file=sys.stderr)
            return 1
        return 0
    def blocked(code):
        print(f"BLOCKED Hold: {code}", file=sys.stderr)
        _write_receipt(x.out, x.run_id, datetime.now(timezone.utc), None, None, [f"Hold: {code}"], x.ledger)
        return 2
    if not x.board or not x.board_captured_utc:
        return blocked("BOARD_REQUIRED")
    if not Path(x.board).is_file():
        return blocked("BOARD_FILE_MISSING")
    season_start = x.season_start_utc or f"{x.season - 1}-11-01T00:00:00Z"
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", season_start): raise ValueError
        parse_z(season_start)
    except ValueError:
        return blocked("SEASON_START_UTC_INVALID")
    key = os.environ.get("CBBD_API_KEY")
    clock = (lambda: datetime.fromisoformat(x.now)) if x.now else (lambda: datetime.now(timezone.utc))
    half_source = None
    player_batches, player_capture_error, player_plan = [], None, None
    try:
        if not key and not x.fixture_dir: raise Hold("CBBD_API_KEY_ABSENT")
        if not x.private_dir: raise Hold("PRIVATE_DIR_REQUIRED")
        priv = Path(x.private_dir); priv.mkdir(mode=0o700, parents=True, exist_ok=False)
        if x.fixture_dir:
            fx = Path(x.fixture_dir); now = clock()
            ratings = (fx / "ratings.json").read_bytes(); rec = [json.loads((fx / "receipt.json").read_text())]
            graw, braw = (fx / "games.json").read_bytes(), (fx / "boxes.json").read_bytes()
            # With --venue-source cbbd the fixture needs no espn.json and ESPN bytes are never read.
            eraw = None if x.venue_source == "cbbd" else (fx / "espn.json").read_bytes()
            archived = [("cbbd_ratings_adjusted", ratings), ("cbbd_games", graw), ("cbbd_games_teams", braw)]
            if eraw is not None:
                archived.append(("espn_scoreboard", eraw))
            for n, b in archived:
                _archive(priv, n, b)
            games, boxes = json.loads(graw), json.loads(braw)
            espn = json.loads(eraw) if eraw is not None else None
            obs = utcz(now - timedelta(minutes=30))
            gcap = {"sha256": sha(graw), "observed_utc": obs}
            brec = {"source": "cbbd_games_teams", "bytes": len(braw), "sha256": sha(braw), "observed_utc": obs}
            erec = ({"source": "espn_scoreboard", "bytes": len(eraw), "sha256": sha(eraw), "observed_utc": obs}
                    if eraw is not None else {"sha256": None, "observed_utc": None})
        else:
            from sportsedge.validation import daily_ratings_capture as DR
            rc = DR.capture(priv / "ratings", [DR.cbbd_source(x.season)])
            rec = [r for r in rc["receipts"] if r["source"] == "cbbd_ratings_adjusted"]
            if len(rec) != 1 or rec[0]["state"] != "CAPTURED": raise Hold(f"RATINGS_{rec and rec[0]['state']}")
            ratings = (priv / "ratings" / rec[0]["file"]).read_bytes()
            now = clock()
            import cbbd_prospective_capture as CAP
            # capture_games allows at most one UTC day: use it for today's Central-time slate,
            # and a separate archived GET for season-to-date finals. Today's rows win on id overlap.
            day0 = datetime.combine(now.astimezone(CT).date(), datetime.min.time(), CT).astimezone(timezone.utc)
            gcap = CAP.capture_games(season=x.season, start_utc=utcz(day0),
                                     end_utc=utcz(day0 + timedelta(hours=24)), private_dir=priv / "games", key=key)
            today = json.loads(Path(gcap["raw_path"]).read_bytes())
            season_rows, srec = capture_chunked("cbbd_games_season", CAP.BASE, {"season": x.season},
                                                season_start, utcz(day0), priv / "games", key)
            if x.venue_source == "cbbd":
                by_id = dict(enumerate(_merge_cbbd_schedule(season_rows, today)))
            else:
                by_id = {str(g.get("id")): g for g in season_rows}
                by_id.update({str(g.get("id")): g for g in today})
            games = list(by_id.values())
            boxes, brec = capture_chunked("cbbd_games_teams", BOX_URL, {"season": x.season},
                                          season_start, utcz(now), priv / "games", key)
            if x.venue_source == "cbbd":
                # ESPN pulls are barred; the CBBD schedule capture is the venue registry source.
                espn, erec = None, {"sha256": None, "observed_utc": None}
            else:
                espn_url = f"{ESPN_URL}?" + urllib.parse.urlencode({"dates": now.astimezone(CT).strftime("%Y%m%d"),
                                                                     "groups": 50, "limit": 500})
                espn, erec = capture_raw("espn_scoreboard", espn_url, priv / "games")
            # At most four schedule-density bounded source calls, kept private.
            # Historical participation is not confirmed game-day availability.
            try:
                from cbbd_player_history import URL as PLAYER_URL, plan_player_windows
                player_plan = plan_player_windows(season_rows, season=x.season,
                                                  start_utc=season_start, end_utc=utcz(day0))
                for index, window in enumerate(player_plan["windows"]):
                    sub = priv / "games" / f"player_batch_{index}"
                    sub.mkdir(mode=0o700)
                    query = urllib.parse.urlencode({"season": x.season, "startDateRange": window["start_utc"],
                                                     "endDateRange": window["end_utc"]})
                    def bounded_player_get(url, secret):
                        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + secret,
                            "Accept": "application/json", "User-Agent": "SportsEdgeResearchCapture/1.0"})
                        body, ctype, _ = CAP._transport(req, 32 * 1024 * 1024)
                        if ctype != "application/json" or len(body) > 32 * 1024 * 1024 or secret.encode() in body:
                            raise Hold("PLAYER_SOURCE_BODY_REJECTED")
                        return body
                    _, receipt = capture_raw("cbbd_games_players", f"{PLAYER_URL}?{query}", sub, key,
                                              get=bounded_player_get)
                    player_batches.append(((sub / "cbbd_games_players.raw.json").read_bytes(), receipt))
            except (ValueError, OSError, TypeError, KeyError, Hold) as exc:
                player_capture_error = type(exc).__name__
                player_batches = []
            now = clock()
            half_source = ((priv / "games" / "cbbd_games_season.raw.json").read_bytes(),
                           {"format": "CBBD_GAMES_CAPTURE_V1", "provider": "collegebasketballdata",
                            "documented_endpoint": CAP.BASE, "source_sha256": srec["sha256"],
                            "source_bytes": srec["bytes"], "returned_rows": len(season_rows),
                            "season": x.season, "local_observed_utc": srec["observed_utc"]})
        board_raw = Path(x.board).read_bytes()
        board = list(csv.DictReader(io.StringIO(board_raw.decode("utf-8-sig"))))
        card, names, extra = build(work=Path(x.out) / "work", season=x.season, now_utc=now, games=games,
                                   boxes=boxes, observed_utc=gcap["observed_utc"], ratings_body=ratings,
                                   ratings_receipt=rec[0], espn=espn, espn_sha=erec["sha256"],
                                   espn_captured=erec["observed_utc"], board_rows=board,
                                   **({"venue_source": "cbbd", "games_sha": gcap["sha256"],
                                       "games_captured": gcap["observed_utc"],
                                       # Live runs verify against the unmerged capture of today's games, so the
                                       # recorded hash names the exact bytes and duplicate rows stay visible.
                                       **({} if x.fixture_dir else {"venue_games": today})}
                                      if x.venue_source == "cbbd" else {}),
                                   board_captured_utc=x.board_captured_utc, ledger_path=x.ledger,
                                   totals_order_verified=x.totals_order_verified,
                                   diagnostic_repeat=x.diagnostic_repeat,
                                   config={"sd_margin": x.sd_margin, "sd_total": x.sd_total,
                                           "blend_weight_model": x.blend_weight_model,
                                           "blowout_spread_abs": x.blowout_spread_abs})
    except (Hold, PC.Pass, ValueError, OSError, LG.LedgerError) as e:
        print(f"BLOCKED {type(e).__name__}: {e}", file=sys.stderr)
        _write_receipt(x.out, x.run_id, clock(), None, None, [_err_code(e)], x.ledger)
        return 2
    receipts = [{"source": "cbbd_ratings_adjusted", **{k: rec[0].get(k) for k in ("bytes", "sha256", "observed_utc")}},
                {"source": "cbbd_games", "sha256": gcap["sha256"], "observed_utc": gcap["observed_utc"],
                 **({"supplier_published_utc": None, "publication_status": CBBD_LOCAL_CLOCK}
                    if x.venue_source == "cbbd" else {})},
                brec, *([erec] if x.venue_source != "cbbd" else []), *([srec] if not x.fixture_dir else []), {"source": "dk_board", "bytes": len(board_raw), "sha256": sha(board_raw),
                             "observed_utc": x.board_captured_utc}]
    out = Path(x.out); out.mkdir(parents=True, exist_ok=True)
    (out / "c1h_shadow.json").write_text(json.dumps({"label": "PAPER_0U_C1H_ON_CARD_UNVALIDATED", **extra["c1h_shadow"]},
                                                    sort_keys=True, indent=1, allow_nan=False))
    if half_source is not None:
        from cbbd_half_evidence import fit_full_to_first_half, project_first_halves
        try:
            fit = fit_full_to_first_half(*half_source, asof_utc=card["freeze_utc"])
        except (ValueError, TypeError, KeyError) as exc:
            fit = {"status": "BLOCK_HALF_SOURCE", "share_of_final_points": None,
                   "reason": type(exc).__name__, "approved_stake_u": 0}
        extra["half_fit"] = fit
        extra["half_projections"] = project_first_halves(card, fit)
        (out / "half_research.json").write_text(json.dumps(
            {"label": "PAPER_0U", "fit": fit, "rows": extra["half_projections"]},
            sort_keys=True, indent=1, allow_nan=False))
    if half_source is not None:
        from cbbd_half_evidence import fit_full_to_second_half, project_second_halves
        try:
            second_fit = fit_full_to_second_half(*half_source, asof_utc=card["freeze_utc"])
        except (ValueError, TypeError, KeyError) as exc:
            second_fit = {"status": "BLOCK_H2_SOURCE", "share_of_final_points": None,
                          "reason": type(exc).__name__, "approved_stake_u": 0}
        extra["second_half_fit"] = second_fit
        extra["second_half_projections"] = project_second_halves(card, second_fit)
        (out / "second_half_research.json").write_text(json.dumps(
            {"label": "PAPER_0U", "fit": second_fit, "rows": extra["second_half_projections"]},
            sort_keys=True, indent=1, allow_nan=False))
    if half_source is not None:
        from cbbd_player_history import collect_batches
        try:
            if not player_batches:
                raise Hold("PLAYER_CAPTURE_UNAVAILABLE")
            player_report = collect_batches(player_batches, half_source[0], srec,
                                             season=x.season, asof_utc=card["freeze_utc"])
            player_report["capture_plan"] = player_plan
            (out / "player_history_research.json").write_text(json.dumps(player_report, sort_keys=True,
                                                                         allow_nan=False))
            extra["player_history"] = {k: v for k, v in player_report.items() if k not in ("historical_baselines", "batches")}
            from cbbd_player_history import slate_history_coverage
            slate_players = slate_history_coverage(card, player_report)
            (out / "slate_player_history_research.json").write_text(json.dumps(slate_players, sort_keys=True, allow_nan=False))
            extra["slate_player_history"] = {k: v for k, v in slate_players.items() if k != "rows"}
            receipts.extend(r for _, r in player_batches)
            from cbbd_player_history import conditional_player_means
            conditional = conditional_player_means(card, player_report)
            (out / "conditional_player_means_research.json").write_text(
                json.dumps(conditional, sort_keys=True, allow_nan=False))
            extra["conditional_player_means"] = {k: v for k, v in conditional.items()
                                                   if k not in ("rows", "source_batches")}
        except (ValueError, TypeError, KeyError, OSError, Hold) as exc:
            extra["player_history"] = {"label": "BLOCK_PLAYER_HISTORY", "reason": player_capture_error or type(exc).__name__,
                                       "historical_players": 0, "confirmed_activity": False, "approved_stake_u": 0}
    (out / "cbb_card.json").write_text(json.dumps(card, indent=1, sort_keys=True))
    (out / "receipts.json").write_text(json.dumps(receipts, indent=1))
    from research.cbb_calibration import cal_r1 as CAL
    cal_rows, cal_skipped = [], []
    for ev in ev_report_rows(card, extra):
        if ev["market"] not in CAL.FAMILY:
            continue
        try:
            cal_rows.append(CAL.private_row(ev, sha(board_raw)))
        except ValueError as exc:
            cal_skipped.append([ev["game_id"], ev["market"], ev["side"], str(exc)])
    (out / "challenger_cal_r1.json").write_text(json.dumps(   # private: p_rep + K reveal the DK price
        {"label": "CHALLENGER_CAL_R1_PRIVATE_PAPER_0U", "K": CAL.K, "approved_stake_u": 0,
         "rows": cal_rows, "skipped": cal_skipped}, sort_keys=True, indent=1, allow_nan=False))
    # CBB-P1 (research/cbb_pace_p1/TEST_PLAN.md): forward-window sidecar only; never changes the card.
    from research.cbb_pace_p1 import p1 as P1C
    p1_markets = ("moneyline", "spread", "total", "team_total_home", "team_total_away")
    p1_rows, p1_skipped = P1C.reprice(card, [ev for ev in ev_report_rows(card, extra) if ev["market"] in p1_markets],
                                      prior_games(games, boxes, gcap["observed_utc"], x.season)[0])
    (out / "challenger_cbb_p1.json").write_text(json.dumps(   # private: lines + p_dk reveal the DK price
        {"label": P1C.LABEL, "sd": [P1C.SD_MARGIN, P1C.SD_TOTAL, P1C.SD_TEAM], "approved_stake_u": 0,
         "rows": p1_rows, "skipped": p1_skipped}, sort_keys=True, indent=1, allow_nan=False))
    (out / "challenger_cbb_r1.json").write_text(json.dumps(
        {"label": R1.LABEL, "team_total_sd_factor": R1.TEAM_TOTAL_SD_FACTOR, "approved_stake_u": 0,
         "rows": extra["challenger_r1"]}, sort_keys=True, indent=1, allow_nan=False))
    if x.factorial_sidecar:
        if x.fixture_dir or x.now:
            print("FACTORIAL_SIDECAR BLOCK_FIXTURE_OR_OVERRIDE", file=sys.stderr)
        else:
            from research.cbb_hca.collect_sidecar import discover_and_record
            try:
                result = discover_and_record(out / "cbb_card.json", priv, priv / "factorial_sidecar")
                print("FACTORIAL_SIDECAR", result["state"], result["forecasts_written"])
            except (ValueError, KeyError, TypeError, OSError) as exc:
                print("FACTORIAL_SIDECAR BLOCK_SOURCE_CONTRACT", type(exc).__name__, file=sys.stderr)
    md = render(card, names, extra) + (
        f"\n## CBB-R1a challenger (paper, 0u, NOT the card)\n\n{len(extra['challenger_r1'])} team-total rows repriced at "
        f"team SD = total SD x {R1.TEAM_TOTAL_SD_FACTOR} in challenger_cbb_r1.json; preregistered forward test, "
        "research/cbb_r1/PREREG_CBB_R1.md.\n") + "\n## Source receipts\n\n" + "\n".join(
        f"- {r['source']}: sha256 {str(r['sha256']).replace('sha256:', '')[:16]}…" for r in receipts) + "\n"
    if x.ratings_snapshots:   # cross-check only: computed after the card is written, never feeds it
        import cbb_ratings_snapshots as RS
        try:
            block = RS.cross_check(card, names, RS.load(x.ratings_snapshots))
        except (ValueError, OSError, KeyError, TypeError) as exc:
            block = {"label": RS.LABEL, "status": "BLOCK_RATINGS_SNAPSHOTS", "reason": type(exc).__name__,
                     "approved_stake_u": 0, "rows": []}
        block["comparison_status_counts"] = dict(Counter(
            src + "/" + info["status"] for row in block["rows"]
            for src, info in row["sources"].items()))
        (out / "ratings_crosscheck.json").write_text(json.dumps(block, sort_keys=True, indent=1, allow_nan=False))
        md += RS.render(block) if block["rows"] else f"\n## Ratings snapshot cross-check\n\n{block.get('status', 'NO_ROWS')}\n"
    (out / "cbb_card.md").write_text(md)
    sources = {"receipt_counts": dict(Counter(r["source"] for r in receipts))}
    _write_receipt(x.out, x.run_id, now, card, extra, [], x.ledger, sources)
    print(f"slate {extra['slate_games']}, projected {card['projected_rows']}, priced {card['priced_market_rows']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
