"""Map sportsbook player names to ESPN athlete ids for settlement (#57 P0 grading, PAPER / 0u).

Fail-closed and exact only: names are normalized (case, accents, punctuation, generational
suffixes Jr/Sr/II-V) and must match exactly ONE ESPN athlete on the stated team. No fuzzy
matching, no nicknames, no cross-team fallback. Zero matches -> UNRESOLVED, two or more ->
AMBIGUOUS; both leave the prop UNGRADED rather than risk grading the wrong player."""
import re
import unicodedata

from sportsedge.grading.settlement import SettlementInputError

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def normalize_name(name):
    if not isinstance(name, str):
        raise SettlementInputError("BAD_PLAYER_NAME")
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[.'’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).split()
    while len(s) > 1 and s[-1] in _SUFFIXES:
        s.pop()
    if not s:
        raise SettlementInputError("BAD_PLAYER_NAME")
    return " ".join(s)


def espn_roster(summary):
    """ESPN summary -> list of (athlete_id, team_id, normalized displayName), deduplicated."""
    box = (summary or {}).get("boxscore") if isinstance(summary, dict) else None
    teams = box.get("players") if isinstance(box, dict) else None
    if not isinstance(teams, list) or not teams:
        raise SettlementInputError("ESPN_BOX_SCORE_MISSING")
    seen = {}
    for t in teams:
        team = str((t.get("team") or {}).get("id") or "").strip()
        if not team:
            raise SettlementInputError("ESPN_TEAM_ID_MISSING")
        for grp in t.get("statistics") or []:
            for a in grp.get("athletes") or []:
                ath = a.get("athlete") or {}
                pid = str(ath.get("id") or "").strip()
                if not pid:
                    raise SettlementInputError("ESPN_ATHLETE_ID_MISSING")
                rec = (team, normalize_name(ath.get("displayName")))
                if seen.setdefault(pid, rec) != rec:
                    raise SettlementInputError("ESPN_ATHLETE_CONFLICT:" + pid)
    return sorted((pid, t, n) for pid, (t, n) in seen.items())


def resolve_player(name, team_id, roster):
    """-> (status, athlete_id). status in RESOLVED / UNRESOLVED / AMBIGUOUS."""
    key, team = normalize_name(name), str(team_id or "").strip()
    if not team:
        raise SettlementInputError("TEAM_ID_REQUIRED")
    hits = [pid for pid, t, n in roster if t == team and n == key]
    if len(hits) == 1:
        return "RESOLVED", hits[0]
    return ("AMBIGUOUS" if hits else "UNRESOLVED"), None
