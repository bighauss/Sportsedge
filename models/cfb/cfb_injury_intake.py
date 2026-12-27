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
The manual file overrides any inline intake entry for the same team+player (names compared without
case, spaces or punctuation). Inline rows go through the same checks with or without a manual file:
team names are resolved, a player counts once, a team takes one QB penalty. A row that is not applied
because its team, status or statuses cannot be read is named in "injuries_not_applied", never dropped.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, math, re, unicodedata

SCHEMA = "sportsedge-cfb-injuries-v1"
STATUSES = {"OUT", "DOUBTFUL", "QUESTIONABLE", "PROBABLE"}
OL = {"OL", "OT", "OG", "C", "T", "G", "LT", "RT", "LG", "RG"}
DB = {"DB", "CB", "S", "FS", "SS", "NB"}
SKILL = {"WR", "RB", "TE"}


class InjuryFileError(ValueError):
    pass


def _impact_ok(v):
    if v in (None, ""):
        return True
    try:
        return not isinstance(v, bool) and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _key(team, player, i):
    """One player of one team, however the name is typed. A row without a name stands for itself."""
    n = unicodedata.normalize("NFKD", str(player or "")).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z0-9]", "", n)
    return (team, n) if n else (team, "", i)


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
    said = {}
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
        if not _impact_ok(r.get("impact")):
            raise InjuryFileError(f"INJURY_FILE_ROW_{i}_IMPACT_NOT_A_NUMBER")
        if said.setdefault(_key(r["team"], r["player"], i), str(r["status"]).upper()) != str(r["status"]).upper():
            raise InjuryFileError(f"INJURY_FILE_ROW_{i}_STATUS_CONFLICTS_WITH_AN_EARLIER_ROW")
    receipt = {"source": "manual_injuries", "path": path, "bytes": len(b),
               "sha256": hashlib.sha256(b).hexdigest(), "observed_utc": rv}
    return d, receipt, b


def inline_rows(intake, resolve=lambda t: t):
    """{player key: row} of the lines intake's own rows, plus "applied" and, when a row cannot be read, "why"."""
    rows = intake.get("injuries", [])
    if not isinstance(rows, list):
        raise InjuryFileError("INJURY_INTAKE_NOT_A_LIST")
    out = {}
    for i, r in enumerate(rows):
        if not isinstance(r, dict) or not isinstance(r.get("team"), str) or not r["team"].strip():
            raise InjuryFileError(f"INJURY_INTAKE_ROW_{i}_NEEDS_A_TEAM")
        if not _impact_ok(r.get("impact")):
            raise InjuryFileError(f"INJURY_INTAKE_ROW_{i}_IMPACT_NOT_A_NUMBER")
        team, st = resolve(r["team"]), str(r.get("status", "OUT")).strip().upper()
        row = dict(r, team=team or r["team"], status=st, applied=bool(team and st == "OUT"))
        if not team:
            row.update(unmatched_team=True, why="team not matched to a CFBD team")
        elif st not in STATUSES:
            row["why"] = f"status {st!r} is not one of {', '.join(sorted(STATUSES))}"
        first = out.setdefault(_key(row["team"], r.get("player"), i), row)
        if first["status"] != st:                       # which one holds is unknown, so neither moves a forecast
            first.update(applied=False, why="two different statuses listed for this player")
    return out


def _one_qb(rows):
    """One QB penalty per team; the first applied row keeps it."""
    teams = set()
    for r in rows:
        if r.get("applied") and str(r.get("role", "")).upper() == "QB":
            if r["team"] in teams:
                r["applied"], r["extra_qb"] = False, True
            teams.add(r["team"])


def _not_applied(rows):
    """(team, reason) for every row the forecast leaves out for a reason other than its own status or role."""
    return [(r["team"], f"INJURY_ROW_NOT_APPLIED: {r.get('player') or 'unnamed player'}: "
             + (r.get("why") or ("team not matched to a CFBD team" if r.get("unmatched_team") else "QB penalty already applied for this team")))
            for r in rows if r.get("why") or r.get("unmatched_team") or r.get("extra_qb")]


def clean_inline(intake, resolve=lambda t: t):
    """New intake dict for a run without a manual file: the same rows with CFBD team names, one per player."""
    rows = list(inline_rows(intake, resolve).values())
    _one_qb(rows)
    keep = [r for r in rows if not (r.get("why") or r.get("extra_qb"))]
    listed = intake.get("injury_teams_reviewed")
    seen = {"injury_teams_reviewed": sorted({t for t in map(resolve, listed) if t})} if isinstance(listed, list) else {}
    return dict(intake, **seen, injuries=[{k: v for k, v in r.items() if k != "applied"} for r in keep],
                injuries_not_applied=_not_applied(rows))


def merge(intake, manual, path, resolve=lambda t: t):
    """New intake dict with injuries (applied OUT rows), injuries_listed (all rows, with source),
    injuries_reviewed_utc, injury_teams_reviewed and injury_row_clocks: {team: the review times its applied rows
    rest on}. An inline row keeps the intake's own review time (None if it gave none): the manual file's time says
    when the manual rows were checked, not somebody else's. resolve() maps names to exact CFBD teams;
    an unresolved team is listed as unmatched and never applied."""
    out = dict(intake)
    listed = {k: dict(r, source=r.get("source", "lines_intake")) for k, r in inline_rows(intake, resolve).items()}
    reviewed, typed = set(), set()
    for t in manual["teams_reviewed"]:
        rt = resolve(t)
        if rt: reviewed.add(rt)
    for i, r in enumerate(manual["injuries"]):
        team = resolve(r["team"])
        st = str(r["status"]).upper()
        role = role_for(r.get("position"), r.get("starter"))     # never from a free-typed role
        row = {"team": team or r["team"], "player": r["player"], "position": r.get("position"),
               "role": role, "status": st, "source": f"manual:{path}" + (f" ({r['source']})" if r.get("source") else ""),
               "applied": bool(team and st == "OUT" and role)}
        if not team: row["unmatched_team"] = True
        if r.get("impact") is not None and row["applied"]: row["impact"] = r["impact"]
        k = _key(row["team"], row["player"], i)
        listed[k] = row          # manual overrides inline
        typed.add(k)
    _one_qb(listed.values())
    for row in listed.values():
        if row.get("extra_qb"):
            row["source"] = f"{row.get('source', '')} [QB penalty already applied for this team]"
    out["injuries_listed"] = [{k: v for k, v in r.items() if k not in ("why", "extra_qb")} for r in listed.values()]
    out["injuries_not_applied"] = _not_applied(listed.values())
    out["injuries"] = [{k: v for k, v in r.items() if k in ("team", "player", "role", "status", "impact", "source")}
                       for r in out["injuries_listed"] if r["applied"]]
    clocks = {}
    for k, r in listed.items():
        if r["applied"]:
            clocks.setdefault(r["team"], []).append(manual["reviewed_utc"] if k in typed else intake.get("injuries_reviewed_utc"))
    out["injury_row_clocks"] = clocks
    out["injuries_reviewed_utc"] = manual["reviewed_utc"]
    out["injury_teams_reviewed"] = sorted(reviewed)
    return out


def missing_coverage(intake, teams):
    """Teams on the card with no injury review. Without a list nobody is known to have been reviewed."""
    have = intake.get("injury_teams_reviewed")
    have = set(have) if isinstance(have, list) else set()
    return sorted({t for t in teams if t not in have})
