"""ESPN CFB box score adapter for settlement.settle() (#57 P0 grading, PAPER / 0u).

ESPN football boxes list a player once per stat category (passing, rushing, receiving,
...). Records are merged per athlete id. A category the player is absent from is left
MISSING (unknown), never filled with zero, so props needing it settle UNGRADED. TD
scorer markets need rushing, receiving AND return TD fields; ESPN only lists return
categories for returners, so those stay UNGRADED by design (fail closed)."""
from sportsedge.grading.settlement import SettlementInputError, settle

# (category, ESPN key) -> settle() field. Key names are unverified against a hashed
# real ESPN summary; unknown keys are ignored, so a renamed key yields UNGRADED, not 0.
ESPN_CFB_KEYS = {
    ("passing", "completions/passingAttempts"): ("completions", "attempts"),
    ("passing", "passingYards"): ("passing_yards",),
    ("passing", "passingTouchdowns"): ("passing_tds",),
    ("rushing", "rushingAttempts"): ("carries",),
    ("rushing", "rushingYards"): ("rushing_yards",),
    ("rushing", "rushingTouchdowns"): ("rushing_tds",),
    ("receiving", "receptions"): ("receptions",),
    ("receiving", "receivingYards"): ("receiving_yards",),
    ("receiving", "receivingTouchdowns"): ("receiving_tds",),
}


def _int(raw, signed=False):
    s = str(raw).strip()
    if s in ("", "--", "-"):
        return None
    body = s[1:] if signed and s.startswith("-") else s
    if not (body.isascii() and body.isdigit()):   # isdigit() accepts e.g. U+00B2; int() then raises bare ValueError
        raise SettlementInputError("BAD_ESPN_STAT:" + s)
    return int(s)


def _values(key, raw):
    if "/" in key:
        s = str(raw).strip()
        if s in ("", "--", "-"):
            return None
        parts = s.split("/")
        if len(parts) != 2 or not all(p.isascii() and p.isdigit() for p in parts) or int(parts[0]) > int(parts[1]):
            raise SettlementInputError("BAD_ESPN_MADE_ATTEMPTED:" + s)
        return [int(parts[0]), int(parts[1])]
    v = _int(raw, signed=key.endswith("Yards"))   # yardage can be negative; counts cannot
    return None if v is None else [v]


def espn_cfb_players(summary):
    """ESPN CFB game summary JSON -> {athlete_id: box record} for settle()."""
    box = (summary or {}).get("boxscore") if isinstance(summary, dict) else None
    teams = box.get("players") if isinstance(box, dict) else None
    if not isinstance(teams, list) or not teams:
        raise SettlementInputError("ESPN_BOX_SCORE_MISSING")
    out, seen = {}, set()
    for t in teams:
        team = str((t.get("team") or {}).get("id") or "") or None
        for grp in t.get("statistics") or []:
            cat = str(grp.get("name") or "")
            keys = grp.get("keys") or []
            for a in grp.get("athletes") or []:
                pid = str((a.get("athlete") or {}).get("id") or "").strip()
                if not pid:
                    raise SettlementInputError("ESPN_ATHLETE_ID_MISSING")
                if (pid, cat) in seen:
                    raise SettlementInputError("DUPLICATE_PLAYER_ROW")
                seen.add((pid, cat))
                rec = out.setdefault(pid, {"team": team, "participated": None})
                if rec["team"] != team:
                    raise SettlementInputError("PLAYER_TEAM_CONFLICT")
                if a.get("didNotPlay") is True:
                    if any(k not in ("team", "participated") for k in rec):
                        raise SettlementInputError("DNP_WITH_STATS")
                    # stats on the DNP row itself are contradictory too: never a silent VOID
                    if any(ESPN_CFB_KEYS.get((cat, k)) and _values(k, raw) is not None
                           for k, raw in zip(keys, a.get("stats") or [])):
                        raise SettlementInputError("DNP_WITH_STATS")
                    rec["participated"] = False
                    continue
                if rec["participated"] is False:
                    raise SettlementInputError("DNP_WITH_STATS")
                stats = a.get("stats") or []
                if stats and len(stats) != len(keys):
                    raise SettlementInputError("ESPN_STATS_KEYS_LENGTH_MISMATCH")
                for k, raw in zip(keys, stats):
                    fields = ESPN_CFB_KEYS.get((cat, k))
                    if not fields:
                        continue
                    vals = _values(k, raw)
                    if vals is None:
                        continue
                    for f, v in zip(fields, vals):
                        rec[f] = v
                        rec["participated"] = True
    return out


def settle_cfb_prop(selection, event, summary):
    """Grade one CFB player prop from the ESPN summary of the selection's own game.

    The summary must name its game (header.id) and it must equal selection['event_id'];
    otherwise it is refused (fail closed), so one game's box can never grade another's prop."""
    if not isinstance(selection, dict) or not isinstance(event, dict):
        raise SettlementInputError("SELECTION_AND_EVENT_MUST_BE_OBJECTS")
    hdr = summary.get("header") if isinstance(summary, dict) else None
    hid = hdr.get("id") if isinstance(hdr, dict) else None
    if hid in (None, ""):
        raise SettlementInputError("SUMMARY_EVENT_ID_MISSING")
    if str(hid) != str(selection.get("event_id")):
        raise SettlementInputError("SUMMARY_EVENT_ID_MISMATCH")
    return settle(selection, event, espn_cfb_players(summary))
