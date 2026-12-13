"""Grade NFL player-prop rungs ("Name k+ Market") from two independent sources. PAPER / 0u.

A rung is graded only when the nflverse weekly player stats (captured after kickoff) and the ESPN game
summary box score (a confirmed final, via espn_final_evidence.inspect) give the same stat. Otherwise the
row is held with a named reason. A player missing from either source is held, never graded and never
VOID-ed by assumption (no-play cannot be told apart from a name mismatch). In the ESPN box a player who
appears in some category but not in the one asked for counts as 0 there.
"""
import csv
import io
import json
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
SEL = re.compile(r"^(.+) (\d+)\+ (.+)$")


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


def grade(rows, games, nflverse_raw, nflverse_captured, espn):
    """rows: runit prop rows; games: {'AWAY@HOME': {event_id, home_id, away_id, kickoff_utc, nflverse_game_id}};
    espn: {event_id: (summary bytes, captured_utc)}. Returns one status per row: W, L or a hold reason."""
    table = list(csv.DictReader(io.StringIO(nflverse_raw.decode("utf-8-sig"))))
    espn_cache, out = {}, []
    for r in rows:
        m = SEL.match(r.get("selection", ""))
        if not m or m.group(3) != r.get("market") or r.get("market") not in STATS:
            out.append("SELECTION_UNPARSEABLE"); continue
        name, k = m.group(1), int(m.group(2))
        g = games.get(r.get("game"))
        if g is None:
            out.append("GAME_NOT_IN_PLAN"); continue
        if not L.time_utc(nflverse_captured) > L.time_utc(g["kickoff_utc"]):
            out.append("NFLVERSE_CAPTURED_BEFORE_KICKOFF"); continue
        nv_cols, espn_keys = STATS[r["market"]]
        hits = [t for t in table if t.get("game_id") == g["nflverse_game_id"] and t.get("player_display_name") == name]
        if not hits:
            out.append("PLAYER_NOT_IN_NFLVERSE"); continue
        if len(hits) > 1:
            out.append("PLAYER_NAME_AMBIGUOUS"); continue
        try:
            nv = sum(int(float(hits[0][c])) for c in nv_cols)
        except (KeyError, TypeError, ValueError):
            out.append("NFLVERSE_STAT_MISSING"); continue
        eid = g["event_id"]
        if eid not in espn_cache:
            if eid not in espn:
                espn_cache[eid] = "ESPN_SUMMARY_MISSING"
            else:
                try:
                    espn_cache[eid] = _espn_players(espn[eid][0], g, espn[eid][1])
                except E.Reject as exc:
                    espn_cache[eid] = "ESPN_FINAL_REJECTED:" + str(exc)
        players = espn_cache[eid]
        if isinstance(players, str):
            out.append(players); continue
        recs = players.get(name)
        if not recs:
            out.append("PLAYER_NOT_IN_ESPN_BOX"); continue
        if len(recs) > 1:
            out.append("PLAYER_NAME_AMBIGUOUS"); continue
        es = sum(recs[0].get(key, 0) for key in espn_keys)
        if es != nv:
            out.append("SECOND_SOURCE_STAT_MISMATCH"); continue
        out.append("W" if nv >= k else "L")
    return out
