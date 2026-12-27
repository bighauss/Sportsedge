"""CBB second-source check: ESPN confirms a CBBD final only for the SAME game. PAPER / 0u.

The shared check (models/common/second_source.py) confirms on score and tip window alone, so another
game that ended with the same score could confirm a wrong or missing final. On season-2027 finals that
happens to about 2.4% of perturbed finals and 2.7% of games absent from ESPN. CBBD /games rows carry
ESPN's event id as `sourceId`; when present, only that event can confirm. Without it the shared check
is used, and more than one completed game on that score in the window is held as ambiguous.
ESPN sometimes lists a neutral-site game with home and away the other way round. That is confirmed only
for the exact event, when CBBD says neutral and both team names match crosswise; the CBBD orientation is kept.
"""
import json, os, re, sys, unicodedata
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from second_source import WINDOW, confirm  # noqa: E402,F401
import second_source as _shared  # noqa: E402


def _name(v):
    s = unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode() if isinstance(v, str) else ""
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", ""))


def espn_events(payloads):
    """Shared parser plus each side's ESPN team names (location, short and display name)."""
    payloads = list(payloads)
    out = _shared.espn_events(payloads)
    names = {}
    for raw in payloads:
        for e in json.loads(raw)["events"]:
            names[str(e["id"])] = {
                c["homeAway"]: {_name((c.get("team") or {}).get(k)) for k in ("location", "shortDisplayName", "displayName")} - {""}
                for c in e["competitions"][0]["competitors"]}
    return [dict(e, home_names=names[e["event_id"]]["home"], away_names=names[e["event_id"]]["away"]) for e in out]


def source_games(provider_rows):
    """{CBBD game id: {event_id, home, away, neutral}} from the original /games rows; a row without a
    usable ESPN `sourceId` is left out."""
    out = {}
    for g in provider_rows if isinstance(provider_rows, list) else ():
        if not isinstance(g, dict):
            continue
        gid, sid = g.get("id"), g.get("sourceId")
        sid = str(sid) if type(sid) is int else sid
        if type(gid) is int and isinstance(sid, str) and sid.isascii() and sid.isdigit():
            out[str(gid)] = {"event_id": sid, "home": _name(g.get("homeTeam")), "away": _name(g.get("awayTeam")),
                             "neutral": g.get("neutralSite") is True}
    return out


def confirm_game(home_score, away_score, tip_utc, events, source=None):
    """(verdict, ESPN event id). `source` is this CBBD game's source_games() entry, if it has one."""
    if source is not None:
        own = [e for e in events if e["event_id"] == source["event_id"]]
        verdict, eid = confirm(home_score, away_score, tip_utc, own)
        if (verdict == "SECOND_SOURCE_HOME_AWAY_REVERSED" and source["neutral"] and len(own) == 1
                and source["home"] in own[0].get("away_names", ()) and source["away"] in own[0].get("home_names", ())):
            return "SECOND_SOURCE_AGREES", source["event_id"]
        return verdict, eid
    same = {e["event_id"] for e in events if e["completed"] and abs(e["start_utc"] - tip_utc) <= WINDOW
            and (e["home"], e["away"]) == (home_score, away_score)}
    if len(same) > 1:
        return "SECOND_SOURCE_AMBIGUOUS", None
    return confirm(home_score, away_score, tip_utc, events)
