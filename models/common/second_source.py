"""Second-source confirmation of finals before grading, every sport (docs/MODEL_STANDARD.md item 5). PAPER / 0u.

ESPN's public scoreboard is the independent second source (CBB vs CBBD, CFB vs CFBD).
A primary final is confirmed only if a COMPLETED ESPN game within WINDOW of the tip shows the
same home and away scores. Anything else holds the grade with a named reason; nothing is guessed.
"""
import json
from datetime import datetime, timedelta

WINDOW = timedelta(hours=3)


def _utc(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def espn_events(payloads):
    out = []
    for raw in payloads:
        try:
            for e in json.loads(raw)["events"]:
                c = e["competitions"][0]
                t = {x["homeAway"]: x for x in c["competitors"]}
                out.append({"event_id": str(e["id"]), "start_utc": _utc(e["date"]),
                            "completed": c["status"]["type"]["completed"] is True,
                            "home": int(float(t["home"]["score"])), "away": int(float(t["away"]["score"]))})
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"ESPN_SCOREBOARD_INVALID:{type(exc).__name__}") from None
    return out


def confirm(home_score, away_score, tip_utc, events):
    near = [e for e in events if e["completed"] and abs(e["start_utc"] - tip_utc) <= WINDOW]
    same = [e for e in near if (e["home"], e["away"]) == (home_score, away_score)]
    if same:
        return "SECOND_SOURCE_AGREES", same[0]["event_id"]
    if any((e["home"], e["away"]) == (away_score, home_score) for e in near):
        return "SECOND_SOURCE_HOME_AWAY_REVERSED", None
    return "SECOND_SOURCE_UNCONFIRMED", None
