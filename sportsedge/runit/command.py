"""Agent-facing commands. They call the one dispatcher or they hold.

PAPER / 0u. Repair does not edit the repo. No command fabricates an official card.
This module does not set a registry, an anchor, SPORTSEDGE_REPLAY, or the receipt key.
"""
from __future__ import annotations

from sportsedge.runit.dispatch import dispatch

SPORTS = {"nfl": "NFL", "cbb": "CBB", "cfb": "CFB", "mlb": "MLB", "pga": "PGA"}
PIN_FIELDS = ("model_sha256", "odds_snapshot_sha256", "inputs_sha256", "seed",
              "odds_bytes", "inputs_bytes", "agent_id", "agent_token",
              "code_sha256", "commit_sha")


def parse(text):
    words = text.strip().lower().split()
    if words == ["show", "me", "system", "status"]:
        return {"command": "status"}
    if words == ["show", "me", "the", "final", "card"]:
        return {"command": "card"}
    if words == ["grade", "it"]:
        return {"command": "grade", "sport": None}
    if words == ["grade", "it", "all"]:
        return {"command": "grade", "sport": "ALL"}
    if words[:2] == ["grade", "it"] and len(words) == 3 and words[2] in SPORTS:
        return {"command": "grade", "sport": SPORTS[words[2]]}
    if words[:2] == ["grade", "it"] and len(words) == 3 and words[2] in {"nba", "nhl"}:
        return {"command": "grade", "sport": "OUT_OF_SCOPE"}
    if words == ["audit", "it"]:
        return {"command": "audit"}
    if words == ["repair", "it"]:
        return {"command": "repair"}
    if words == ["run", "it"]:
        return {"command": "run", "sport": None}
    if words == ["run", "it", "all"]:
        return {"command": "run", "sport": "ALL"}
    if words[:2] == ["run", "it"] and len(words) == 3 and words[2] in SPORTS:
        return {"command": "run", "sport": SPORTS[words[2]]}
    return {"command": "unknown"}


def _hold(reason):
    return {
        "status": "HOLD",
        "hold_reasons": [reason],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": False,
    }


def execute(text, **pins):
    """Run one canonical command. Extra pin fields are ignored unless the
    command is a single-sport Run it."""
    parsed = parse(text)
    command = parsed["command"]
    if command == "unknown":
        return _hold("UNKNOWN_COMMAND")
    if command == "repair":
        return _hold("REPAIR_NOT_AUTHORIZED")
    if command == "grade":
        from sportsedge.runit.grade import PINS, grade
        forwarded = {name: pins[name] for name in PINS if name in pins}
        forwarded["agent_id"] = pins.get("agent_id")
        forwarded["agent_token"] = pins.get("agent_token")
        if pins.get("correction_reason") is not None:
            forwarded["correction_reason"] = pins["correction_reason"]
        return grade(parsed.get("sport"), **forwarded)
    if command == "audit":
        from sportsedge.runit.dispatch import audit_registry
        return audit_registry(agent_id=pins.get("agent_id"), agent_token=pins.get("agent_token"))
    if command == "card":
        return _hold("NO_CERTIFIED_CARD")
    if command == "status":
        return {
            "status": "REPORT",
            "certified": False,
            "official_counted": 0,
            "approved_stake_u": 0,
            "card": None,
            "commands": ["run it", "run it all", "run it nfl", "run it cbb", "run it cfb",
                         "run it mlb", "run it pga", "grade it", "grade it all",
                         "grade it nfl", "grade it cbb", "grade it cfb", "grade it mlb",
                         "grade it pga", "audit it",
                         "repair it", "show me the final card", "show me system status"],
            "live_execution": False,
        }
    if parsed["sport"] is None:
        return _hold("SPORT_REQUIRED")
    if parsed["sport"] == "ALL":
        return _hold("ALL_NOT_ONE_EXECUTION")
    missing = [name for name in PIN_FIELDS if name not in pins]
    if missing:
        held = _hold("MISSING_PINS")
        held["missing"] = missing
        return held
    return dispatch(parsed["sport"], **{name: pins[name] for name in PIN_FIELDS})
