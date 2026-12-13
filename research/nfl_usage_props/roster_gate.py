"""Bind an NFL prop's quoted fixture and club to a pregame weekly-roster GSIS ID.

This opt-in research helper is not wired into pricing. A weekly ACT row and
historical match do not replace an official inactive report, availability check,
or fixture-wide QB hold. It never repairs, reassigns, or guesses a quote.
"""
from collections import defaultdict
import csv
from datetime import datetime
import io
import re
from zoneinfo import ZoneInfo

from cli import norm, team_code
from usage_props import WH

ET = ZoneInfo("America/New_York")
GSIS = re.compile(r"[0-9]{2}-[0-9]{7}")


class IdentityHold(ValueError):
    pass


class RosterGate:
    def __init__(self, fixtures, members, evidence=None):
        self.fixtures = fixtures
        self.members = members
        self.evidence = evidence

    @classmethod
    def build(cls, schedule, roster, *, season, week, freeze_utc, evidence=None):
        freeze = datetime.fromisoformat(freeze_utc.replace("Z", "+00:00"))
        if freeze.tzinfo is None or freeze.utcoffset() is None:
            raise IdentityHold("FREEZE_TIMESTAMP_UNVERIFIED")

        def in_scope(row):
            return (str(row.get("season")) == str(season) and str(row.get("week")) == str(week)
                    and row.get("game_type") == "REG")

        fixtures = defaultdict(list)
        for g in schedule:
            if not in_scope(g):
                continue
            away, home = team_code(g.get("away_team")), team_code(g.get("home_team"))
            if not away or not home or away == home:
                continue
            gid = g.get("game_id") or ""
            if not gid or g.get("away_score") or g.get("home_score"):
                continue
            try:
                ko = datetime.strptime(f"{g['gameday']} {g['gametime']}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
            except (KeyError, ValueError):
                continue
            if freeze < ko:
                fixtures[(away, home)].append(gid)
        members = defaultdict(set)
        for row in roster:
            if not in_scope(row):
                continue
            t, name = team_code(row.get("team")), norm(row.get("full_name") or "")
            if t and name:
                members[(t, name)].add((row.get("gsis_id") or "", row.get("status") or ""))
        return cls(fixtures, members, evidence)

    @classmethod
    def from_warehouse(cls, warehouse, *, season, week, freeze_utc):
        receipts = {}
        data = []
        for table in ("schedules", f"rosters_weekly_{season}"):
            got = WH.as_of(warehouse, table, freeze_utc)
            if got is None:
                raise IdentityHold("NO_PREGAME_" + ("SCHEDULE" if not data else "ROSTER") + "_RECEIPT")
            receipt, raw = got
            receipts[table] = receipt["sha256"]
            data.append(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        return cls.build(*data, season=season, week=week, freeze_utc=freeze_utc, evidence=receipts)

    def resolve(self, quote, history):
        """Return (schedule game ID, quoted club, current roster GSIS ID) or hold."""
        team = team_code(quote.get("team"))
        if not team:
            raise IdentityHold("QUOTE_TEAM_MISSING")
        pairing = tuple(team_code(s) for s in str(quote.get("game") or "").split("@"))
        candidates = self.fixtures.get(pairing, ())
        if len(candidates) != 1:
            raise IdentityHold("SCHEDULE_FIXTURE_UNVERIFIED")
        if team not in pairing:
            raise IdentityHold("QUOTE_TEAM_NOT_IN_FIXTURE")
        players = self.members.get((team, norm(quote.get("player") or "")), ())
        if not players:
            raise IdentityHold("CURRENT_ROSTER_NO_MATCH")
        if len(players) != 1:
            raise IdentityHold("CURRENT_ROSTER_AMBIGUOUS")
        (pid, status), = players
        if not GSIS.fullmatch(pid):
            raise IdentityHold("CURRENT_ROSTER_ID_UNVERIFIED")
        if status != "ACT":
            raise IdentityHold("CURRENT_ROSTER_NOT_ACTIVE")
        if team_code(history.get(pid, {}).get("team")) != team:
            raise IdentityHold("U1_HISTORY_CLUB_UNVERIFIED")
        return candidates[0], team, pid
