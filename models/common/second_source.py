"""Second-source confirmation of finals before grading, every sport (docs/MODEL_STANDARD.md item 5). PAPER / 0u.

ESPN's public scoreboard is the independent second source (CBB vs CBBD, CFB vs CFBD).
A primary final is confirmed only if a COMPLETED ESPN game within WINDOW of the tip shows the
same home and away scores and, when the caller names the teams, at least one of them. Anything else holds the grade with a named reason; nothing is guessed.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta

WINDOW = timedelta(hours=3)
# Words that name many schools; sharing one of these does not identify a team.
_GENERIC = set("state st university of the college tech a m and at north south east west northern southern "
               "eastern western central new saint mount".split())


def _tokens(*names):
    s = unicodedata.normalize("NFKD", " ".join(str(n) for n in names if n)).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z0-9]+", s.lower().replace("'", ""))) - _GENERIC


def _team_tokens(competitor):
    t = competitor.get("team") or {}
    return _tokens(*(t.get(k) for k in ("location", "displayName", "shortDisplayName", "abbreviation")))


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
                            "home": int(float(t["home"]["score"])), "away": int(float(t["away"]["score"])),
                            "home_tokens": _team_tokens(t["home"]), "away_tokens": _team_tokens(t["away"])})
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"ESPN_SCOREBOARD_INVALID:{type(exc).__name__}") from None
    return out


def confirm(home_score, away_score, tip_utc, events, teams=None):
    """teams: the primary source's (home, away) names. Without them any game in the window with the same
    score confirms, so pass them whenever the primary source has them."""
    near = [e for e in events if e["completed"] and abs(e["start_utc"] - tip_utc) <= WINDOW]
    same = [e for e in near if (e["home"], e["away"]) == (home_score, away_score)]
    if same and teams and all(teams):
        home, away = _tokens(teams[0]), _tokens(teams[1])
        same = [e for e in same if home & e["home_tokens"] or away & e["away_tokens"]]
        if not same:
            return "SECOND_SOURCE_DIFFERENT_GAME", None
    if same:
        return "SECOND_SOURCE_AGREES", same[0]["event_id"]
    if any((e["home"], e["away"]) == (away_score, home_score) for e in near):
        return "SECOND_SOURCE_HOME_AWAY_REVERSED", None
    return "SECOND_SOURCE_UNCONFIRMED", None
