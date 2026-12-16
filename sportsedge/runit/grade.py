"""Canonical Grade it. PAPER / 0u.

The same pinned bytes produce the same hold. A missing pin, a hash that
does not match, or two copies of one source do not settle a result.
This module does not write a ledger, a card, or a stake.
"""
from __future__ import annotations

import hashlib
import json

SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
PAIRS = {
    "NFL": frozenset({"espn", "nflverse"}),
    "CBB": frozenset({"espn", "cbbd"}),
    "CFB": frozenset({"espn", "cfbd"}),
    "MLB": frozenset({"espn", "mlb_statsapi"}),
    "PGA": frozenset({"espn", "pgatour"}),
}
PINS = ("card_sha256", "card_bytes", "primary_sha256", "primary_bytes",
        "second_sha256", "second_bytes")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _publisher(blob, sport):
    """The declared publisher, or None. A declaration is not a signature."""
    try:
        doc = json.loads(bytes(blob).decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict) or doc.get("sport") != sport:
        return None
    source = doc.get("source")
    if source not in PAIRS[sport]:
        return None
    return source


def _events(blob):
    doc = json.loads(bytes(blob).decode())
    events = doc.get("events") if isinstance(doc, dict) else None
    if not isinstance(events, list):
        return None
    out = {}
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("event_id"), str):
            return None
        event_id = event["event_id"]
        if event_id in out:
            return None
        out[event_id] = event
    return out


def _same_final(left, right):
    keys = ("sport", "status", "event_id", "home_score", "away_score", "home_periods", "away_periods")
    return all(left.get(key) == right.get(key) for key in keys)


def _hold(reason):
    return {
        "status": "HOLD",
        "hold_reasons": [reason],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": False,
        "graded": 0,
    }


def grade(sport, agent_id=None, agent_token=None, **pins):
    """Check one sport's pins. Do not treat one bundle as five sports."""
    from sportsedge.runit.dispatch import _agent_failure
    why = _agent_failure(agent_id, agent_token)
    if why:
        return _hold(why)
    if sport is None:
        return _hold("SPORT_REQUIRED")
    if sport == "OUT_OF_SCOPE":
        return _hold("SPORT_OUT_OF_SCOPE")
    if sport == "ALL":
        return _hold("ALL_REQUIRES_PER_SPORT_BUNDLES")
    if sport not in SPORTS:
        return _hold("UNKNOWN_SPORT")
    sports = [sport]
    missing = [name for name in PINS if pins.get(name) is None]
    if missing:
        held = _hold("MISSING_GRADE_PINS")
        held["missing"] = missing
        held["sports"] = sports
        return held
    blobs = {
        "card": pins["card_bytes"],
        "primary": pins["primary_bytes"],
        "second": pins["second_bytes"],
    }
    for name, blob in blobs.items():
        if not isinstance(blob, (bytes, bytearray)) or pins[name + "_sha256"] != _sha(bytes(blob)):
            held = _hold("GRADE_HASH_MISMATCH")
            held["sports"] = sports
            return held
    if (pins["primary_sha256"] == pins["second_sha256"]
            or bytes(pins["primary_bytes"]) == bytes(pins["second_bytes"])):
        held = _hold("SECOND_SOURCE_NOT_INDEPENDENT")
        held["sports"] = sports
        return held
    left = _publisher(pins["primary_bytes"], sport)
    right = _publisher(pins["second_bytes"], sport)
    if left is None or right is None or left == right:
        held = _hold("SOURCE_NOT_ALLOWLISTED" if left is None or right is None else "SECOND_SOURCE_NOT_INDEPENDENT")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    try:
        card_doc = json.loads(bytes(pins["card_bytes"]).decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        card_doc = None
    if not isinstance(card_doc, dict):
        held = _hold("GRADE_RECEIPT_UNREADABLE")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    selections = card_doc.get("selections")
    if not isinstance(selections, list) or not selections:
        held = _hold("CARD_NOT_IN_RECEIPT" if card_doc.get("card") is None else "GRADE_RECEIPT_UNREADABLE")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    try:
        primary = _events(pins["primary_bytes"])
        second = _events(pins["second_bytes"])
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
        primary = second = None
    if primary is None or second is None:
        held = _hold("FINAL_NOT_IN_SOURCE")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    rows = []
    for selection in selections:
        if not isinstance(selection, dict) or selection.get("sport") != sport:
            return _hold("SETTLEMENT_INPUT_INVALID")
        event_id = selection.get("event_id")
        left = primary.get(event_id) if isinstance(event_id, str) else None
        right = second.get(event_id) if isinstance(event_id, str) else None
        if left is None or right is None:
            held = _hold("FINAL_NOT_IN_SOURCE")
            held["sports"] = sports
            held["graded"] = 0
            return held
        if not _same_final(left, right):
            held = _hold("SOURCE_CONFLICT")
            held["sports"] = sports
            held["graded"] = 0
            return held
        try:
            from sportsedge.grading.settlement import SettlementInputError, settle
            record = settle(selection, left)
        except SettlementInputError as exc:
            reason = str(exc)
            if not reason or not reason.isascii() or any(c != "_" and not c.isupper() and not c.isdigit() for c in reason):
                reason = "SETTLEMENT_INPUT_INVALID"
            return _hold(reason)
        rows.append({
            "event_id": event_id,
            "market": selection.get("market"),
            "result": record.result,
            "reason": record.reason,
            "profit_units": record.profit_units,
            "official_counted": 0,
        })
    return {
        "status": "PAPER",
        "hold_reasons": [],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": False,
        "certified": False,
        "graded": sum(1 for row in rows if row["result"] in {"W", "L", "P", "VOID"}),
        "held": sum(1 for row in rows if row["result"] == "UNGRADED"),
        "attempted": len(rows),
        "rows": rows,
        "sports": sports,
        "hashes_verified": False,
        "sources_independent": False,
    }
