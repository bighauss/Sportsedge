"""SportsEdge RUN IT bridge: issue-comment requests -> validated inputs for the existing runners.

ChatGPT posts ONE fenced block on the RUN IT queue issue (#583):

    ```sportsedge-run-it
    {"schema": "sportsedge-run-it-v1", "request_id": "cbb-2026-11-28-a",
     "sport": "CBB", "capture_source": "screenshot", "captured_utc": "2026-11-28T17:05:00Z",
     "part": 1, "parts": 2, "board_csv": "<CBB board CSV, header on part 1 only>"}
    ```

CFB uses "lines_json" (models/cfb/lines/*.json shape). Nothing here prices anything:
it validates fail-closed, reconciles order-independently and writes inputs for the
unmodified runners, recording every excluded row/market with a reason.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from decimal import Decimal
from datetime import datetime, timedelta, timezone

SCHEMA = "sportsedge-run-it-v1"
FENCE = re.compile(r"```sportsedge-run-it[ \t]*\r?\n(.*?)\r?\n```", re.S)
REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
SPORTS = {"CBB", "CFB", "NFL"}
SOURCES = {"screenshot", "muse", "pdf"}
MAX_AGE = timedelta(hours=6)      # capture age at request time
SKEW = timedelta(minutes=5)       # tolerated clock skew for "future" stamps
CBB_HEADER = ["sport", "away", "home", "market", "line", "price_a", "price_b", "period",
              "player", "dk_event_id", "tip_utc", "captured_utc", "source", "note"]
CBB_TWO_SIDED = {"SPREAD", "TOTAL", "ML", "ALT_SPREAD", "ALT_TOTAL", "TT_HOME", "TT_AWAY",
                 "BOTH_TEAM_TOTAL"}
# DK milestone ladders (yes-price only); exactly the families models/cbb/cbb_run_it.py prices.
CBB_MILESTONES = {"PLAYER_POINTS_AT_LEAST", "PLAYER_REBOUNDS_AT_LEAST", "PLAYER_ASSISTS_AT_LEAST",
                  "PLAYER_THREES_AT_LEAST", "PLAYER_PRA_AT_LEAST", "PLAYER_PR_AT_LEAST",
                  "PLAYER_PA_AT_LEAST"}
# One live main line per event/period: a new main line REPLACES the old one (ladders keep every line).
CBB_MAIN_LINE = {"SPREAD", "TOTAL", "ML"}
# Accepted spelling -> the label models/cbb/cbb_run_it.py and the C1H/C2H adapters read.
CBB_PERIODS = {"FG": "FG", "1H": "1H", "H1": "1H", "2H": "2H", "H2": "2H"}
AMERICAN = re.compile(r"[+-]?\d{3,5}")


class BridgeError(ValueError):
    """A request-level rejection. str(err) is a plain code safe to post publicly."""


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise BridgeError("REQUEST_DUPLICATE_KEY")
        out[k] = v
    return out


def _ts(s, code="REQUEST_CAPTURE_TIME"):
    if not isinstance(s, str) or not STAMP.fullmatch(s):
        raise BridgeError(code)
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise BridgeError(code) from None


def american_ok(v):
    """Legitimate American odds: |odds| >= 100, from a string or int/float in a JSON doc."""
    if isinstance(v, bool):
        return False
    if isinstance(v, str):
        if not AMERICAN.fullmatch(v.strip()):
            return False
        v = int(v)
    if not isinstance(v, (int, float)) or not math.isfinite(v):
        return False
    return abs(v) >= 100 and float(v).is_integer()


def finite_number(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, str):
        try:
            v = float(v)
        except ValueError:
            return False
    return isinstance(v, (int, float)) and math.isfinite(v)


def canon_line(v):
    """Exact decimal canonical form: '4.50', '+4.5', '4.5' -> '4.5'; '-0' -> '0'; never rounds."""
    if v in ("", None):
        return ""
    d = Decimal(str(v).strip())
    if d == 0:
        return "0"
    out = format(d.normalize(), "f")
    return out


def canon_price(v):
    """'170', '+170', '+0170' -> '+170'; '-205' -> '-205'."""
    return f"{int(v):+d}"


# Plausible DK line ranges per market family; outside -> refused, never "fixed".
# Full-game bounds must not be applied to H1/H2: a real half total (68.5) was refused,
# and a full-game total pasted onto a half (148.5) was kept. Half bands are the
# ones already stated for this repair: total 35-140, team total 10-85, spread +/-40.
CBB_LINE_BOUNDS = {"SPREAD": (-60, 60), "ALT_SPREAD": (-60, 60), "TOTAL": (80, 250), "ALT_TOTAL": (80, 250),
                   "TT_HOME": (20, 150), "TT_AWAY": (20, 150), "BOTH_TEAM_TOTAL": (20, 150)}
CBB_HALF_LINE_BOUNDS = {"SPREAD": (-40, 40), "ALT_SPREAD": (-40, 40), "TOTAL": (35, 140), "ALT_TOTAL": (35, 140),
                        "TT_HOME": (10, 85), "TT_AWAY": (10, 85), "BOTH_TEAM_TOTAL": (10, 85)}
MILESTONE_BOUNDS = (0.5, 100)


def _line_reason(market, line, period="FG"):
    if market == "ML":
        return "ROW_LINE_INVALID" if line else None
    if not isinstance(line, str) or not re.fullmatch(r"[+-]?(\d+(\.\d+)?|\.\d+)", line.strip()):
        return "ROW_LINE_INVALID"   # rejects '', nan, inf, 1e-10 scientific notation
    x = Decimal(line.strip())
    table = CBB_HALF_LINE_BOUNDS if period in ("H1", "H2", "1H", "2H") else CBB_LINE_BOUNDS
    lo, hi = table.get(market, MILESTONE_BOUNDS)
    if not lo <= x <= hi:
        return "ROW_LINE_OUT_OF_RANGE"
    if (x * 2) % 1 != 0:
        return "ROW_LINE_INVALID"   # DK lines are whole or half points
    return None


def parse_comment(body):
    """Return the request dict in a comment, or None if the comment holds no request."""
    blocks = FENCE.findall(body or "")
    if not blocks:
        if "```sportsedge-run-it" in (body or ""):
            raise BridgeError("REQUEST_FENCE_UNCLOSED")
        return None
    if (body or "").count("```sportsedge-run-it") != len(blocks):
        raise BridgeError("REQUEST_MULTIPLE_BLOCKS")
    if len(blocks) != 1:
        raise BridgeError("REQUEST_MULTIPLE_BLOCKS")
    try:
        req = json.loads(blocks[0], object_pairs_hook=_no_dupes,
                         parse_constant=lambda c: (_ for _ in ()).throw(BridgeError("REQUEST_NONFINITE")))
    except BridgeError:
        raise
    except (ValueError, RecursionError):
        raise BridgeError("REQUEST_JSON") from None
    if not isinstance(req, dict) or req.get("schema") != SCHEMA:
        raise BridgeError("REQUEST_SCHEMA")
    rid = req.get("request_id")
    if not isinstance(rid, str) or not REQUEST_ID.fullmatch(rid):
        raise BridgeError("REQUEST_ID")
    sport = req.get("sport")
    if not isinstance(sport, str):
        raise BridgeError("REQUEST_SPORT")
    if sport not in SPORTS:
        raise BridgeError("REQUEST_SPORT")
    if not isinstance(req.get("capture_source"), str) or req["capture_source"] not in SOURCES:
        raise BridgeError("REQUEST_CAPTURE_SOURCE")
    _ts(req.get("captured_utc"))
    part, parts = req.get("part", 1), req.get("parts", 1)
    if type(part) is not int or type(parts) is not int or not 1 <= part <= parts <= 20:
        raise BridgeError("REQUEST_PARTS")
    if sport == "NFL":
        allowed = {"schema", "request_id", "sport", "capture_source", "captured_utc",
                   "part", "parts", "week", "hold_teams", "games_csv", "props_csv", "inactive_players"}
        if set(req) - allowed:
            raise BridgeError("REQUEST_UNKNOWN_FIELD")
        if type(req.get("week")) is not int or not 1 <= req["week"] <= 22:
            raise BridgeError("REQUEST_WEEK")
        if not isinstance(req.get("hold_teams", ""), str) or not NFL_HOLD.fullmatch(req.get("hold_teams", "")):
            raise BridgeError("REQUEST_HOLD_TEAMS")
        ina = req.get("inactive_players", [])
        if not isinstance(ina, list) or not all(isinstance(x, str) and NFL_INACTIVE.fullmatch(x) for x in ina):
            raise BridgeError("REQUEST_INACTIVE")
        for k in ("games_csv", "props_csv"):
            if not isinstance(req.get(k, ""), str):
                raise BridgeError("REQUEST_PAYLOAD_TYPE")
        if part == 1 and not req.get("games_csv"):
            raise BridgeError("REQUEST_PAYLOAD_MISSING")
        return req
    payload_key = "board_csv" if sport == "CBB" else "lines_json"
    allowed = {"schema", "request_id", "sport", "capture_source", "captured_utc",
               "part", "parts", payload_key}
    if set(req) - allowed:
        raise BridgeError("REQUEST_UNKNOWN_FIELD")
    if payload_key not in req:
        raise BridgeError("REQUEST_PAYLOAD_MISSING")
    if sport == "CBB" and not isinstance(req["board_csv"], str):
        raise BridgeError("REQUEST_PAYLOAD_TYPE")
    if sport == "CFB" and not isinstance(req["lines_json"], dict):
        raise BridgeError("REQUEST_PAYLOAD_TYPE")
    return req


def assemble(parts_in):
    """Join the parts of one request. Returns None while parts are still missing."""
    first = parts_in[0]
    n = first.get("parts", 1)
    by_part = {}
    for p in parts_in:
        for k in ("request_id", "sport", "capture_source", "captured_utc"):
            if p.get(k) != first.get(k):
                raise BridgeError("REQUEST_PARTS_DISAGREE")
        if p.get("parts", 1) != n:
            raise BridgeError("REQUEST_PARTS_DISAGREE")
        i = p.get("part", 1)
        if i in by_part and by_part[i] != p:
            raise BridgeError("REQUEST_PART_CONFLICT")
        by_part[i] = p
    if set(by_part) != set(range(1, n + 1)):
        return None
    ordered = [by_part[i] for i in range(1, n + 1)]
    if first["sport"] == "NFL":
        out = dict(first, part=1, parts=1)
        for k in ("games_csv", "props_csv"):
            lines, hdr = [], None
            for p in ordered:
                for ln in (p.get(k) or "").strip("\n").splitlines():
                    if hdr is None:
                        hdr = ln
                    elif ln == hdr:
                        continue
                    lines.append(ln)
            out[k] = "\n".join(lines)
        return out
    if first["sport"] == "CBB":
        text = "\n".join(p["board_csv"].strip("\n") for p in ordered)
        return dict(first, part=1, parts=1, board_csv=text)
    if n != 1:
        raise BridgeError("REQUEST_CFB_SINGLE_PART")
    return dict(first)


def _check_capture(captured_utc, now):
    cap = _ts(captured_utc)
    if now - cap > MAX_AGE:
        raise BridgeError("BLOCK_CAPTURE_STALE")
    if cap - now > SKEW:
        raise BridgeError("BLOCK_CAPTURE_IN_FUTURE")
    return cap


def _cbb_row_reason(r, now, request_cap):
    if r["sport"] != "CBB":
        return "ROW_SPORT"
    if not r["away"] or not r["home"] or r["away"] == r["home"]:
        return "ROW_TEAM_IDENTITY"
    m = r["market"]
    one_sided = m in CBB_MILESTONES
    if m not in CBB_TWO_SIDED and not one_sided:
        return "ROW_MARKET_UNSUPPORTED"
    if r["period"] not in CBB_PERIODS:
        return "ROW_PERIOD_UNSUPPORTED"
    if not r["dk_event_id"].isdigit():
        return "ROW_EVENT_IDENTITY"
    if one_sided and not r["player"]:
        return "ROW_PLAYER_IDENTITY"
    if not one_sided and r["player"]:
        return "ROW_MARKET_IDENTITY"
    why = _line_reason(m, r["line"], r["period"])
    if why:
        return why
    if not american_ok(r["price_a"]):
        return "ROW_MISSING_PRICE"
    if one_sided:
        if r["price_b"] and not american_ok(r["price_b"]):
            return "ROW_BAD_OPPOSING_PRICE"
    elif not american_ok(r["price_b"]):
        return "ROW_MISSING_OPPOSING_PRICE"
    try:
        tip = _ts(r["tip_utc"], "ROW_TIMESTAMP")
        cap = _ts(r["captured_utc"], "ROW_TIMESTAMP")
    except BridgeError as e:
        return str(e)
    if tip <= now:
        return "ROW_STARTED"
    if cap - now > SKEW or cap > request_cap + SKEW:
        return "ROW_CAPTURE_IN_FUTURE"
    if cap >= tip:
        return "ROW_CAPTURED_AFTER_START"
    if now - cap > MAX_AGE:
        return "ROW_STALE"
    return None


def normalize_cbb(board_csv, captured_utc, now, *, mainline_only=False):
    """Validate and reconcile CBB rows. Returns (csv_text, exclusions, counts).

    Reconciliation is order-independent: rows are grouped by market identity and the
    unique newest capture wins; several different quotes at the newest timestamp drop
    the whole group as a conflict; identical copies collapse as duplicates.
    """
    if not isinstance(board_csv, str):
        raise BridgeError("REQUEST_PAYLOAD_TYPE")
    request_cap = _check_capture(captured_utc, now)
    try:
        rows = list(csv.reader(io.StringIO(board_csv), strict=mainline_only))
    except csv.Error:
        raise BridgeError("BOARD_CSV") from None
    if not rows or [h.strip() for h in rows[0]] != CBB_HEADER:
        raise BridgeError("BOARD_HEADER")
    excluded, groups, rows_in, valid = [], {}, 0, []
    for n, raw in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in raw):
            continue
        rows_in += 1
        if len(raw) != len(CBB_HEADER):
            excluded.append({"row": n, "reason": "ROW_COLUMN_COUNT"})
            continue
        r = dict(zip(CBB_HEADER, (c.strip() for c in raw)))
        if mainline_only:
            note = r["note"].strip().upper()
            if (r["market"].startswith("ALT_") or r["market"] in CBB_MILESTONES
                    or note in {"ALT", "ALTERNATE", "ALT_SPREAD", "ALT_TOTAL"}):
                excluded.append({"row": n, "reason": "ROW_ALTERNATE_OUT_OF_SCOPE",
                                 "market": r["market"], "player": r["player"]})
                continue
            if note == "HELD_ORIENTATION_UNVERIFIED":
                excluded.append({"row": n, "reason": "HELD_ORIENTATION_UNVERIFIED",
                                 "market": r["market"], "player": r["player"]})
                continue
        why = _cbb_row_reason(r, now, request_cap)
        if why:
            excluded.append({"row": n, "reason": why, "market": r["market"], "player": r["player"]})
            continue
        r["period"] = CBB_PERIODS[r["period"]]
        r["line"] = canon_line(r["line"])
        r["price_a"] = canon_price(r["price_a"])
        r["price_b"] = canon_price(r["price_b"]) if r["price_b"] else ""
        valid.append((n, r))
    # One DK event id must name one matchup and one tip; any disagreement poisons the event.
    ident = {}
    for _, r in valid:
        ident.setdefault(r["dk_event_id"], set()).add((r["away"], r["home"], r["tip_utc"]))
    bad_events = {e for e, ids in ident.items() if len(ids) > 1}
    for n, r in valid:
        if r["dk_event_id"] in bad_events:
            excluded.append({"row": n, "reason": "EVENT_IDENTITY_CONFLICT", "market": r["market"]})
            continue
        line_key = "" if r["market"] in CBB_MAIN_LINE else r["line"]
        key = (r["dk_event_id"], r["market"], r["period"], r["player"], line_key)
        groups.setdefault(key, []).append((n, r))
    good = []
    for key, members in groups.items():
        newest = max(r["captured_utc"] for _, r in members)
        top = [(n, r) for n, r in members if r["captured_utc"] == newest]
        for n, r in members:
            if r["captured_utc"] != newest:
                excluded.append({"row": n, "reason": "SUPERSEDED_BY_NEWER_CAPTURE"})
        quotes = {(r["line"], r["price_a"], r["price_b"]) for _, r in top}
        if len(quotes) > 1:
            for n, _ in top:
                excluded.append({"row": n, "reason": "CONFLICT_SAME_TIMESTAMP"})
            continue
        # Deterministic representative regardless of input order (metadata like note may differ).
        top.sort(key=lambda t: (tuple(t[1][h] for h in CBB_HEADER), t[0]))
        good.append(top[0])
        for n, _ in top[1:]:
            excluded.append({"row": n, "reason": "DUPLICATE"})
    if not good:
        raise BridgeError("BLOCK_NO_VALID_ROWS")
    # Canonical order (not input order) so any permutation yields the same receipt.
    good.sort(key=lambda t: tuple(t[1][h] for h in CBB_HEADER))
    out = io.StringIO()
    w = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writerow(CBB_HEADER)
    for _, r in good:
        w.writerow([r[h] for h in CBB_HEADER])
    excluded.sort(key=lambda e: (e["row"], e["reason"]))
    return out.getvalue(), excluded, {"rows_in": rows_in, "rows_kept": len(good),
                                      "rows_excluded": len(excluded)}


# CFB markets in the models/cfb/lines JSON shape: name -> (line field or None, side-A price, side-B price)
CFB_MARKETS = {
    "SPREAD": ("spread", "spreadHomeOdds", "spreadAwayOdds"),
    "TOTAL": ("overUnder", "overOdds", "underOdds"),
    "ML": (None, "homeMoneyline", "awayMoneyline"),
    "H1_SPREAD": ("h1Spread", "h1HomeOdds", "h1AwayOdds"),
    "H1_TOTAL": ("h1Total", "h1Over", "h1Under"),
    "TT_HOME": ("homeTT", "homeTTOver", "homeTTUnder"),
    "TT_AWAY": ("awayTT", "awayTTOver", "awayTTUnder"),
}
CFB_GAME_FIELDS = {"kickoff_ct", "kickoff_utc", "awayTeam", "homeTeam", "dk_event_id"}
CFB_PROP_MARKETS = {"pass_yds", "rush_yds", "rec_yds"}   # what models/cfb/cfb_run_it.py prices
CFB_PROP_FIELDS = {"away", "home", "player", "teamAbbr", "market", "line", "overOdds", "truncated"}


def kickoff_ct(ko):
    from zoneinfo import ZoneInfo
    t = ko.astimezone(ZoneInfo("America/Chicago"))
    return t.strftime("%I:%M %p").lstrip("0")


def _cfb_market_fields():
    out = set()
    for line, a, b in CFB_MARKETS.values():
        out |= {f for f in (line, a, b) if f}
    return out


def normalize_cfb(lines_json, captured_utc, now):
    """Fail-closed CFB intake. Each market needs its line (if any) and BOTH prices; an
    incomplete market is removed from the game and listed. A matchup quoted twice with any
    disagreement drops the matchup (no first-wins). Props pass through untouched; the
    runner prices them (one-sided DK yes-prices) and the bridge only counts them."""
    request_cap = _check_capture(captured_utc, now)
    if not isinstance(lines_json, dict) or not isinstance(lines_json.get("lines"), list) \
            or not lines_json["lines"]:
        raise BridgeError("BLOCK_NO_VALID_ROWS")
    known = CFB_GAME_FIELDS | _cfb_market_fields()
    excluded, by_matchup, ko_of = [], {}, {}
    for i, g in enumerate(lines_json["lines"]):
        if not isinstance(g, dict):
            excluded.append({"row": i, "reason": "ROW_SHAPE"})
            continue
        away, home = g.get("awayTeam"), g.get("homeTeam")
        if not isinstance(away, str) or not isinstance(home, str) or not away.strip() \
                or not home.strip() or away.strip() == home.strip():
            excluded.append({"row": i, "reason": "ROW_TEAM_IDENTITY"})
            continue
        if set(g) - known:
            excluded.append({"row": i, "reason": "ROW_UNKNOWN_FIELD", "matchup": f"{away}@{home}"})
            continue
        # A bare "11:00 AM" has no date, so it can never prove a game has not started.
        if "kickoff_utc" not in g:
            excluded.append({"row": i, "reason": "ROW_KICKOFF_UTC_REQUIRED", "matchup": f"{away}@{home}"})
            continue
        try:
            ko = _ts(g["kickoff_utc"], "ROW_TIMESTAMP")
        except BridgeError:
            excluded.append({"row": i, "reason": "ROW_TIMESTAMP", "matchup": f"{away}@{home}"})
            continue
        if ko <= now or ko <= request_cap:
            excluded.append({"row": i, "reason": "ROW_STARTED", "matchup": f"{away}@{home}"})
            continue
        if "kickoff_ct" in g and g["kickoff_ct"] != kickoff_ct(ko):
            excluded.append({"row": i, "reason": "ROW_KICKOFF_CT_MISMATCH", "matchup": f"{away}@{home}"})
            continue
        by_matchup.setdefault((away.strip(), home.strip()), []).append((i, g))
        ko_of[(away.strip(), home.strip())] = ko
    good = []
    for (away, home), members in by_matchup.items():
        if len(members) > 1:
            first = members[0][1]
            reason = "DUPLICATE" if all(m == first for _, m in members) else "CONFLICT_SAME_TIMESTAMP"
            if reason == "CONFLICT_SAME_TIMESTAMP":
                for i, _ in members:
                    excluded.append({"row": i, "reason": reason, "matchup": f"{away}@{home}"})
                continue
            for i, _ in members[1:]:
                excluded.append({"row": i, "reason": reason, "matchup": f"{away}@{home}"})
        i, g = members[0]
        clean = {k: g[k] for k in CFB_GAME_FIELDS if k in g}
        clean["kickoff_ct"] = kickoff_ct(ko_of[(away, home)])
        for mkt, (line, a, b) in CFB_MARKETS.items():
            fields = [f for f in (line, a, b) if f]
            present = [f for f in fields if g.get(f) is not None]
            if not present:
                continue  # not offered on the board
            ok = len(present) == len(fields) and american_ok(g[a]) and american_ok(g[b]) \
                and (line is None or finite_number(g[line]))
            if ok:
                clean.update({f: g[f] for f in fields})
            else:
                excluded.append({"row": i, "reason": "MARKET_INCOMPLETE_OR_INVALID",
                                 "matchup": f"{away}@{home}", "market": mkt})
        if not any(k in clean for k in _cfb_market_fields()):
            excluded.append({"row": i, "reason": "ROW_NO_COMPLETE_MARKET", "matchup": f"{away}@{home}"})
            continue
        good.append(clean)
    if not good:
        raise BridgeError("BLOCK_NO_VALID_ROWS")
    good.sort(key=lambda g: (g["awayTeam"], g["homeTeam"]))
    props_in = lines_json.get("props", [])
    if not isinstance(props_in, list):
        raise BridgeError("REQUEST_PAYLOAD_TYPE")
    kept_games = {(g["awayTeam"].strip(), g["homeTeam"].strip()) for g in good}
    props, seen_props = [], {}
    for j, pr in enumerate(props_in):
        why = None
        if not isinstance(pr, dict) or set(pr) - CFB_PROP_FIELDS:
            why = "PROP_SHAPE"
        elif not isinstance(pr.get("away"), str) or not isinstance(pr.get("home"), str) \
                or (pr["away"].strip(), pr["home"].strip()) not in kept_games:
            why = "PROP_GAME_NOT_ACCEPTED"
        elif not isinstance(pr.get("player"), str) or not pr["player"].strip():
            why = "PROP_PLAYER_IDENTITY"
        elif not isinstance(pr.get("teamAbbr"), str) or not re.fullmatch(r"[A-Z&]{2,6}", pr["teamAbbr"]):
            why = "PROP_TEAM_IDENTITY"   # same-name players on both teams must not merge
        elif not isinstance(pr.get("market"), str) or pr["market"] not in CFB_PROP_MARKETS:
            why = "PROP_MARKET_UNSUPPORTED"
        elif not finite_number(pr.get("line")) or isinstance(pr.get("line"), str):
            why = "PROP_LINE_INVALID"
        elif not american_ok(pr.get("overOdds")) or isinstance(pr.get("overOdds"), str):
            why = "PROP_MISSING_PRICE"
        elif not isinstance(pr.get("truncated", False), bool):
            why = "PROP_SHAPE"
        if why:
            excluded.append({"row": f"prop{j}", "reason": why})
            continue
        key = (pr["away"].strip(), pr["home"].strip(), pr["teamAbbr"], pr["player"].strip(), pr["market"],
               float(pr["line"]))
        if key in seen_props:
            same = seen_props[key][1] == pr
            excluded.append({"row": f"prop{j}", "reason": "DUPLICATE" if same else "PROP_CONFLICT"})
            if not same and seen_props[key][0] is not None:
                excluded.append({"row": f"prop{seen_props[key][0]}", "reason": "PROP_CONFLICT"})
                seen_props[key] = (None, None)
            continue
        seen_props[key] = (j, pr)
    props = [pr for j, pr in sorted(v for v in seen_props.values() if v[0] is not None)]
    props.sort(key=lambda pr: (pr["away"], pr["home"], pr["player"], pr["market"], float(pr["line"])))
    doc = {"captured": captured_utc, "lines": good, "props": props,
           "injuries_note": "no injury feed; owner rule: lines account for injuries; RESEARCH_ONLY"}
    excluded.sort(key=lambda e: (isinstance(e["row"], str), str(e["row"]).zfill(8), e["reason"]))
    return json.dumps(doc, sort_keys=True, indent=1), excluded, {
        "rows_in": len(lines_json["lines"]), "rows_kept": len(good),
        "rows_excluded": len(excluded), "props_in": len(props_in), "props_kept": len(props)}


NFL_HOLD = re.compile(r"(?:[A-Z]{2,3}(?:,[A-Z]{2,3})*)?")
NFL_GAMES_HEADER = ["home", "away", "market", "period", "side", "line", "price_a", "price_b"]
NFL_PROPS_HEADER = ["player", "team", "market", "line", "price_over", "price_under"]
NFL_TEAM = re.compile(r"[A-Z]{2,3}")
NFL_WORKLOAD_MARKETS = {"rec yds", "receptions", "rush+rec yds", "anytime td", "pass yds", "pass tds",
                        "pass attempts", "pass completions", "receiving yards", "passing yards", "passing tds",
                        "rec tds", "pass+rush yds", "2+ tds"}
NFL_INACTIVE = re.compile(r"[^|\n]{2,60}\|[A-Z]{2,3}")  # "Player Name|TEAM" (official inactive list)


NFL_TEAM_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}  # = nfl_usage_props


def nfl_team(code):
    code = (code or "").strip()
    return NFL_TEAM_ALIAS.get(code, code)


def _nfl_line_ok(v, signed):
    """DK lines are whole or half points; only a spread can be zero or negative."""
    if not finite_number(v):
        return False
    x = float(v)
    return (x * 2).is_integer() and (signed or x > 0)


def player_key(name):
    """Name key that survives suffixes and punctuation: 'Chris Godwin Jr.' == 'Chris Godwin'."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.'\u2019\-]", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return " ".join(s.split())


NFL_PRICE_COLS = {"games_csv": ("price_a", "price_b"), "props_csv": ("price_over", "price_under")}


def _nfl_quote_key(board, d):
    """Exact market identity of a validated row. A spread/moneyline quoted from the away side is
    the same two-way market as the home-side row with the line negated and prices swapped."""
    k = {c: nfl_team(v) if c in ("home", "away", "team") else v
         for c, v in d.items() if c not in NFL_PRICE_COLS[board]}
    if board == "games_csv" and k["market"] == "moneyline":
        k["line"] = ""      # a moneyline has no line; boards may carry PK, ML or N/A there
    if board == "games_csv" and k["market"] == "total":
        k["side"] = ""      # a game total has no side
    k["line"] = canon_line(k.get("line", ""))
    if board == "props_csv":
        k["player"], k["market"] = player_key(k["player"]), k["market"].lower()
    elif k["market"] in ("spread", "moneyline") and k["side"] == "away" and not k.get("selection"):
        k["side"], k["line"] = "home", canon_line(str(-Decimal(k["line"]))) if k["line"] else ""
    return tuple(sorted(k.items()))


def _nfl_quote_prices(board, d):
    a, b = (d.get(c, "") for c in NFL_PRICE_COLS[board])
    a, b = canon_price(a), canon_price(b) if b else ""
    if (board == "games_csv" and d["market"] in ("spread", "moneyline") and d["side"] == "away"
            and not d.get("selection")):
        a, b = b, a
    return a, b


NFL_ORDINARY_MAINLINE = frozenset({"spread", "total", "team_total", "moneyline"})
NFL_CURRENT_PERIODS = frozenset({"FG", "REG", "1H", "2H", "Q1", "Q2", "Q3", "Q4"})


def _explicit_alt(row):
    # Only declared market labels; absence is NOT proof of mainline status.
    return any(set(re.split(r"[\s_-]+", row.get(field, "").strip().casefold()))
               & {"alt", "alternate", "alternates"}
               for field in ("market", "original_market"))


def _nfl_current_mainline_reason(row):
    if row["home"] == row["away"]:
        return "GAME_SELF_MATCH"
    if _explicit_alt(row):
        return "OWNER_EXPLICIT_ALT_DIAGNOSTIC_ONLY"
    m = row["market"]
    if m not in NFL_ORDINARY_MAINLINE:
        return None  # separate special-market contract, not an authorized straight selection
    if row["period"] not in NFL_CURRENT_PERIODS:
        return "GAME_PERIOD"
    sides = ("", "game", "home", "away") if m == "total" else ("home", "away")
    if row["side"] not in sides:
        return "GAME_SIDE"
    if row.get("selection") or row.get("params"):
        return "GAME_ORDINARY_SELECTION_OR_PARAMS"
    if not (american_ok(row["price_a"]) and american_ok(row["price_b"])):
        return "GAME_PRICE"
    if m != "moneyline":
        value = row["line"]
        if (len(value) > 32 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)", value)
                or value.partition(".")[2].rstrip("0") not in ("", "5")):
            return "GAME_LINE"
        if m in ("total", "team_total") and Decimal(value) < 0:
            return "GAME_LINE"
    return None


def normalize_nfl(games_csv, props_csv, captured_utc, now, inactive=(), *, official_inactive_positions=(),
                  current_mainline_preflight=False):
    """Validate the NFL D2 games board and U1 props board; bad rows are excluded with a reason.

    games: home,away,market,period,side,line,price_a,price_b[,selection,params] (d2_board format;
    price_b may be blank only for multiway selections). props: U1 lines format; price_under blank = one-sided.
    Returns (json text {games_csv, props_csv}, exclusions, counts).

    Private callers may supply (player name, canonical team, position) triples
    from the already verified official pregame list. They must match an
    inactive identity to seed a team hold without a quoted player prop.
    Position metadata is not accepted via the public request schema.
    """
    _check_capture(captured_utc, now)
    out_keys = {(player_key(x.split("|")[0]), nfl_team(x.split("|")[1])) for x in inactive}
    excl, out, sources = [], {}, {}
    for key, header, text in (("games_csv", NFL_GAMES_HEADER, games_csv), ("props_csv", NFL_PROPS_HEADER, props_csv)):
        # Strict decoding: an unclosed or misplaced quote can silently merge or
        # reshape records, so the whole board fails closed with a stable reason.
        try:
            rows = list(csv.reader(io.StringIO(text or ""), strict=True))
        except csv.Error:
            raise BridgeError("NFL_GAMES_FORMAT" if key == "games_csv" else "NFL_PROPS_FORMAT") from None
        if not rows and key == "props_csv":
            out[key] = ""
            continue
        hdr = [h.strip() for h in rows[0]] if rows else []
        if hdr[:len(header)] != header or not all(hdr) or len(hdr) != len(set(hdr)):
            raise BridgeError("NFL_GAMES_HEADER" if key == "games_csv" else "NFL_PROPS_HEADER")
        sources[key] = (hdr, rows[1:])
    # Preserve the conservative workload hold when both identity fields are
    # present, even when that player's own quote row is subsequently rejected.
    roles = {}
    for name, team, position in official_inactive_positions:
        identity = (player_key(name), nfl_team(team))
        if identity in out_keys:
            roles.setdefault(identity, set()).add(position)
    # A listed inactive WR can change targets and passing volume even if
    # there is no direct DraftKings quote. Unmatched/conflicting roles do not
    # replace the existing quote-based behavior.
    held_teams = {team for (_, team), positions in roles.items() if positions == {"WR"}}
    if "props_csv" in sources:
        hdr, rows = sources["props_csv"]
        player_col, team_col = hdr.index("player"), hdr.index("team")
        for row in rows:
            if len(row) > max(player_col, team_col) and (
                    player_key(row[player_col]), nfl_team(row[team_col])) in out_keys:
                held_teams.add(nfl_team(row[team_col]))
    kept = {"games_csv": 0, "props_csv": 0}
    for key, (hdr, rows) in sources.items():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(hdr)
        groups = {}
        for i, r in enumerate(rows, 2):
            if not any(c.strip() for c in r):
                continue
            if len(r) != len(hdr):
                excl.append({"row": i, "board": key, "reason": "NFL_ROW_WIDTH"})
                continue
            d = dict(zip(hdr, (c.strip() for c in r)))
            if key == "games_csv":
                reason = None
                if not (NFL_TEAM.fullmatch(d.get("home", "")) and NFL_TEAM.fullmatch(d.get("away", ""))) \
                        or nfl_team(d["home"]) == nfl_team(d["away"]):
                    reason = "GAME_IDENTITY"
                elif d.get("market") != "moneyline" and not _nfl_line_ok(d.get("line"), not d["market"].endswith("total")):
                    reason = "GAME_LINE"
                elif not american_ok(d.get("price_a", "")) or not (
                        american_ok(d.get("price_b", "")) or (not d.get("price_b") and d.get("selection"))):
                    reason = "GAME_PRICE"
            else:
                reason = None
                if not d.get("player") or not NFL_TEAM.fullmatch(d.get("team", "")) or not d.get("market"):
                    reason = "PROP_IDENTITY"
                elif (player_key(d["player"]), nfl_team(d["team"])) in out_keys:
                    reason = "PROP_PLAYER_INACTIVE"
                elif nfl_team(d["team"]) in held_teams and d.get("market", "").lower() in NFL_WORKLOAD_MARKETS:
                    reason = "PROP_TEAMMATE_OF_INACTIVE_HELD"
                elif not _nfl_line_ok(d.get("line"), False):
                    reason = "PROP_LINE"
                elif not american_ok(d.get("price_over", "")) or (
                        d.get("price_under") and not american_ok(d["price_under"])):
                    reason = "PROP_PRICE"
            if not reason and current_mainline_preflight:
                if key == "games_csv":
                    reason = _nfl_current_mainline_reason(d)
                elif _explicit_alt(d):
                    reason = "OWNER_EXPLICIT_ALT_DIAGNOSTIC_ONLY"
            if reason:
                excl.append({"row": i, "board": key, "reason": reason})
                continue
            identity = dict(d)
            if current_mainline_preflight and key == "games_csv" and d["market"] in NFL_ORDINARY_MAINLINE:
                # A display note is not an ordinary offer identity; retain raw row.
                identity.pop("note", None)
            groups.setdefault(_nfl_quote_key(key, identity), []).append((i, r, _nfl_quote_prices(key, d)))
        # One quote per exact market (period kept distinct): identical copies keep the first,
        # differing prices hold every copy rather than guess which one DK showed last.
        conflict = "GAME_QUOTE_CONFLICT" if key == "games_csv" else "PROP_QUOTE_CONFLICT"
        for members in groups.values():
            if len({p for _, _, p in members}) > 1:
                excl.extend({"row": i, "board": key, "reason": conflict} for i, _, _ in members)
                continue
            excl.extend({"row": i, "board": key, "reason": "DUPLICATE"} for i, _, _ in members[1:])
        keep = {members[0][0] for members in groups.values() if len({p for _, _, p in members}) == 1}
        for i, r in enumerate(rows, 2):
            if i in keep:
                w.writerow(r)
                kept[key] += 1
        out[key] = buf.getvalue()
    excl.sort(key=lambda e: (e["board"] != "games_csv", e["row"]))
    counts = {"games_kept": kept["games_csv"],
              "props_kept": kept["props_csv"],
              "excluded": len(excl)}
    return json.dumps(out, sort_keys=True), excl, counts


def season_for(sport, captured_utc):
    """CBB season = end year (Nov 2026 -> 2027); CFB season = start year (Jan 2027 -> 2026)."""
    d = _ts(captured_utc)
    if sport == "CBB":
        return d.year + int(d.month >= 7)
    return d.year if d.month >= 7 else d.year - 1


def capture_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_utc():
    return datetime.now(timezone.utc)
