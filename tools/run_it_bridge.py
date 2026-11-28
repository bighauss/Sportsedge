"""SportsEdge RUN IT bridge: issue-comment requests -> validated inputs for the existing runners.

ChatGPT (or any allowlisted agent) posts a comment containing one fenced block:

    ```sportsedge-run-it
    {"schema": "sportsedge-run-it-v1", "request_id": "cbb-2026-11-28-a",
     "sport": "CBB", "capture_source": "screenshot", "captured_utc": "2026-11-28T17:05:00Z",
     "part": 1, "parts": 2, "board_csv": "<CBB board CSV rows, header on part 1 only>"}
    ```

CFB uses "lines_json" (the models/cfb/lines/*.json shape) instead of "board_csv".
Nothing here prices anything: it validates, reconciles and writes inputs for the
unmodified runners, and records every excluded row with a reason (never silent).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timedelta, timezone

SCHEMA = "sportsedge-run-it-v1"
FENCE = re.compile(r"```sportsedge-run-it[ \t]*\r?\n(.*?)\r?\n```", re.S)
REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
SPORTS = {"CBB", "CFB"}  # NFL: no hosted runner on main yet -> explicit BLOCK
SOURCES = {"screenshot", "muse", "pdf"}
MAX_AGE = timedelta(hours=12)
CBB_HEADER = ["sport", "away", "home", "market", "line", "price_a", "price_b", "period",
              "player", "dk_event_id", "tip_utc", "captured_utc", "source", "note"]
PRICE = re.compile(r"[+-]?\d{3,5}")


class BridgeError(ValueError):
    """A request-level rejection. str(err) is a plain code safe to post publicly."""


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise BridgeError("REQUEST_DUPLICATE_KEY")
        out[k] = v
    return out


def _ts(s):
    if not isinstance(s, str) or not STAMP.fullmatch(s):
        raise BridgeError("REQUEST_CAPTURE_TIME")
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse_comment(body):
    """Return the request dict in a comment, or None if the comment holds no request."""
    blocks = FENCE.findall(body or "")
    if not blocks:
        return None
    if len(blocks) != 1:
        raise BridgeError("REQUEST_MULTIPLE_BLOCKS")
    try:
        req = json.loads(blocks[0], object_pairs_hook=_no_dupes)
    except BridgeError:
        raise
    except ValueError:
        raise BridgeError("REQUEST_JSON") from None
    if not isinstance(req, dict) or req.get("schema") != SCHEMA:
        raise BridgeError("REQUEST_SCHEMA")
    rid = req.get("request_id")
    if not isinstance(rid, str) or not REQUEST_ID.fullmatch(rid):
        raise BridgeError("REQUEST_ID")
    sport = req.get("sport")
    if sport == "NFL":
        raise BridgeError("BLOCK_NFL_RUNNER_NOT_ON_MAIN")
    if sport not in SPORTS:
        raise BridgeError("REQUEST_SPORT")
    if req.get("capture_source") not in SOURCES:
        raise BridgeError("REQUEST_CAPTURE_SOURCE")
    _ts(req.get("captured_utc"))
    part, parts = req.get("part", 1), req.get("parts", 1)
    if type(part) is not int or type(parts) is not int or not 1 <= part <= parts <= 20:
        raise BridgeError("REQUEST_PARTS")
    payload_key = "board_csv" if sport == "CBB" else "lines_json"
    allowed = {"schema", "request_id", "sport", "capture_source", "captured_utc",
               "part", "parts", payload_key}
    if set(req) - allowed:
        raise BridgeError("REQUEST_UNKNOWN_FIELD")
    if payload_key not in req:
        raise BridgeError("REQUEST_PAYLOAD_MISSING")
    return req


def assemble(parts_in):
    """Join the parts of one request. Returns None while parts are still missing."""
    first = parts_in[0]
    n = first.get("parts", 1)
    by_part = {}
    for p in parts_in:
        for k in ("request_id", "sport", "capture_source", "captured_utc", "parts"):
            if p.get(k, 1 if k == "parts" else None) != first.get(k, 1 if k == "parts" else None):
                raise BridgeError("REQUEST_PARTS_DISAGREE")
        i = p.get("part", 1)
        if i in by_part and by_part[i] != p:
            raise BridgeError("REQUEST_PART_CONFLICT")
        by_part[i] = p
    if set(by_part) != set(range(1, n + 1)):
        return None
    ordered = [by_part[i] for i in range(1, n + 1)]
    if first["sport"] == "CBB":
        text = "\n".join(p["board_csv"].strip("\n") for p in ordered)
        return dict(first, part=1, parts=1, board_csv=text)
    if n != 1:
        raise BridgeError("REQUEST_CFB_SINGLE_PART")
    return dict(first)


def normalize_cbb(board_csv, captured_utc, now):
    """Validate and reconcile CBB rows. Returns (csv_text, exclusions, counts)."""
    rows = list(csv.reader(io.StringIO(board_csv)))
    if not rows or [h.strip() for h in rows[0]] != CBB_HEADER:
        raise BridgeError("BOARD_HEADER")
    cap = _ts(captured_utc)
    if now - cap > MAX_AGE or cap - now > timedelta(minutes=5):
        raise BridgeError("BLOCK_CAPTURE_STALE")
    excluded, kept = [], {}
    for n, raw in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in raw):
            continue
        if len(raw) != len(CBB_HEADER):
            excluded.append({"row": n, "reason": "ROW_COLUMN_COUNT"})
            continue
        r = dict(zip(CBB_HEADER, (c.strip() for c in raw)))
        why = None
        if r["sport"] != "CBB":
            why = "ROW_SPORT"
        elif not r["away"] or not r["home"] or not r["market"] or not re.fullmatch(r"[A-Z0-9_]+", r["market"]):
            why = "ROW_MARKET_IDENTITY"
        elif not PRICE.fullmatch(r["price_a"]):
            why = "ROW_MISSING_PRICE"
        elif r["price_b"] and not PRICE.fullmatch(r["price_b"]):
            why = "ROW_BAD_OPPOSING_PRICE"
        elif r["market"].startswith("PLAYER_") and not r["player"]:
            why = "ROW_PLAYER_IDENTITY"
        else:
            try:
                tip = _ts(r["tip_utc"])
                row_cap = _ts(r["captured_utc"])
            except BridgeError:
                why = "ROW_TIMESTAMP"
            else:
                if tip <= now:
                    why = "ROW_STARTED"
                elif now - row_cap > MAX_AGE:
                    why = "ROW_STALE"
        if why:
            excluded.append({"row": n, "reason": why, "market": r.get("market", ""),
                             "player": r.get("player", "")})
            continue
        key = (r["dk_event_id"] or f'{r["away"]}@{r["home"]}', r["market"], r["period"],
               r["player"], r["line"])
        prev = kept.get(key)
        if prev is None:
            kept[key] = (n, r)
        elif prev[1] is None:
            excluded.append({"row": n, "reason": "CONFLICT_SAME_TIMESTAMP"})
        elif prev[1]["captured_utc"] < r["captured_utc"]:
            excluded.append({"row": prev[0], "reason": "SUPERSEDED_BY_NEWER_CAPTURE"})
            kept[key] = (n, r)
        elif prev[1]["captured_utc"] > r["captured_utc"]:
            excluded.append({"row": n, "reason": "SUPERSEDED_BY_NEWER_CAPTURE"})
        elif (prev[1]["price_a"], prev[1]["price_b"]) == (r["price_a"], r["price_b"]):
            excluded.append({"row": n, "reason": "DUPLICATE"})
        else:
            # Same timestamp, different prices: neither can be trusted.
            excluded.append({"row": n, "reason": "CONFLICT_SAME_TIMESTAMP"})
            excluded.append({"row": prev[0], "reason": "CONFLICT_SAME_TIMESTAMP"})
            kept[key] = (prev[0], None)
    out = io.StringIO()
    w = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    w.writerow(CBB_HEADER)
    good = [r for _, r in sorted(kept.values(), key=lambda t: t[0]) if r is not None]
    for r in good:
        w.writerow([r[h] for h in CBB_HEADER])
    if not good:
        raise BridgeError("BLOCK_NO_VALID_ROWS")
    excluded.sort(key=lambda e: e["row"])
    return out.getvalue(), excluded, {"rows_in": len(rows) - 1, "rows_kept": len(good),
                                      "rows_excluded": len(excluded)}


def normalize_cfb(lines_json, captured_utc, now):
    cap = _ts(captured_utc)
    if now - cap > MAX_AGE or cap - now > timedelta(minutes=5):
        raise BridgeError("BLOCK_CAPTURE_STALE")
    if not isinstance(lines_json, dict) or not isinstance(lines_json.get("lines"), list) or not lines_json["lines"]:
        raise BridgeError("BLOCK_NO_VALID_ROWS")
    excluded, seen, good = [], {}, []
    for i, g in enumerate(lines_json["lines"]):
        if not isinstance(g, dict) or not g.get("awayTeam") or not g.get("homeTeam"):
            excluded.append({"row": i, "reason": "ROW_MARKET_IDENTITY"})
            continue
        key = (g["awayTeam"], g["homeTeam"])
        if key in seen:
            excluded.append({"row": i, "reason": "DUPLICATE" if seen[key] == g else "CONFLICT_SAME_TIMESTAMP"})
            continue
        seen[key] = g
        good.append(g)
    doc = dict(lines_json, lines=good)
    doc.setdefault("captured", captured_utc)
    return json.dumps(doc, sort_keys=True, indent=1), excluded, {
        "rows_in": len(lines_json["lines"]), "rows_kept": len(good), "rows_excluded": len(excluded)}


def capture_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_utc():
    return datetime.now(timezone.utc)
