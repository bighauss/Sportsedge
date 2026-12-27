"""SportsDataverse scores and player boxes -> the results file forecast_grade.py reads. PAPER / 0u, no network.

python cbb_results.py --raw DIR --log LOG --out FILE --season 2027 --captured-utc 2026-12-26T02:15:00Z

One event per forecast event in LOG, matched on both teams and the date, under the board's own team names and
listing order. The numbers are ESPN's, so the origin is ESPN: one source. A second one with another origin is
needed before anything settles. Players are keyed by athlete id and by the name key the adapter logs.

Left out, so the row is held: a final score the schedule and the team box disagree on, half scores that do not
add up to it, and all players of a team whose points do not. A listed player without minutes did not play.
A box that shows 0 minutes and no stat leaves it open whether he did.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.cbb_possession_sim.adapter import find_game, iso, name_id, utc  # noqa: E402
from research.cbb_possession_sim.cbb_refresh import schedule_table  # noqa: E402
from sportsedge.data.entities import college_teams  # noqa: E402
from sportsedge.sim.draws import NoModel  # noqa: E402
from sportsedge.validation import forecast_log as L  # noqa: E402
from sportsedge.validation.forecast_grade import SCHEMA  # noqa: E402

STATUS = {"STATUS_FINAL": "final", "STATUS_CANCELED": "canceled", "STATUS_POSTPONED": "postponed", "STATUS_FORFEIT": "forfeit"}
STATS = {"points": "points", "rebounds": "rebounds", "assists": "assists", "threes": "three_point_field_goals_made",
         "steals": "steals", "blocks": "blocks", "turnovers": "turnovers"}


def halves(text, total):
    """[1H, 2H, overtimes...] when they add up to the final score, else None."""
    v = [float(x) for x in re.findall(r"'value': (-?[\d.]+)", str(text))]
    return [int(x) for x in v] if len(v) >= 2 and sum(v) == total and all(x == int(x) for x in v) else None


def player_box(b, points):
    """{athlete id: (name, record)} of one team in one game, empty unless its points add up to the score."""
    if not len(b) or b.points.fillna(0).sum() != points or b.athlete_id.duplicated().any():
        return {}
    out = {}
    for r in b.to_dict("records"):
        rec = {k: None if pd.isna(r[c]) else int(r[c]) for k, c in STATS.items()}
        rec["participated"] = False if pd.isna(r["minutes"]) and not any(rec.values()) else True if r["minutes"] > 0 or any(rec.values()) else None
        out[str(int(r["athlete_id"]))] = (r["athlete_display_name"], {**rec, "team": str(int(r["team_id"]))})
    return out


def build(raw, season, events, captured_utc):
    """events: dicts with event_id, home, away, start_utc. -> (results document, {event id: why it is missing})."""
    raw, out, missing = Path(raw), [], {}
    s = pd.read_parquet(raw / f"mbb_schedule_{season}.parquet")
    table, by = schedule_table(s.assign(status_type_name="")), s.set_index("game_id")
    teams = college_teams("CBB", table.to_dict("records"))
    box, line = (pd.read_parquet(raw / f"{k}_box_{season}.parquet") for k in ("player", "team"))
    for e in events:
        try:
            g = find_game(teams, table, e["home"], e["away"], utc(e["start_utc"]))
        except NoModel as x:
            missing[e["event_id"]] = str(x)
            continue
        r, gid = by.loc[g["game_id"]], g["game_id"]
        doc = {"sport": "CBB", "event_id": e["event_id"], "home_team": e["home"], "away_team": e["away"],
               "start_utc": iso(utc(r.start_date)), "status": STATUS.get(r.status_type_name, "not_final"), "players": {}}
        names = {}
        for side in ("home", "away") if doc["status"] == "final" else ():
            tid = int(g[side + "_id"])
            src = "home" if int(r.home_id) == tid else "away"          # a neutral-floor board may list them the other way
            pts = int(r[src + "_score"])
            t = line[(line.game_id == gid) & (line.team_id == tid)].team_score
            if len(t) != 1 or int(t.iloc[0]) != pts:
                continue
            doc[side + "_score"] = pts
            h = halves(r[src + "_linescores"], pts)
            if h:
                doc[side + "_periods"] = h
            for pid, (name, rec) in player_box(box[(box.game_id == gid) & (box.team_id == tid)], pts).items():
                doc["players"][pid] = rec
                names.setdefault(name_id(name), []).append(rec)
        doc["players"].update({k: v[0] for k, v in names.items() if len(v) == 1})
        out.append(doc)
    ids = [e["event_id"] for e in out]
    for e in [e for e in out if ids.count(e["event_id"]) > 1]:           # one id under two spellings: matched by team names instead
        del e["event_id"]
    return {"schema": SCHEMA, "name": "SportsDataverse MBB schedule, team and player boxes (CC BY 4.0, ESPN-derived)", "origin": "ESPN",
            "captured_utc": iso(utc(captured_utc)), "events": out}, missing


def log_events(rows):
    """The distinct CBB events among a log's rows (forecast_log.read), one per spelling of the teams."""
    out = {}
    for _, d in rows:
        if d.get("kind") == "FORECAST" and d["sport"] == "CBB":
            out[d["event_id"], d["home"], d["away"]] = d["start_utc"]
    return [dict(zip(("event_id", "home", "away", "start_utc"), (*k, v))) for k, v in sorted(out.items())]


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("raw", "log", "out"):
        a.add_argument("--" + k, required=True, type=Path)
    a.add_argument("--season", required=True, type=int)
    a.add_argument("--captured-utc", required=True, help="when the files in --raw were downloaded")
    a = a.parse_args()
    doc, missing = build(a.raw, a.season, log_events(L.read(a.log)), a.captured_utc)
    a.out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")
    print(json.dumps({"events": len(doc["events"]), "missing": missing}))
