"""Grade NFL player-prop rungs ("Name k+ Market") from two independent sources. PAPER / 0u.

A rung is graded only when the nflverse weekly player stats (captured after kickoff) and the ESPN game
summary box score (a confirmed final, via espn_final_evidence.inspect) give the same stat. Otherwise the
row is held with a named reason. A player missing from either source is held, never graded and never
VOID-ed by assumption (no-play cannot be told apart from a name mismatch). In the ESPN box a player who
appears in some category but not in the one asked for counts as 0 there.

Both sources list nobody for a player who took snaps and recorded nothing. Holding him removes only losing
Overs from the record, so an optional third source (nflverse snap_counts CSV) settles him at 0 when it shows
offensive snaps for exactly one player of that name in the game and neither box score lists him. Without snap
evidence he stays held. That DraftKings has action from one snap is an assumption (rule text not in the repo).
"""
import csv
import io
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sportsedge.validation import espn_final_evidence as E, paper_ledger as L   # noqa: E402

STATS = {  # frozen-runner market name -> (nflverse columns, ESPN stat keys); value = sum
    "Pass Yds": (("passing_yards",), ("PASS_YDS",)),
    "Pass TDs": (("passing_tds",), ("PASS_TDS",)),
    "Rush Yds": (("rushing_yards",), ("RUSH_YDS",)),
    "Rec Yds": (("receiving_yards",), ("REC_YDS",)),
    "Receptions": (("receptions",), ("RECEPTIONS",)),
    "Rush+Rec Yds": (("rushing_yards", "receiving_yards"), ("RUSH_YDS", "REC_YDS")),
}
SEL = re.compile(r"^(.+) (\d+(?:\.5)?)\+ (.+)$")
# Posted US prop lines are non-negative whole or half points. A leading '+' is
# the only optional sign; quarter points are Asian splits, not a single side.
_PROP_LINE = re.compile(r"^\+?(?:0|[1-9][0-9]{0,5})(?:\.0+|\.50*)?$")


def _prop_line(raw):
    """Return a non-negative half-point line, or raise ValueError.

    Bools are not numbers here: float(True) is 1.0 and would settle a real
    stat as OVER. A negative line is a sign error (Over -0.5 is not a posted
    yardage total). A quarter-point line must not collapse into one OVER/UNDER.
    """
    if isinstance(raw, bool):
        raise ValueError("bool line")
    if isinstance(raw, int):
        text = str(raw)
    elif isinstance(raw, float):
        if not math.isfinite(raw) or raw < 0:
            raise ValueError("non finite or negative line")
        doubled = raw * 2
        if doubled != int(doubled):
            raise ValueError("line not half-point")
        if raw == int(raw):
            text = str(int(raw))
        else:
            text = format(int(doubled) / 2, "f").rstrip("0").rstrip(".")
    elif isinstance(raw, str):
        text = raw.strip()
    else:
        raise ValueError("bad line type")
    if not _PROP_LINE.fullmatch(text):
        raise ValueError("bad line text")
    line = float(text)
    if not math.isfinite(line) or line < 0 or (line * 2) != int(line * 2):
        raise ValueError("bad line value")
    return line


def _espn_players(raw, game, captured):
    """{displayName: [stats dict, ...]} for the two teams of a confirmed final; raises E.Reject."""
    rep = E.inspect(raw, event_id=game["event_id"], sport="NFL", home_espn_id=game["home_id"],
                    away_espn_id=game["away_id"], captured_utc=captured, kickoff_utc=game["kickoff_utc"])
    stats = rep["candidate"]["player_stats"]
    names = {}
    for group in json.loads(raw).get("boxscore", {}).get("players", []):
        for cat in group.get("statistics", []):
            for a in cat.get("athletes", []):
                pid, name = str(a["athlete"].get("id", "")), a["athlete"].get("displayName")
                if name and pid in rep["candidate"]["roster_ids"]:
                    names.setdefault(name, set()).add(pid)
    return {n: [stats.get(p, {}) for p in sorted(ids)] for n, ids in names.items()}


def _box(espn, espn_cache, g):
    """ESPN players of one confirmed final (cached), or the hold reason as a string."""
    eid = g["event_id"]
    if eid not in espn_cache:
        if eid not in espn:
            espn_cache[eid] = "ESPN_SUMMARY_MISSING"
        else:
            try:
                espn_cache[eid] = _espn_players(espn[eid][0], g, espn[eid][1])
            except E.Reject as exc:
                espn_cache[eid] = "ESPN_FINAL_REJECTED:" + str(exc)
    return espn_cache[eid]


def _plain(name):
    n = re.sub(r"[.'\u2019]", "", str(name).lower()).replace("-", " ")
    return " ".join(re.sub(r"\s+(jr|sr|ii|iii|iv|v)$", "", n.strip()).split())


def _snap_table(raw):
    """{(game_id, plain name): [offensive snaps, ...]} from nflverse snap_counts bytes; {} when not supplied."""
    out = {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))) if raw else ():
        try:
            n = float(r.get("offense_snaps") or 0)
        except ValueError:
            n = 0.0
        out.setdefault((r.get("game_id"), _plain(r.get("player"))), []).append(n)
    return out


def _played_without_a_stat(snaps, g, table, players, name):
    """True only when one player of this name has offensive snaps and neither box score lists the name."""
    hit = snaps.get((g["nflverse_game_id"], _plain(name)), [])
    listed = any(t.get("game_id") == g["nflverse_game_id"] and _plain(t.get("player_display_name")) == _plain(name)
                 for t in table) or any(_plain(n) == _plain(name) for n in players)
    return len(hit) == 1 and hit[0] > 0 and not listed


def _stat_lookup(table, games, nflverse_captured, espn, espn_cache, game_key, name, nv_cols, espn_keys, snaps=None):
    """(value, None) when nflverse and ESPN agree on the summed stat; (None, hold reason) otherwise.
    nv_cols entries are tuples of accepted column names (first present wins)."""
    g = games.get(game_key)
    if g is None:
        return None, "GAME_NOT_IN_PLAN"
    if not L.time_utc(nflverse_captured) > L.time_utc(g["kickoff_utc"]):
        return None, "NFLVERSE_CAPTURED_BEFORE_KICKOFF"
    hits = [t for t in table if t.get("game_id") == g["nflverse_game_id"] and t.get("player_display_name") == name]
    if not hits:
        if snaps:
            players = _box(espn, espn_cache, g)
            if not isinstance(players, str) and _played_without_a_stat(snaps, g, table, players, name):
                return 0, None
        return None, "PLAYER_NOT_IN_NFLVERSE"
    if len(hits) > 1:
        return None, "PLAYER_NAME_AMBIGUOUS"
    try:
        nv = 0
        for alts in nv_cols:
            col = next(c for c in alts if c in hits[0] and hits[0][c] not in (None, ""))
            # Weekly count/yardage fields are integral. Parse the original CSV
            # text instead of rounding through binary float (which could turn a
            # corrupt fractional observation into an apparent ESPN agreement).
            raw = hits[0][col].strip()
            if not re.fullmatch(r"[+-]?[0-9]+(?:\.0+)?", raw):
                raise ValueError("nonintegral nflverse stat")
            nv += int(raw.split(".", 1)[0])
    except (StopIteration, TypeError, ValueError, OverflowError):
        return None, "NFLVERSE_STAT_MISSING"
    players = _box(espn, espn_cache, g)
    if isinstance(players, str):
        return None, players
    recs = players.get(name)
    if not recs:
        return None, "PLAYER_NOT_IN_ESPN_BOX"
    if len(recs) > 1:
        return None, "PLAYER_NAME_AMBIGUOUS"
    es = sum(recs[0].get(key, 0) for key in espn_keys)
    if es != nv:
        return None, "SECOND_SOURCE_STAT_MISMATCH"
    return nv, None


def grade(rows, games, nflverse_raw, nflverse_captured, espn, snaps=None):
    """rows: runit prop rows; games: {'AWAY@HOME': {event_id, home_id, away_id, kickoff_utc, nflverse_game_id}};
    espn: {event_id: (summary bytes, captured_utc)}; snaps: optional nflverse snap_counts bytes. Returns one status per row: W, L or a hold reason."""
    table = list(csv.DictReader(io.StringIO(nflverse_raw.decode("utf-8-sig"))))
    espn_cache, out, snap = {}, [], _snap_table(snaps)
    for r in rows:
        m = SEL.match(r.get("selection", ""))
        if not m or m.group(3) != r.get("market") or r.get("market") not in STATS:
            out.append("SELECTION_UNPARSEABLE"); continue
        name, k = m.group(1), float(m.group(2))
        nv_cols, espn_keys = STATS[r["market"]]
        val, hold = _stat_lookup(table, games, nflverse_captured, espn, espn_cache, r.get("game"), name,
                                 tuple((c,) for c in nv_cols), espn_keys, snap)
        out.append(hold if hold else ("W" if val >= k else "L"))
    return out


# Two-sided rows (P2S-1 capture / U1 forward test): market name -> U1 market key -> stat sources.
_U1 = Path(__file__).resolve().parents[2] / "research" / "nfl_usage_props"
_INT = ("passing_interceptions", "interceptions")
TWO_SIDED_STATS = {  # U1 market -> (nflverse column alternatives per summand, ESPN keys)
    "pass_yds": ((("passing_yards",),), ("PASS_YDS",)),
    "pass_tds": ((("passing_tds",),), ("PASS_TDS",)),
    "pass_att": ((("attempts",),), ("PASS_ATT",)),
    "pass_cmp": ((("completions",),), ("COMPLETIONS",)),
    "pass_int": ((_INT,), ("INTERCEPTIONS",)),
    "rush_yds": ((("rushing_yards",),), ("RUSH_YDS",)),
    "rush_att": ((("carries",),), ("RUSH_ATT",)),
    "rush_tds": ((("rushing_tds",),), ("RUSH_TDS",)),
    "rec_yds": ((("receiving_yards",),), ("REC_YDS",)),
    "receptions": ((("receptions",),), ("RECEPTIONS",)),
    "rec_tds": ((("receiving_tds",),), ("REC_TDS",)),
    "rush_rec_yds": ((("rushing_yards",), ("receiving_yards",)), ("RUSH_YDS", "REC_YDS")),
    "pass_rush_yds": ((("passing_yards",), ("rushing_yards",)), ("PASS_YDS", "RUSH_YDS")),
}
# anytime/2+ TD settle on any TD the player scores (returns, fumble recoveries); longest plays need pbp.
NO_GRADER = ("anytime_td", "td_2plus", "longest_rush", "longest_reception")


def _u1_market(name):
    if str(_U1) not in sys.path:
        sys.path.insert(0, str(_U1))
    import usage_props   # noqa: E402  (stdlib-only U1 module; its alias table is the shared vocabulary)
    return usage_props.market_of(name)


def grade_two_sided(rows, games, nflverse_raw, nflverse_captured, espn, snaps=None):
    """rows: {player, game ('AWAY@HOME'), market (P2S-1/U1 name), line}. Returns per row OVER, UNDER, PUSH
    (stat exactly equal to an integer line) or a hold reason. Same two-source rule as grade()."""
    table = list(csv.DictReader(io.StringIO(nflverse_raw.decode("utf-8-sig"))))
    espn_cache, out, snap = {}, [], _snap_table(snaps)
    for r in rows:
        mk = _u1_market(str(r.get("market", "")))
        if mk in NO_GRADER:
            out.append("NO_GRADER:" + mk); continue
        if mk not in TWO_SIDED_STATS:
            out.append("UNKNOWN_MARKET"); continue
        try:
            line = _prop_line(r.get("line"))
        except (TypeError, ValueError, OverflowError):
            out.append("BAD_LINE"); continue
        nv_cols, espn_keys = TWO_SIDED_STATS[mk]
        val, hold = _stat_lookup(table, games, nflverse_captured, espn, espn_cache, r.get("game"),
                                 r.get("player"), nv_cols, espn_keys, snap)
        if hold:
            out.append(hold)
        else:
            out.append("PUSH" if val == line else ("OVER" if val > line else "UNDER"))
    return out
