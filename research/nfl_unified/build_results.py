"""One week of nflverse files -> a results file for sportsedge/validation/forecast_grade.py. PAPER / 0u.

    python -m research.nfl_unified.build_results --data NFLVERSE_DIR --season 2026 --week 17 --log LOG --out nflverse.json

Origin is NFLVERSE: weekly stats, snap counts, play-by-play and schedule are one publisher's numbers and count
once, so on their own they leave every row HELD until a second origin agrees. The log is read only for the event
ids, team spellings and player ids it used; no line, price or probability is looked at.

Zeros: a man who took a snap and is absent from the weekly stats has zero of everything, as the feed lists every
player with a stat. A rostered man with no snap did not play. Missing or lateral-spoiled numbers stay missing.
"""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from sportsedge.grading import extra_markets as X
from sportsedge.grading import settlement as S
from sportsedge.validation import forecast_log as L

from . import adapter as A
from . import score_dk as SD
from . import truth as T
from .build_inputs import iso, name_table

PBP = ["game_id", "play_id", "order_sequence", "season_type", "week", "home_score", "away_score", "total_home_score", "total_away_score", "qtr",
       "touchdown", "td_player_id", "complete_pass", "rush_attempt", "receiver_player_id", "passer_player_id", "rusher_player_id",
       "yards_gained", "two_point_attempt", "lateral_reception", "lateral_rush"]
ZERO = ("passing_yards", "passing_tds", "attempts", "completions", "rushing_yards", "carries", "receiving_yards", "receptions", "rushing_tds",
        "receiving_tds", "special_teams_tds", "fumble_recovery_tds", "def_tds", "passing_interceptions", "fg_made", "xp_made", "def_sacks",
        "targets", "def_interceptions", "tackles_combined")
LONGEST = {"longest_reception": "receptions", "longest_rush": "carries", "longest_completion": "completions"}


def _plain(rows):
    """DataFrame -> dicts of plain Python values, blank instead of NaN."""
    return [{k: None if v is None or v != v else v.item() if hasattr(v, "item") else v for k, v in r.items()} for r in rows.to_dict("records")]


def box(stats, snaps, roster, pfr, plays, season, week, teams):
    """{gsis id: box record} for one game, and its touchdown order."""
    st = _plain(stats[stats.team.isin(teams)])
    out = S.nflverse_players(st, season, week)
    for pid, rec in X.nflverse_extras(st, season, week).items():
        out[pid] = {**out[pid], **rec}
    took = snaps[(snaps.offense_snaps + snaps.defense_snaps + snaps.st_snaps) > 0].pfr_player_id.map(pfr)
    clubs = roster[roster.team.isin(teams)].drop_duplicates("gsis_id")
    # no snap counts, one we cannot name, or a club with too few for a game: nobody is called absent
    if took.notna().all() and all((clubs.team[clubs.gsis_id.isin(took)] == t).sum() >= 11 for t in teams):
        for r in clubs.itertuples():
            if r.gsis_id not in out:
                played = r.gsis_id in set(took)
                out[r.gsis_id] = {"participated": played, "team": r.team, **({k: 0 for k in ZERO} if played else {})}
    order, best = X.nflverse_pbp_evidence(_plain(plays))
    for pid, rec in out.items():
        for k, count in LONGEST.items():
            v = best.get(pid, {}).get(k)
            if v is None and rec.get(count) == 0:
                v = 0
            if v is not None:
                rec[k] = v
    return out, order


def build(data, season, week, events, captured):
    """(results document, event ids left out). events: [{"event_id", "home", "away", "start_utc", "player_ids"}] as the log spells them."""
    data = Path(data)
    read = lambda name, **kw: pd.read_parquet(data / f"{name}_{season}.parquet", **kw)  # noqa: E731
    stats, snaps, rw = read("spw"), read("snaps"), read("rw", columns=["week", "team", "position", "gsis_id", "full_name", "football_name", "last_name"])
    stats, snaps = stats[(stats.week == week) & (stats.season_type == "REG")], snaps[(snaps.week == week) & (snaps.game_type == "REG")]
    names = name_table(rw, week)
    pbp = read("pbp", columns=PBP)
    pbp = pbp[(pbp.week == week) & (pbp.season_type == "REG")]
    pl = pd.read_parquet(data / "players.parquet", columns=["gsis_id", "pfr_id"]).dropna().drop_duplicates("pfr_id").set_index("pfr_id").gsis_id
    sch = pd.read_csv(data / "games.csv", dtype=str, keep_default_na=False)
    sch = sch[(sch.season == str(season)) & (sch.week == str(week)) & (sch.game_type == "REG")]
    out, left = [], []
    for e in events:
        home, away = A.code(e["home"]), A.code(e["away"])
        g = sch[(sch.home_team == home) & (sch.away_team == away)]
        p = pbp[pbp.game_id == g.game_id.iat[0]].sort_values("play_id", kind="stable") if len(g) == 1 else pbp[:0]
        # A club with no weekly stats yet would turn into a team of zeros below.
        if len(g) != 1 or not g.home_score.iat[0] or p.empty or not {home, away} <= set(stats.team):
            left.append(e["event_id"])
            continue
        r, gid = next(g.itertuples()), g.game_id.iat[0]
        players, order = box(stats, snaps[snaps.game_id == gid], names, pl, p, season, week, (home, away))
        if not order["td_order_complete"]:                         # the play-by-play stops short of the final score
            left.append(e["event_id"])
            continue
        board = {}                                                 # gsis id -> the ids the log uses for him
        for pid in sorted(e["player_ids"]):
            t, _, key = str(pid).partition(":")
            hit = names[(names.team == t) & (names.key == key)].gsis_id.unique()
            if len(hit) == 1 and t in (home, away):
                board.setdefault(hit[0], []).append(pid)
        q = T.quarter_points(p)
        per = {s: [int(q[s].loc[gid, k]) for k in range(1, 5)] + ([int(q[s].loc[gid, 5])] if p.qtr.max() > 4 else []) for s in ("HOME", "AWAY")}
        out.append({"sport": "NFL", "event_id": e["event_id"], "home_team": e["home"], "away_team": e["away"], "start_utc": iso(SD.kickoff(r)),
                    "status": "final", "home_score": int(r.home_score), "away_score": int(r.away_score),
                    "home_periods": per["HOME"], "away_periods": per["AWAY"], "td_order_complete": order["td_order_complete"],
                    "td_order": [board.get(i, [i])[0] for i in order["td_order"]],
                    # A man the board spells two ways is under both ids. The order of touchdowns can name only one of
                    # them, so if he scored, settlement refuses first-touchdown rows for that game.
                    "players": {k: v for i, v in players.items() for k in board.get(i, [i])}})
    doc = {"schema": "sportsedge-results-v1", "name": "nflverse weekly stats, snap counts, play-by-play and schedule", "origin": "NFLVERSE",
           "captured_utc": iso(captured), "events": out}
    return doc, left


def logged_events(path):
    """Every NFL event in a forecast log, with the player ids used for it."""
    ev = {}
    for _, d in L.read(path):
        if d.get("kind") == "FORECAST" and d["sport"] == "NFL":
            # The start is not part of the key: a game logged at two start times is still one result, and two of
            # them under one id would hold every row as ambiguous. The grader checks the start itself.
            e = ev.setdefault((d["event_id"], d["home"], d["away"]), {**{k: d[k] for k in ("event_id", "home", "away", "start_utc")}, "player_ids": set()})
            if d["player_id"]:
                e["player_ids"].add(d["player_id"])
    return [ev[k] for k in sorted(ev)]


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("data", "log", "out"):
        a.add_argument("--" + k, required=True)
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--captured-utc", default="", help="when the files were downloaded; the stats file's own time if left out")
    a = a.parse_args()
    t = datetime.fromisoformat(a.captured_utc.replace("Z", "+00:00")) if a.captured_utc else \
        datetime.fromtimestamp((Path(a.data) / f"spw_{a.season}.parquet").stat().st_mtime, timezone.utc)
    doc, left = build(a.data, a.season, a.week, logged_events(a.log), t)
    Path(a.out).write_text(json.dumps(doc, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"events": len(doc["events"]), "not_final_incomplete_or_not_in_week": left}))


if __name__ == "__main__":
    main()
