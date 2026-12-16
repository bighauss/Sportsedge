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


def _stored_receipt(doc, raw: bytes) -> bool:
    """True when these bytes are the signed file still in the service registry."""
    from sportsedge.runit.dispatch import _key_bytes, _receipt_signature_ok, _service_layout
    if not isinstance(doc, dict) or doc.get("card") is not None or _key_bytes() is None:
        return False
    key = doc.get("request_key")
    if not isinstance(key, str) or not key or "/" in key or key.startswith("."):
        return False
    layout = _service_layout()
    if not isinstance(layout, tuple):
        return False
    path = layout[0] / key
    try:
        stored = path.read_bytes()
    except OSError:
        return False
    if stored != bytes(raw):
        return False
    return _receipt_signature_ok(path, key, doc.get("agent_id"))


def _offers_mac_ok(doc, raw: bytes) -> bool:
    import hmac
    from sportsedge.runit.dispatch import _key_bytes
    mac = doc.get("offers_mac")
    key = _key_bytes()
    if key is None or not isinstance(mac, str):
        return False
    expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
    return len(mac) == len(expected) and hmac.compare_digest(mac, expected)


def _offer_state(doc) -> str:
    """Whether the private file covers the paper rows. The price is not returned."""
    from sportsedge.runit.dispatch import _service_layout
    rows = doc.get("paper_rows")
    if not isinstance(rows, list) or not rows:
        return "CARD_NOT_IN_RECEIPT"
    key = doc.get("request_key")
    layout = _service_layout()
    if not isinstance(layout, tuple) or not isinstance(key, str):
        return "PAPER_ROWS_UNPRICED"
    try:
        raw = (layout[0].parent / "offers" / key).read_bytes()
    except OSError:
        return "PAPER_ROWS_UNPRICED"
    if not _offers_mac_ok(doc, raw):
        return "OFFER_MISMATCH"
    try:
        offers = json.loads(raw.decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "OFFER_MISMATCH"
    if not isinstance(offers, list):
        return "OFFER_MISMATCH"
    found = {}
    for row in offers:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH"
        ident = (row.get("game"), row.get("market"), row.get("selection"))
        odds = row.get("odds")
        if not all(isinstance(part, str) and part for part in ident):
            return "OFFER_MISMATCH"
        if isinstance(odds, bool) or not isinstance(odds, int) or abs(odds) < 100:
            return "OFFER_MISMATCH"
        if ident in found and found[ident] != odds:
            return "OFFER_MISMATCH"
        found[ident] = odds
    for row in rows:
        if not isinstance(row, dict):
            return "OFFER_MISMATCH"
        ident = (row.get("game"), row.get("market"), row.get("selection"))
        if ident not in found:
            return "OFFER_MISMATCH"
    return "PRIVATE_PRICE_HELD"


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
    if not isinstance(card_doc, dict) or not _stored_receipt(card_doc, pins["card_bytes"]):
        held = _hold("RECEIPT_NOT_SIGNED")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    if card_doc.get("sport") != sport:
        held = _hold("RECEIPT_SPORT_MISMATCH")
        held["sports"] = sports
        held["hashes_verified"] = False
        held["sources_independent"] = False
        return held
    rows = card_doc.get("paper_rows")
    reason = _offer_state(card_doc) if isinstance(rows, list) and rows else "CARD_NOT_IN_RECEIPT"
    held = _hold(reason)
    held["sports"] = sports
    held["hashes_verified"] = False
    held["sources_independent"] = False
    return held
