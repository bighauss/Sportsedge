"""Control Center phrase catalog. Not a dispatcher.

PAPER / 0u. Parse results match draft #780
(fd8389a9eaeffa5ab08cd747ea9ffdf4e4350a0c, sportsedge/runit/command.py).
This module does not import or shell anything and does not write a card.
A single-sport Run it holds DISPATCH_ON_780. ALL is not one execution.
Repair does not edit the repo. official_counted and approved_stake_u stay 0.
NBA and NHL are not commands.
"""

SPORTS = {"nfl": "NFL", "cbb": "CBB", "cfb": "CFB", "mlb": "MLB", "pga": "PGA"}

PHRASES = (
    "run it",
    "run it all",
    "run it nfl",
    "run it cbb",
    "run it cfb",
    "run it mlb",
    "run it pga",
    "grade it",
    "audit it",
    "repair it",
    "show me the final card",
    "show me system status",
)


def parse(text):
    words = text.strip().lower().split()
    if words == ["show", "me", "system", "status"]:
        return {"command": "status"}
    if words == ["show", "me", "the", "final", "card"]:
        return {"command": "card"}
    if words == ["grade", "it"]:
        return {"command": "grade"}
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
    """Recognize one catalog phrase. Pins are discarded. Nothing is dispatched."""
    del pins
    parsed = parse(text)
    command = parsed["command"]
    if command == "unknown":
        return _hold("UNKNOWN_COMMAND")
    if command == "repair":
        return _hold("REPAIR_NOT_AUTHORIZED")
    if command == "grade":
        return _hold("GRADER_NOT_WIRED")
    if command == "audit":
        return _hold("AUDIT_NOT_WIRED")
    if command == "card":
        return _hold("NO_CERTIFIED_CARD")
    if command == "status":
        return {
            "status": "REPORT",
            "certified": False,
            "official_counted": 0,
            "approved_stake_u": 0,
            "card": None,
            "commands": list(PHRASES),
            "live_execution": False,
        }
    if parsed["sport"] is None:
        return _hold("SPORT_REQUIRED")
    if parsed["sport"] == "ALL":
        return _hold("ALL_NOT_ONE_EXECUTION")
    return _hold("DISPATCH_ON_780")
