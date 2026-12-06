"""nflverse weekly-roster game-day inactives -> did-not-participate (VOID) for settlement.

Conservative: only status INA confirms the player did not play that week. Reserve,
practice-squad and every other status stay UNKNOWN, so the prop stays UNGRADED, never a loss.
PAPER / 0u / NON_COUNTED research grading.
"""
from sportsedge.grading.settlement import SettlementInputError

NFLVERSE_DNP_STATUSES = {"INA"}


def nflverse_inactive_void(players, roster_rows, season, week):
    """Return a new {player_id: record}; `players` (from nflverse_players) is not mutated.

    Only players ABSENT from the stat box are marked participated=False. A player with a stat
    row who is also listed INA is a source conflict and raises."""
    out = {k: dict(v) for k, v in players.items()}
    seen = set()
    for r in roster_rows:
        if str(r.get("season")) != str(season) or str(r.get("week")) != str(week):
            continue
        pid = r.get("gsis_id")
        if not isinstance(pid, str) or not pid.strip():
            continue
        if pid in seen:
            raise SettlementInputError("DUPLICATE_ROSTER_ROW")
        seen.add(pid)
        status = str(r.get("status") or "").strip().upper()
        if status not in NFLVERSE_DNP_STATUSES:
            continue
        if pid in out:
            raise SettlementInputError("INACTIVE_PLAYER_HAS_STATS")
        out[pid] = {"participated": False, "team": r.get("team"),
                    "dnp_source": "nflverse_roster_weekly:" + status}
    return out
