"""Canonical Grade it. PAPER / 0u.

The same pinned bytes produce the same hold. A missing pin, a hash that
does not match, or two copies of one source do not settle a result.
This module does not write a ledger, a card, or a stake.
"""
from __future__ import annotations

import hashlib

SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
PINS = ("card_sha256", "card_bytes", "primary_sha256", "primary_bytes",
        "second_sha256", "second_bytes")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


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


def grade(sport, **pins):
    """Check one sport's pins. Do not treat one bundle as five sports."""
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
    held = _hold("GRADE_RECEIPT_UNREADABLE")
    held["sports"] = sports
    held["hashes_verified"] = True
    return held
