"""SportsDataverse linescores and player boxes -> the results file forecast_grade.py reads. PAPER / 0u, no network.

python3 -m research.cfb_drive_sim.results RAW LOG OUT --season 2026 --captured-utc 2026-12-26T02:15:00Z

One event is written per forecast event in LOG, matched on both teams and the start time, under the board's
own team names and listing order. The numbers are ESPN's, so the origin is ESPN: this is one source, and a
second one with another origin is needed before anything settles.

Players are keyed by athlete id and by the name key the adapter logs. A number the box does not list for a
player stays missing. Touchdown fields are completed with zeros only when the team's points leave no room for
a touchdown the box does not name. First-touchdown order is not in these files, so that market stays ungraded.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from sportsedge.data.entities import person
from sportsedge.grading.settlement import TD_FIELDS
from sportsedge.sim import NoModel
from sportsedge.validation import forecast_log as L
from sportsedge.validation.forecast_grade import SCHEMA

from . import inputs as I
from .adapter import NAME

STATUS = {"STATUS_FINAL": "final", "STATUS_CANCELED": "canceled", "STATUS_POSTPONED": "postponed"}
FIELDS = {("passing", "passingYards"): "passing_yards", ("passing", "passingTouchdowns"): "passing_tds",
          ("passing", "interceptions"): "passing_interceptions", ("rushing", "rushingAttempts"): "carries",
          ("rushing", "rushingYards"): "rushing_yards", ("rushing", "rushingTouchdowns"): "rushing_tds",
          ("receiving", "receptions"): "receptions", ("receiving", "receivingYards"): "receiving_yards",
          ("receiving", "receivingTouchdowns"): "receiving_tds"}
RETURN_TDS = (("kickReturns", "kickReturnTouchdowns"), ("puntReturns", "puntReturnTouchdowns"))
DEF_TDS = (("defensive", "defensiveTouchdowns"), ("interceptions", "interceptionTouchdowns"))


def _int(x):
    x = pd.to_numeric(x, errors="coerce")
    return None if pd.isna(x) else int(x)


def team_box(b, points):
    """{athlete id: (name, record)} of one team in one game; b: its box rows, points: its final score."""
    out, cell = {}, {}
    for r in b.to_dict("records"):
        pid, cat = str(int(r["athlete_id"])), r["category"]
        if int(pid) <= 0:                                  # ESPN's "Team" row: kneels and spikes
            continue
        if (pid, cat) in cell:
            raise NoModel("DUPLICATE_PLAYER_ROW")
        cell[pid, cat] = r
        _, rec = out.setdefault(pid, (r["athlete_name"], {"team": str(int(r["team_id"])), "participated": True}))
        for (c, k), f in FIELDS.items():
            if c == cat and _int(r[k]) is not None:
                rec[f] = _int(r[k])
        if cat == "passing" and "/" in str(r["completions/passingAttempts"]):
            rec["completions"], rec["attempts"] = map(int, r["completions/passingAttempts"].split("/"))

    def td(pid, keys):
        return [_int(cell[pid, c][k]) or 0 for c, k in keys if (pid, c) in cell]
    extra = {p: {"special_teams_tds": sum(td(p, RETURN_TDS)), "def_tds": max(td(p, DEF_TDS), default=0)} for p in out}
    offence = sum(rec.get(k, 0) for _, rec in out.values() for k in ("rushing_tds", "receiving_tds"))
    thrown = sum(rec.get("passing_tds", 0) for _, rec in out.values()), sum(rec.get("receiving_tds", 0) for _, rec in out.values())
    kicks = [r for (_, c), r in cell.items() if c == "kicking"]
    made = [sum(int(str(r[k]).split("/")[0]) for r in kicks if "/" in str(r[k]))
            for k in ("fieldGoalsMade/fieldGoalAttempts", "extraPointsMade/extraPointAttempts")]
    left = points - 3 * made[0] - made[1] - 6 * (offence + sum(sum(e.values()) for e in extra.values()))
    if thrown[0] == thrown[1] and 0 <= left < 6:           # no unnamed touchdown can hide in the score
        for p, (_, rec) in out.items():
            rec.update({k: rec.get(k, 0) for k in TD_FIELDS}, **extra[p])
    return out


def build(raw, season, events, captured_utc):
    """events: dicts with event_id, home, away, start_utc. -> (results document, {event id: why it is missing})."""
    raw, out, missing = Path(raw), [], {}
    s = pd.read_parquet(raw / f"sched_{season}.parquet")
    s = s.assign(start=pd.to_datetime(s.start_date, utc=True, format="ISO8601"))
    ents, q, box = I.teams(s), pd.read_parquet(raw / f"ls_{season}.parquet"), pd.read_parquet(raw / f"pbox_{season}.parquet")
    for e in events:
        try:
            g, swapped = I.find_game(s.assign(status=s.status.where(~s.status.isin(I.DEAD), "")), ents, e)
            g = s.loc[g.name]
            doc = {"sport": "CFB", "event_id": e["event_id"], "home_team": e["home"], "away_team": e["away"],
                   "start_utc": g.start.isoformat(), "status": STATUS.get(g.status, "not_final"), "players": {}}
            if doc["status"] == "final":
                names = {}
                for side, src in zip(("home", "away"), ("away", "home") if swapped else ("home", "away")):
                    tid, pts = int(g[src + "_id"]), int(g[src + "_points"])
                    doc[side + "_score"] = pts
                    v = q[(q.game_id == g.game_id) & (q.team_id == tid)].sort_values("period")
                    v = [_int(x) for x in v.value] if v.period.tolist() == list(range(1, len(v) + 1)) and len(v) >= 4 else [None]
                    if None not in v and sum(v) == pts:
                        doc[side + "_periods"] = v
                    for pid, (name, rec) in team_box(box[(box.game_id == g.game_id) & (box.team_id == tid)], pts).items():
                        doc["players"][pid] = rec
                        names.setdefault(NAME + person(name), []).append(rec)
                doc["players"].update({k: v[0] for k, v in names.items() if len(v) == 1})
            out.append(doc)
        except NoModel as x:
            missing[e["event_id"]] = str(x)
    return {"schema": SCHEMA, "name": "SportsDataverse CFB linescores and player boxes (CC BY 4.0, ESPN-derived)", "origin": "ESPN",
            "captured_utc": I.utc(captured_utc).isoformat(), "events": out}, missing


def log_events(log):
    docs = [d for _, d in L.read(log) if d.get("kind") == "FORECAST" and d["sport"] == "CFB"]
    return [dict(zip(("event_id", "home", "away", "start_utc"), k)) for k in
            sorted({(d["event_id"], d["home"], d["away"], d["start_utc"]) for d in docs})]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for a in ("raw", "log", "out"):
        p.add_argument(a, type=Path)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--captured-utc", required=True, help="when RAW was downloaded")
    a = p.parse_args(argv)
    doc, missing = build(a.raw, a.season, log_events(a.log), a.captured_utc)
    a.out.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")
    print(json.dumps({"events": len(doc["events"]), "missing": missing}))


if __name__ == "__main__":
    main()
