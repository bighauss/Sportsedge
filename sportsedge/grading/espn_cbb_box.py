"""ESPN CBB box score adapter for settlement.settle() (#57 P0 grading, PAPER / 0u)."""
from sportsedge.grading.settlement import SettlementInputError


ESPN_CBB_KEYS = {"points": "points", "rebounds": "rebounds", "assists": "assists",
                 "threePointFieldGoalsMade-threePointFieldGoalsAttempted": "threes"}


def _espn_count(raw, made_att=False):
    """ESPN box string -> non-negative int, or None when ESPN shows no value ('--', '')."""
    s = str(raw).strip()
    if s in ("", "--", "-"):
        return None
    if made_att:
        parts = s.split("-")
        if len(parts) != 2 or not all(p.isdigit() for p in parts) or int(parts[0]) > int(parts[1]):
            raise SettlementInputError("BAD_ESPN_MADE_ATTEMPTED:" + s)
        return int(parts[0])
    if not s.isdigit():
        raise SettlementInputError("BAD_ESPN_STAT:" + s)
    return int(s)


def espn_cbb_players(summary):
    """ESPN CBB game summary JSON -> {athlete_id: box record} for settle().

    didNotPlay=True is an explicit DNP -> participated False (settles VOID). A listed
    player with no stat values is participation UNKNOWN (UNGRADED), never zero/loss.
    Players absent from the box are not included (UNGRADED: PLAYER_NOT_IN_BOX_SCORE)."""
    box = (summary or {}).get("boxscore") if isinstance(summary, dict) else None
    teams = box.get("players") if isinstance(box, dict) else None
    if not isinstance(teams, list) or not teams:
        raise SettlementInputError("ESPN_BOX_SCORE_MISSING")
    out = {}
    for t in teams:
        team = str((t.get("team") or {}).get("id") or "") or None
        for grp in t.get("statistics") or []:
            keys = grp.get("keys") or []
            for a in grp.get("athletes") or []:
                pid = str((a.get("athlete") or {}).get("id") or "").strip()
                if not pid:
                    raise SettlementInputError("ESPN_ATHLETE_ID_MISSING")
                if pid in out:
                    raise SettlementInputError("DUPLICATE_PLAYER_ROW")
                rec = {"team": team}
                if a.get("didNotPlay") is True:
                    rec["participated"] = False
                    out[pid] = rec
                    continue
                stats = a.get("stats") or []
                if stats and len(stats) != len(keys):
                    raise SettlementInputError("ESPN_STATS_KEYS_LENGTH_MISMATCH")
                for k, raw in zip(keys, stats):
                    if k in ESPN_CBB_KEYS:
                        v = _espn_count(raw, made_att="-" in k)
                        if v is not None:
                            rec[ESPN_CBB_KEYS[k]] = v
                # Participation is affirmed only when ESPN shows real stat values.
                rec["participated"] = True if any(f in rec for f in ESPN_CBB_KEYS.values()) else None
                out[pid] = rec
    return out
