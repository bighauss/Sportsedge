#!/usr/bin/env python3
"""CFB RUN IT injury intake: manual phone-editable JSON file -> runner injury list.

Source research (2026-11-21): no free programmatic college-football injury source is usable.
  * ESPN core API  .../leagues/college-football/teams/<id>/injuries returns
    {"count":0,"items":[]} for FBS teams (checked Michigan 130, Alabama 333) while the same
    endpoint for an NFL team returns 64 records. The site API .../college-football/teams/<id>/injuries
    returns {}. Empty is NOT "no injuries", so ESPN cannot be used as coverage.
  * CollegeFootballData has no injury endpoint. Other NCAAF injury APIs found are paid.
So coverage comes only from the manual file. A team is "covered" only when the owner lists it
in teams_reviewed; every other team on the card is reported as injury coverage missing.

Manual file (models/cfb/injuries/<YYYY-MM-DD>.json), see models/cfb/injuries/README.md:
  {"schema": "sportsedge-cfb-injuries-v1",
   "reviewed_utc": "2026-11-21T15:00:00Z",
   "teams_reviewed": ["Michigan", "Ohio State"],      # reviewed teams, even with zero injuries
   "injuries": [{"team": "Michigan", "player": "A Player", "position": "QB",
                 "status": "OUT", "starter": true, "source": "team release"}]}

Rules: only status OUT is applied. Questionable/doubtful/probable are listed, never applied.
Role comes only from the position field: QB -> QB (unless starter is false: a backup QB is listed,
not applied); WR/RB/TE -> STAR_SKILL only if starter is true; OL positions -> OL; DB positions -> DB;
anything else is listed but not applied. Never guessed. A team takes at most one QB penalty: a
second OUT quarterback on the same team is listed, not applied, with that reason in its source note.
The manual file overrides any inline intake entry for the same team+player.
"""
from __future__ import annotations
import datetime as dt, hashlib, json

SCHEMA = "sportsedge-cfb-injuries-v1"
STATUSES = {"OUT", "DOUBTFUL", "QUESTIONABLE", "PROBABLE"}
OL = {"OL", "OT", "OG", "C", "T", "G", "LT", "RT", "LG", "RG"}
DB = {"DB", "CB", "S", "FS", "SS", "NB"}
SKILL = {"WR", "RB", "TE"}


class InjuryFileError(ValueError):
    pass


def role_for(position, starter):
    p = str(position or "").strip().upper()
    if p == "QB": return None if starter is False else "QB"
    if p in SKILL: return "STAR_SKILL" if starter is True else None
    if p in OL: return "OL"
    if p in DB: return "DB"
    return None


def load_manual(path):
    """Returns (doc, receipt). Raises InjuryFileError on any schema problem (fail closed)."""
    doc, receipt, _ = load_manual_capture(path)
    return doc, receipt


def load_manual_capture(path, *, prospective=False):
    """Validate, return, and hash one read of the exact original injury input."""
    def nonblank_string(value):
        return isinstance(value, str) and bool(value.strip())

    try:
        with open(path, "rb") as source:
            b = source.read()
    except OSError:
        raise InjuryFileError("INJURY_FILE_UNREADABLE") from None
    try:
        d = json.loads(b)
    except ValueError as e:
        raise InjuryFileError(f"INJURY_FILE_NOT_JSON: {e}")
    if not isinstance(d, dict):
        raise InjuryFileError("INJURY_FILE_NOT_OBJECT")
    if d.get("schema") != SCHEMA: raise InjuryFileError(f"INJURY_FILE_SCHEMA: expected {SCHEMA}")
    rv = d.get("reviewed_utc")
    try:
        reviewed_at = dt.datetime.fromisoformat(str(rv).replace("Z", "+00:00"))
    except ValueError:
        raise InjuryFileError("INJURY_FILE_REVIEWED_UTC_INVALID")
    if prospective and (not isinstance(rv, str) or reviewed_at.utcoffset() is None):
        raise InjuryFileError("INJURY_FILE_REVIEWED_UTC_REQUIRES_OFFSET")
    if not isinstance(d.get("teams_reviewed"), list) or not isinstance(d.get("injuries"), list):
        raise InjuryFileError("INJURY_FILE_NEEDS_teams_reviewed_AND_injuries_LISTS")
    if prospective and not all(nonblank_string(t) for t in d["teams_reviewed"]):
        raise InjuryFileError("INJURY_FILE_TEAM_REVIEW_REQUIRES_NONBLANK_TEAM_NAMES")
    for i, r in enumerate(d["injuries"]):
        if not isinstance(r, dict):
            raise InjuryFileError(f"INJURY_FILE_ROW_{i}_NOT_OBJECT")
        for k in ("team", "player", "status"):
            if prospective and not nonblank_string(r.get(k)):
                raise InjuryFileError(f"INJURY_FILE_ROW_{i}_INVALID_{k}")
            if not str(r.get(k) or "").strip(): raise InjuryFileError(f"INJURY_FILE_ROW_{i}_MISSING_{k}")
        if str(r["status"]).upper() not in STATUSES:
            if prospective:
                raise InjuryFileError(f"INJURY_FILE_ROW_{i}_INVALID_status")
            raise InjuryFileError(f"INJURY_FILE_ROW_{i}_STATUS_{r['status']}")
        if r["team"] not in d["teams_reviewed"]:
            raise InjuryFileError(f"INJURY_FILE_ROW_{i}_TEAM_NOT_IN_teams_reviewed")
    receipt = {"source": "manual_injuries", "path": path, "bytes": len(b),
               "sha256": hashlib.sha256(b).hexdigest(), "observed_utc": rv}
    return d, receipt, b


def merge(intake, manual, path, resolve=lambda t: t):
    """New intake dict with injuries (applied OUT rows), injuries_listed (all rows, with source),
    injuries_reviewed_utc and injury_teams_reviewed. resolve() maps names to exact CFBD teams;
    an unresolved team is listed as unmatched and never applied."""
    out = dict(intake)
    listed = {}
    for r in intake.get("injuries", []):
        listed[(r.get("team"), r.get("player"))] = dict(r, source=r.get("source", "lines_intake"),
                                                        applied=str(r.get("status", "OUT")).upper() == "OUT")
    reviewed = set()
    for t in manual["teams_reviewed"]:
        rt = resolve(t)
        if rt: reviewed.add(rt)
    for r in manual["injuries"]:
        team = resolve(r["team"])
        st = str(r["status"]).upper()
        role = role_for(r.get("position"), r.get("starter"))     # never from a free-typed role
        row = {"team": team or r["team"], "player": r["player"], "position": r.get("position"),
               "role": role, "status": st, "source": f"manual:{path}" + (f" ({r['source']})" if r.get("source") else ""),
               "applied": bool(team and st == "OUT" and role)}
        if not team: row["unmatched_team"] = True
        if r.get("impact") is not None and row["applied"]: row["impact"] = r["impact"]
        listed[(row["team"], row["player"])] = row          # manual overrides inline
    qb_teams = set()
    for row in listed.values():  # one QB penalty per team; the first applied row keeps it
        if row.get("applied") and row.get("role") == "QB":
            if row["team"] in qb_teams:
                row["applied"] = False
                row["source"] = f"{row.get('source', '')} [QB penalty already applied for this team]"
            qb_teams.add(row["team"])
    out["injuries_listed"] = list(listed.values())
    out["injuries"] = [{k: v for k, v in r.items() if k in ("team", "player", "role", "status", "impact", "source")}
                       for r in out["injuries_listed"] if r["applied"]]
    out["injuries_reviewed_utc"] = manual["reviewed_utc"]
    out["injury_teams_reviewed"] = sorted(reviewed)
    return out


def missing_coverage(intake, teams):
    """Teams on the card with no injury review. Only tracked when a coverage list exists."""
    if "injury_teams_reviewed" not in intake: return []
    have = set(intake["injury_teams_reviewed"])
    return sorted({t for t in teams if t not in have})
