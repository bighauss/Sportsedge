"""One canonical id for a team, player, event and market, with per-provider aliases. PAPER / 0u.

Ids: "NFL:team:KC", "CBB:team:150" (provider-native team id), "NFL:player:00-0033873",
"CFB:event:401856634", and a market id string from `market_id`.

A spelling that fits two entities is AMBIGUOUS and a spelling nobody registered is UNKNOWN; both
raise. There is no fuzzy match. Alias tables already in the repo are loaded, not copied, and each
alias remembers where it came from.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import unicodedata

KINDS = ("team", "player", "event")
SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")


class Unresolved(LookupError):
    """str(e) starts with UNKNOWN, AMBIGUOUS or a named mismatch."""


def norm(s):
    """Accent, case, punctuation and '&' insensitive (same rule as models/cbb/cbb_run_it.norm)."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def person(s):
    """Player-name key: norm without a generational suffix ('Chris Godwin Jr.' = 'Chris Godwin')."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return norm(re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?\s*$", "", s.strip()))


class Entities:
    def __init__(self, sport):
        if sport not in SPORTS:
            raise ValueError("UNKNOWN_SPORT")
        self.sport = sport
        self.names = {}        # id -> display name
        self._alias = {}       # (kind, scope, key) -> {id: source}
        self._events = {}      # id -> (away id, home id, start)

    def _id(self, kind, native):
        if kind not in KINDS or not str(native).strip():
            raise ValueError("INVALID_ENTITY")
        return f"{self.sport}:{kind}:{native}"

    def alias(self, kind, ident, spelling, source, scope=""):
        """scope narrows a spelling: a provider name for ids, a team id for player names."""
        if ident not in self.names:
            raise Unresolved("UNKNOWN_ID:" + str(ident))
        key = (person if kind == "player" and not scope.startswith("provider=") else norm)(spelling)
        if key:
            self._alias.setdefault((kind, scope, key), {}).setdefault(ident, source)

    def add(self, kind, native, name, source, spellings=(), provider_ids=None, team=None):
        ident = self._id(kind, native)
        if self.names.setdefault(ident, name) != name:
            raise ValueError("ID_REUSED_WITH_OTHER_NAME:" + ident)
        for s in (name, *spellings):
            if s and s == s:                                # drops None and NaN
                self.alias(kind, ident, s, source)
                if team:
                    self.alias(kind, ident, s, source, scope="team=" + team)
        for provider, pid in (provider_ids or {}).items():
            if pid and pid == pid:
                self.alias(kind, ident, pid, source, scope="provider=" + provider)
        return ident

    def resolve(self, kind, spelling, *, team=None, provider=None):
        """The one id, or Unresolved. With `team`, the player must be on that team."""
        scope = "provider=" + provider if provider else "team=" + team if team else ""
        if kind == "team" and self.sport in ("CBB", "CFB") and not provider:
            spelling = re.sub(r"^\s*#?\d{1,2}\s+", "", str(spelling))      # poll rank printed before the name
        key = (norm if provider or kind != "player" else person)(spelling)
        hits = self._alias.get((kind, scope, key), {})
        if len(hits) != 1:
            why = "AMBIGUOUS" if hits else "UNKNOWN"
            raise Unresolved(f"{why}_{kind.upper()}:{spelling}" + (f":{sorted(hits)}" if hits else ""))
        return next(iter(hits))

    def link(self, spellings, source):
        """Spellings that mean one team: if exactly one team already owns any of them, it gets them all.
        Returns that id, or None when no team or more than one matches (nothing is added)."""
        found = {i for s in spellings for i in self._alias.get(("team", "", norm(s)), {})}
        if len(found) != 1:
            return None
        ident = found.pop()
        for s in spellings:
            self.alias("team", ident, s, source)
        return ident

    # -- events --------------------------------------------------------------------------------------
    def add_event(self, native, away_id, home_id, start_utc, source):
        if away_id == home_id or away_id not in self.names or home_id not in self.names:
            raise ValueError("EVENT_TEAMS_INVALID")
        ident = self.add("event", native, f"{self.names[away_id]} @ {self.names[home_id]}", source)
        self._events[ident] = (away_id, home_id, _utc(start_utc))
        return ident

    def resolve_event(self, away, home, start_utc, *, within_hours=12, neutral=False):
        """Event by team spellings and start time. A reversed home/away is refused unless the game is
        flagged neutral; two games in the window (a double-header) are AMBIGUOUS."""
        a, h, t = self.resolve("team", away), self.resolve("team", home), _utc(start_utc)
        near = {i: e for i, e in self._events.items()
                if {e[0], e[1]} == {a, h} and abs(e[2] - t) <= timedelta(hours=within_hours)}
        if len(near) != 1:
            raise Unresolved(("AMBIGUOUS" if near else "UNKNOWN") + f"_EVENT:{away}@{home}")
        ident, (ea, _, _) = next(iter(near.items()))
        if ea != a and not neutral:
            raise Unresolved(f"HOME_AWAY_REVERSED:{away}@{home}")
        return ident


def _utc(s):
    t = s if isinstance(s, datetime) else datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIME")
    return t.astimezone(timezone.utc)


def market_id(sport, event, market, period="FG", player=None, line=None):
    """Canonical market string. Side is not part of it: both sides of one quote share the id.
    `line` is the home line for a spread, as on the board."""
    from sportsedge.sim.price_board import NO_LINE, PERIODS, market_name
    name = market_name(market)
    if sport not in SPORTS or not event:
        raise ValueError("INVALID_MARKET")
    p = str(period or "FG").upper()
    text = ""
    if name not in NO_LINE:
        x = float(line)
        if x * 2 != int(x * 2):
            raise ValueError("LINE_INVALID")
        text = f"{x + 0.0:g}"
    # A line is a line: the main and the alternate rung at the same number are the same market.
    return "|".join((sport, str(event), name.removeprefix("ALT_"), PERIODS.get(p, p), str(player or ""), text))


# -- loaders ----------------------------------------------------------------------------------------
def nfl_teams():
    """32 teams on nflverse codes, from tools/nfl_muse_to_bridge.TEAMS and the shared code aliases."""
    from research.nfl_usage_props.usage_props import TEAM_ALIAS
    from tools.nfl_muse_to_bridge import TEAMS
    e = Entities("NFL")
    for full, code in TEAMS.items():
        city, mascot = full.rsplit(" ", 1)
        short = {"New York": "NY", "Los Angeles": "LA"}.get(city, code)
        e.add("team", code, full, "tools/nfl_muse_to_bridge.py", (code, mascot, f"{short} {mascot}", f"{code} {mascot}"))
    for old, code in TEAM_ALIAS.items():
        e.alias("team", f"NFL:team:{code}", old, "research/nfl_usage_props/usage_props.py")
    return e


def nfl_players(e, rows, season):
    """rows: nflverse players table (dicts). Players last seen before `season` are left out, so a
    retired namesake cannot make an active player ambiguous."""
    for r in rows:
        if r.get("gsis_id") and r.get("last_season") == r.get("last_season") and int(r["last_season"]) >= season:
            try:
                team = e.resolve("team", r.get("latest_team"))
            except Unresolved:
                team = None
            e.add("player", r["gsis_id"], r["display_name"], "nflverse players",
                  (r.get("football_name") and f"{r['football_name']} {r['last_name']}",), team=team,
                  provider_ids={p: r.get(p + "_id") for p in ("espn", "pfr", "esb", "nfl")})
    return e


# DraftKings college wording seen on captured boards that no provider spelling covers.
BOARD_WORDING = (("Mississippi Valley", "Mississippi Valley State"), ("Seattle", "Seattle U"),
                 ("MD Eastern Shore", "Maryland Eastern Shore"), ("CSU Bakersfield", "Cal State Bakersfield"),
                 ("Central Connecticut State", "Central Connecticut"))


def college_teams(sport, rows, *, division=None):
    """rows: SportsDataverse schedule rows (home_*/away_*). Names, abbreviations and the repo's
    alias tables are all registered; a shared abbreviation simply becomes AMBIGUOUS."""
    e = Entities(sport)
    src = f"sportsdataverse {sport.lower()} schedule"
    names = {}
    for r in rows:
        for s in ("home_", "away_"):
            tid, loc = r.get(s + "id"), r.get(s + "location") or r.get(s + "team")
            if tid is None or tid != tid or int(tid) <= 0 or not loc or (division and r.get(s + "division") != division):
                continue
            names.setdefault(int(tid), (loc, {r.get(s + k) for k in ("display_name", "short_display_name", "abbreviation")}))
    for tid, (loc, more) in sorted(names.items()):
        e.add("team", tid, loc, src, more, provider_ids={"espn": tid})
    for group, where in _repo_alias_groups(sport):
        e.link(group, where)
    return e


def _repo_alias_groups(sport):
    from research.crosscheck.hasla_torvik_divergence import ALIASES as HASLA
    from research.line_replay.build_college import _ALIAS as REPLAY
    if sport == "CBB":
        from models.cbb import cbb_run_it as R
        for k, v in R.ALIASES.items():
            yield (k, *v), "models/cbb/cbb_run_it.py ALIASES"
        for k, v in R.DATED_BOARD_ALIASES.items():
            yield (k, v), "models/cbb/cbb_run_it.py DATED_BOARD_ALIASES"
    if sport == "CFB":
        from models.cfb import cfb_run_it as R
        for k, v in R.ALIASES.items():
            yield (k, *v), "models/cfb/cfb_run_it.py ALIASES"
    for table, where in ((REPLAY, "research/line_replay/build_college.py"),
                         (HASLA, "research/crosscheck/hasla_torvik_divergence.py")):
        for k, v in table.items():
            yield (k, v), where
    for group in BOARD_WORDING if sport == "CBB" else ():
        yield group, "captured DraftKings board wording"


def mlb_teams(rows):
    """rows: mlb_schedule rows. Regular-season teams only, so exhibition opponents stay out."""
    e, names = Entities("MLB"), {}
    for r in rows:
        if r.get("game_type") == "R":
            for s in ("home_", "away_"):
                names[int(r[s + "team_id"])] = r[s + "team_name"]
    for tid, name in sorted(names.items()):
        e.add("team", tid, name, "sportsdataverse mlb schedule", provider_ids={"mlbam": tid})
    return e
