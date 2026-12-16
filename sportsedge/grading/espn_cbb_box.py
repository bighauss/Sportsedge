"""ESPN CBB box score adapter for settlement.settle() (#57 P0 grading, PAPER / 0u)."""
import dataclasses
import json
from types import MappingProxyType

from sportsedge.grading.settlement import (GradeRecord, SettlementInputError, _american, _digest,
                                           _profit, settle)


ESPN_CBB_KEYS = {"points": "points", "rebounds": "rebounds", "assists": "assists",
                 "threePointFieldGoalsMade-threePointFieldGoalsAttempted": "threes"}


def _espn_count(raw, made_att=False):
    """ESPN box string -> non-negative int, or None when ESPN shows no value ('--', '')."""
    s = str(raw).strip()
    if s in ("", "--", "-"):
        return None
    if made_att:
        parts = s.split("-")
        if len(parts) != 2 or not all(p.isascii() and p.isdigit() for p in parts) or int(parts[0]) > int(parts[1]):
            raise SettlementInputError("BAD_ESPN_MADE_ATTEMPTED:" + s)
        return int(parts[0])
    if not (s.isascii() and s.isdigit()):   # isdigit() accepts e.g. U+00B2; int() then raises bare ValueError
        raise SettlementInputError("BAD_ESPN_STAT:" + s)
    return int(s)


def espn_cbb_players(summary):
    """ESPN CBB game summary JSON -> {athlete_id: box record} for settle().

    didNotPlay=True with no stat values is an explicit DNP -> participated False (settles
    VOID); didNotPlay=True with stat values raises DNP_WITH_STATS (contradictory). A listed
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
                    # DNP plus real stat values is contradictory evidence: refuse, never VOID.
                    if any(_espn_count(raw, made_att="-" in k) is not None
                           for k, raw in zip(keys, a.get("stats") or []) if k in ESPN_CBB_KEYS):
                        raise SettlementInputError("DNP_WITH_STATS")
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


# ---------------------------------------------------------------------------
# Team-label resolver (#57 grader gap): props may be keyed by an abbreviation or
# name ("UGA", "Georgia", "Georgia Bulldogs") instead of the ESPN numeric team id.
# settle() only accepts the ESPN id and raises PLAYER_TEAM_MISMATCH otherwise, so a
# label-keyed prop could never be graded. The resolver below maps a label to an ESPN
# team id using ONLY the team objects inside the SAME game's ESPN summary. Rules:
#   * exact match after casefold + whitespace-collapse; no fuzzy / substring /
#     mascot-drop / edit-distance / punctuation matching;
#   * a digit-only label is an ESPN id and must equal one of this game's two ids;
#   * a label matching exactly one team of this game resolves; zero or both ->
#     unresolved with a reason code; the caller then leaves the prop UNGRADED.
# Nothing here ever guesses; any doubt stays UNGRADED.
# ---------------------------------------------------------------------------
TEAM_LABEL_FIELDS = ("abbreviation", "displayName", "shortDisplayName", "location")

TEAM_UNRESOLVED_CODES = ("TEAM_LABEL_MISSING", "TEAM_SUMMARY_UNUSABLE", "TEAM_SUMMARY_INCONSISTENT",
                         "TEAM_ID_NOT_IN_GAME", "TEAM_LABEL_NO_MATCH", "TEAM_LABEL_AMBIGUOUS")


def _norm_label(v):
    if not isinstance(v, str):
        return None
    s = " ".join(v.split()).casefold()
    return s or None


def espn_game_teams(summary):
    """ESPN summary -> {team_id: {field: value}} for THIS game, from the summary's own team
    objects (boxscore.players[].team, boxscore.teams[].team, header.competitions[0].competitors[].team).
    Returns (teams, None) or (None, reason_code). Same-id objects are merged; two different
    non-empty values for one field of one id -> TEAM_SUMMARY_INCONSISTENT. Exactly two distinct
    ids are required, else TEAM_SUMMARY_UNUSABLE."""
    if not isinstance(summary, dict):
        return None, "TEAM_SUMMARY_UNUSABLE"
    objs = []
    box = summary.get("boxscore")
    if isinstance(box, dict):
        for key in ("players", "teams"):
            for t in box.get(key) or []:
                if isinstance(t, dict) and isinstance(t.get("team"), dict):
                    objs.append(t["team"])
    hdr = summary.get("header")
    comps = hdr.get("competitions") if isinstance(hdr, dict) else None
    if isinstance(comps, list) and comps and isinstance(comps[0], dict):
        for c in comps[0].get("competitors") or []:
            if isinstance(c, dict) and isinstance(c.get("team"), dict):
                objs.append(c["team"])
    teams = {}
    for o in objs:
        tid = str(o.get("id") or "").strip()
        if not tid:
            return None, "TEAM_SUMMARY_UNUSABLE"
        rec = teams.setdefault(tid, {})
        for f in TEAM_LABEL_FIELDS:
            v = o.get(f)
            if isinstance(v, str) and v.strip():
                if f in rec and _norm_label(rec[f]) != _norm_label(v):
                    return None, "TEAM_SUMMARY_INCONSISTENT"
                rec.setdefault(f, v)
    if len(teams) != 2:
        return None, "TEAM_SUMMARY_UNUSABLE"
    return teams, None


def resolve_espn_team(summary, label):
    """Resolve a team label to an ESPN team id for the game in 'summary'.

    Returns (team_id | None, info) where info is {"input", "team_id", "matched": [fields]} on
    success, or {"input", "team_id": None, "reason": <code in TEAM_UNRESOLVED_CODES>} otherwise."""
    info = {"input": label, "team_id": None}
    if not isinstance(label, str) or not label.strip():
        info["reason"] = "TEAM_LABEL_MISSING"
        return None, info
    teams, why = espn_game_teams(summary)
    if teams is None:
        info["reason"] = why
        return None, info
    lab = label.strip()
    if lab.isdigit():
        if lab in teams:
            info.update(team_id=lab, matched=["id"])
            return lab, info
        info["reason"] = "TEAM_ID_NOT_IN_GAME"
        return None, info
    want = _norm_label(lab)
    hits = {}
    for tid, rec in teams.items():
        fields = [f for f, v in rec.items() if _norm_label(v) == want]
        if fields:
            hits[tid] = sorted(fields)
    if len(hits) == 1:
        tid, fields = next(iter(hits.items()))
        info.update(team_id=tid, matched=fields)
        return tid, info
    info["reason"] = "TEAM_LABEL_AMBIGUOUS" if hits else "TEAM_LABEL_NO_MATCH"
    if hits:
        info["candidates"] = {tid: f for tid, f in sorted(hits.items())}
    return None, info


def settle_cbb_prop(selection, event, summary):
    """Grade one CBB player prop from an ESPN summary, accepting a team label.

    Returns (GradeRecord, resolution). selection['team'] may be the ESPN numeric id, an
    abbreviation or a name; it is resolved against THIS game's summary. Unresolved -> an
    UNGRADED record with reason 'TEAM_UNRESOLVED:<code>' and 0.0 profit; it is never graded and
    never guessed. A resolved team goes through settle() unchanged (so a resolved team that is
    not the player's own box-score team still raises PLAYER_TEAM_MISMATCH). The returned record
    carries the ORIGINAL selection (sha256 of what was submitted); the resolution is returned
    beside it. A selection with no 'team' is passed straight to settle() as before."""
    if not isinstance(selection, dict) or not isinstance(event, dict):
        raise SettlementInputError("SELECTION_AND_EVENT_MUST_BE_OBJECTS")
    hdr = summary.get("header") if isinstance(summary, dict) else None
    hid = hdr.get("id") if isinstance(hdr, dict) else None
    if hid in (None, ""):   # cannot prove this summary is the selection's game: fail closed
        raise SettlementInputError("SUMMARY_EVENT_ID_MISSING")
    if str(hid) != str(selection.get("event_id")):
        raise SettlementInputError("SUMMARY_EVENT_ID_MISMATCH")
    players = espn_cbb_players(summary)
    team = selection.get("team")
    if team is None:
        return settle(selection, event, players), {"input": None, "team_id": None, "matched": []}
    tid, info = resolve_espn_team(summary, team)
    snap = json.loads(json.dumps(selection, default=str))
    if tid is None:
        if selection.get("sport") != event.get("sport"):
            raise SettlementInputError("SPORT_MISMATCH")
        if selection.get("event_id") != event.get("event_id"):
            raise SettlementInputError("EVENT_ID_MISMATCH")
        price = _american(selection.get("price"))
        rec = GradeRecord(result="UNGRADED", reason="TEAM_UNRESOLVED:" + info["reason"],
                          profit_units=_profit("UNGRADED", price), graded_value=None,
                          selection_sha256=_digest(snap), selection=MappingProxyType(snap))
        return rec, info
    resolved = dict(selection)
    resolved["team"] = tid
    rec = settle(resolved, event, players)
    rec = dataclasses.replace(rec, selection_sha256=_digest(snap), selection=MappingProxyType(snap))
    return rec, info
