"""Stable-ID intake for the opt-in shared workload experiment, not a starter feed."""
import csv
import io
from collections import Counter, defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from research.nfl_warehouse import warehouse as W
from tools.run_it_bridge import player_key
from .opportunity_pool import GSIS, PoolError, ROLES

SKILL = ROLES - {"OTHER"}
FIELDS = {"season", "week", "team", "game_type", "status", "position", "gsis_id", "full_name"}


def parse_week(raw, *, season, week, teams):
    if len(teams) != 2 or len(set(teams)) != 2:
        raise PoolError("ROSTER_FIXTURE_UNVERIFIED")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    cols = reader.fieldnames or []
    if len(cols) != len(set(cols)) or not FIELDS <= set(cols):
        raise PoolError("ROSTER_SCHEMA")
    roster = {t: {} for t in teams}
    counts = {t: Counter() for t in teams}
    seen = set()
    for r in reader:
        if None in r or None in r.values():
            raise PoolError("ROSTER_SCHEMA")
        team = r["team"]
        if team not in roster or (r["season"], r["week"], r["game_type"]) != (
            str(season), str(week), "REG"
        ):
            continue
        counts[team]["week_roster_rows"] += 1
        if r["status"] != "ACT":
            counts[team]["not_active_roster"] += 1
            continue
        pos = r["position"]
        if not pos:
            raise PoolError("ROSTER_POSITION_UNVERIFIED")
        pid, name = r["gsis_id"], r["full_name"]
        if not GSIS.fullmatch(pid) or not player_key(name):
            raise PoolError("ROSTER_ID_UNVERIFIED")
        if pid in seen:
            raise PoolError("ROSTER_DUPLICATE_ACTIVE_ID")
        seen.add(pid)
        roster[team][pid] = (name, pos if pos in SKILL else "OTHER")
        counts[team]["active_roster_ids"] += 1
        counts[team]["skill_roster_ids"] += pos in SKILL
    if any(not counts[t]["skill_roster_ids"] for t in teams):
        raise PoolError("ROSTER_WEEK_TEAM_MISSING")
    return roster, {team: dict(c) for team, c in counts.items()}


def for_fixture(wh, *, game_id, freeze_utc):
    """Exact hash-checked current-week roster for both teams; not game-day clearance."""
    s = W.as_of(wh, "schedules", freeze_utc)
    if s is None or s[0]["url"] != W.catalog([])["schedules"]:
        raise PoolError("ROSTER_SCHEDULE_MISSING")
    schedule = csv.DictReader(io.StringIO(s[1].decode("utf-8-sig")))
    selected = [r for r in schedule if r["game_id"] == game_id and r["game_type"] == "REG"]
    if len(selected) != 1:
        raise PoolError("ROSTER_FIXTURE_UNVERIFIED")
    row = selected[0]
    kickoff = datetime.fromisoformat(f"{row['gameday']}T{row['gametime']}").replace(
        tzinfo=ZoneInfo("America/New_York"))
    if W._utc(freeze_utc) >= kickoff:
        raise PoolError("ROSTER_FIXTURE_STARTED")
    season, week = int(row["season"]), int(row["week"])
    name = f"rosters_weekly_{season}"
    found = W.as_of(wh, name, freeze_utc)
    if found is None or found[0]["url"] != W.catalog([season])[name]:
        raise PoolError("ROSTER_SOURCE_MISSING")
    receipt, raw = found
    roster, counts = parse_week(raw, season=season, week=week,
                                teams=(row["away_team"], row["home_team"]))
    return roster, {"game_id": game_id, "season": season, "week": week,
                    "fixture_kickoff_utc": kickoff.isoformat(), "roster_sha256": receipt["sha256"],
                    "schedule_sha256": s[0]["sha256"], "counts": counts,
                    "state": "WEEKLY_ROSTER_ONLY_GAME_DAY_UNVERIFIED"}


def bind_inactives(roster, verified_positions):
    """Match the output of the #761 official fixture verifier, not raw names/quotes.

    Calling code must have validated both official team sections and their
    observation window. This helper cannot authenticate a supplied list, infer
    a starting quarterback or clear an unsupported fixture.
    """
    if verified_positions is None:
        raise PoolError("NO_VERIFIED_OFFICIAL_INACTIVES")
    positions = tuple(verified_positions)
    if {team for _, team, _ in positions} != roster.keys():
        raise PoolError("OFFICIAL_INACTIVE_TEAM_COVERAGE")
    by_name = defaultdict(list)
    for team, players in roster.items():
        for pid, (name, role) in players.items():
            by_name[team, player_key(name)].append((pid, role))
    inactive_ids = {team: set() for team in roster}
    for name, team, role in positions:
        if team not in roster or not role or not player_key(name):
            raise PoolError("OFFICIAL_INACTIVE_FIXTURE_MISMATCH")
        if role not in SKILL:
            continue
        matches = by_name[team, player_key(name)]
        if len(matches) != 1 or matches[0][1] != role:
            raise PoolError("OFFICIAL_SKILL_PLAYER_ID_UNRESOLVED")
        pid, _ = matches[0]
        if pid in inactive_ids[team]:
            raise PoolError("OFFICIAL_DUPLICATE_INACTIVE_ID")
        inactive_ids[team].add(pid)
    if any(roster[t][p][1] == "QB" for t, ids in inactive_ids.items() for p in ids):
        raise PoolError("QB_HOLD")
    return {
        team: {"roster_roles": {p: position for p, (_, position) in entries.items()},
               "inactive_ids": tuple(sorted(inactive_ids[team]))}
        for team, entries in roster.items()
    }
