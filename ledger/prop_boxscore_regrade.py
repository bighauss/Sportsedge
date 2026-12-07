"""Grade player props from real player box scores (nflverse stats_player).

#57 P0 grading: props must never be inferred from team totals. This module
settles a player prop only from that player's own stat row in the game the
prop was written on. PAPER / 0u / NON_COUNTED research grading.

Rules
- Line "N+" is an over at N - 0.5 (no push possible).
- A half-point line cannot push; an integer line pushes when stat == line.
- No stat row for the player in that game -> UNGRADED_NO_STAT_ROW. nflverse
  omits players with no recorded stats, so absence is NOT proof of a DNP and
  is never converted to a loss; the caller must confirm DNP/void from an
  official inactive list before treating it as VOID.
- VOID only via an explicit inactive list (load_inactives): each entry needs
  game_id, player_id, status INACTIVE/OUT, a source URL and a timezone-aware
  captured_at. A listed-inactive player who HAS a stat row is a source
  conflict and fails closed (INACTIVE_CONFLICT), never silently graded.
- The source file must match its pinned SHA-256, and the row's game_id must
  equal the prop's game_id (no cross-game fallback).
"""
import csv
import hashlib
import json
import sys

STAT_COLUMNS = {
    "pass_yds": "passing_yards",
    "rush_yds": "rushing_yards",
    "rec_yds": "receiving_yards",
    "receptions": "receptions",
}


class RegradeError(ValueError):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rows(path, expected_sha256):
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise RegradeError("SOURCE_SHA256_MISMATCH:" + actual)
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    index = {}
    for r in rows:
        key = (r["player_id"], r["game_id"])
        if key in index:
            raise RegradeError("DUPLICATE_PLAYER_GAME_ROW:%s/%s" % key)
        index[key] = r
    return index


def settle_value(value, side, line):
    if side not in ("over", "under"):
        raise RegradeError("BAD_SIDE")
    if value == line:
        return "PUSH"
    over_wins = value > line
    return "WIN" if over_wins == (side == "over") else "LOSS"


def research_pnl(outcome, american):
    if outcome == "WIN":
        return round(american / 100.0 if american > 0 else 100.0 / -american, 4)
    if outcome == "LOSS":
        return -1.0
    return 0.0


VOID_STATUSES = ("INACTIVE", "OUT")


def load_inactives(entries):
    """Validate an official inactive list; return {(player_id, game_id): entry}."""
    from datetime import datetime
    out = {}
    for e in entries:
        for k in ("game_id", "player_id", "status", "source", "captured_at"):
            if not str(e.get(k) or "").strip():
                raise RegradeError("INACTIVE_MISSING_FIELD:" + k)
        if e["status"] not in VOID_STATUSES:
            raise RegradeError("INACTIVE_BAD_STATUS:" + str(e["status"]))
        if not str(e["source"]).startswith("https://"):
            raise RegradeError("INACTIVE_SOURCE_NOT_URL")
        try:
            ts = datetime.fromisoformat(str(e["captured_at"]).replace("Z", "+00:00"))
        except ValueError:
            raise RegradeError("INACTIVE_BAD_TIMESTAMP")
        if ts.tzinfo is None:
            raise RegradeError("INACTIVE_NAIVE_TIMESTAMP")
        key = (e["player_id"], e["game_id"])
        if key in out:
            raise RegradeError("INACTIVE_DUPLICATE:%s/%s" % key)
        out[key] = dict(e)
    return out


def grade(prop, index, inactives=None):
    stat = prop["stat"]
    if stat not in STAT_COLUMNS:
        raise RegradeError("UNSUPPORTED_STAT:" + stat)
    row = index.get((prop["player_id"], prop["game_id"]))
    out = dict(prop)
    listed = (inactives or {}).get((prop["player_id"], prop["game_id"]))
    if listed is not None and row is not None:
        raise RegradeError("INACTIVE_CONFLICT:%s/%s" % (prop["player_id"], prop["game_id"]))
    if listed is not None:
        out.update(outcome="VOID", actual=None, research_pnl_units=0.0,
                   void_reason="OFFICIAL_INACTIVE", void_source=listed["source"],
                   void_captured_at=listed["captured_at"])
        return out
    if row is None:
        out.update(outcome="UNGRADED_NO_STAT_ROW", actual=None, research_pnl_units=0.0)
        return out
    raw = row[STAT_COLUMNS[stat]]
    try:
        value = float(raw)
    except ValueError:
        raise RegradeError("NON_NUMERIC_STAT:%s" % raw)
    outcome = settle_value(value, prop["side"], float(prop["line"]))
    out.update(outcome=outcome, actual=value,
               research_pnl_units=research_pnl(outcome, prop["american"]))
    return out


# The four 2026-11-15 NFL card props, previously graded "inferred" from team
# totals in ledger/grades_2026-11-15.md. Week 10 games LA@ARI and SEA@LV.
PROPS_20261115 = [
    {"label": "Beck 180+ pass yds", "player_id": "00-0041561", "player": "Carson Beck",
     "game_id": "2026_10_LA_ARI", "stat": "pass_yds", "side": "over", "line": 179.5, "american": 101},
    {"label": "Mendoza 190+ pass yds", "player_id": "00-0041562", "player": "Fernando Mendoza",
     "game_id": "2026_10_SEA_LV", "stat": "pass_yds", "side": "over", "line": 189.5, "american": 108},
    {"label": "Allgeier 36+ rush yds", "player_id": "00-0037263", "player": "Tyler Allgeier",
     "game_id": "2026_10_LA_ARI", "stat": "rush_yds", "side": "over", "line": 35.5, "american": -110},
    {"label": "McBride 60+ rec yds", "player_id": "00-0037744", "player": "Trey McBride",
     "game_id": "2026_10_LA_ARI", "stat": "rec_yds", "side": "over", "line": 59.5, "american": -103},
]


def main(argv):
    if len(argv) != 3:
        print("usage: prop_boxscore_regrade.py STATS_CSV EXPECTED_SHA256", file=sys.stderr)
        return 2
    index = load_rows(argv[1], argv[2])
    graded = [grade(p, index) for p in PROPS_20261115]
    print(json.dumps({"source_sha256": argv[2], "status": "PAPER_0U_NON_COUNTED",
                      "grades": graded}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
