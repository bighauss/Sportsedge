"""Files for one finished day, from the SportsDataverse MLB season files already on disk. PAPER / 0u, research only.

    python -m research.mlb_pa_sim.day_files results --data DIR --date 2026-09-20 --captured-utc T --out results.json
    python -m research.mlb_pa_sim.day_files replay  --data DIR --date 2026-09-20 --out INPUTS/games.json

results: the format of sportsedge/validation/forecast_grade.py. Origin is MLB_STATSAPI: SportsDataverse copies MLB's
own feed, so this file and any other copy of that feed count as one source and leave every row HELD until a second
origin agrees. --captured-utc is when the season files were downloaded.
replay: an adapter games.json holding the lineups that were actually used. Hindsight; marked REPLAY_REALISED.

Players are keyed by MLBAM id, and also by adapter.name_key when only one player of the game has that name. Names are
known for players who came to bat (the feed has no pitcher names); pass --games to take the names of an inputs file.
Batters are listed only when they came to bat; anyone else stays ungraded rather than void. Stolen bases are not filled.
"""
from __future__ import annotations

import argparse
import json
import os

import pandas as pd

from . import baselines, forecast, frame
from .adapter import REPLAY, SCHEMA as GAMES_SCHEMA, name_key

ORIGIN = "MLB_STATSAPI"
BAT = {"HITS": "hits", "TOTAL_BASES": "total_bases", "HOME_RUNS": "home_runs", "RBI": "rbi", "RUNS": "runs", "WALKS": "walks"}
STATUS = {"Final": "final", "Completed Early": "shortened", "Cancelled": "cancelled", "Postponed": "postponed"}


def names(data, season, games):
    """{(game, player id): 'First Last'} of everyone who came to bat."""
    st = pd.read_parquet(os.path.join(data, f"mlb_statcast_{season}.parquet"), columns=["game_pk", "batter", "player_name"],
                         filters=[("game_pk", "in", [int(g) for g in games])]).dropna().drop_duplicates()
    return {(int(g), int(b)): " ".join(reversed(n.split(", ", 1))) for g, b, n in st.itertuples(index=False)}


def innings(pa):
    """[[away, home], ...] of one game from the running score; None for a half that was not played."""
    out, before = [], {True: 0, False: 0}
    after = {(i, t): (a if t else h) for i, t, a, h in zip(pa.inning, pa.top, pa.away_post, pa.home_post)}
    for i in range(1, int(pa.inning.max()) + 1):
        pair = []
        for top in (True, False):
            now = after.get((i, top))
            pair.append(None if now is None else int(now - before[top]))
            before[top] = before[top] if now is None else now
        out.append(pair)
    return out


def players(fr, pk, named):
    """{player id and unique name key: box record} of one game."""
    x = lambda d: d[d.game_pk == pk]
    pa = x(fr.pa)
    sub = type(fr)(pa=pa, scored=x(fr.scored), er=x(fr.er))
    bats, starters = baselines.player_lines(sub)
    team = lambda top: "away" if top else "home"
    out = {}
    for r in bats.to_dict("records"):
        out[str(r["batter"])] = {"participated": True, "side": team(r["top"]), "started": _first(pa, r),
                                 **{v: int(r[k]) for k, v in BAT.items()}}
    for r in starters.to_dict("records"):
        out.setdefault(str(r["pitcher"]), {"participated": True, "side": team(not r["top"])}).update(
            started=True, **{k.lower(): int(r[k]) for k in ("PITCHER_K", "PITCHER_OUTS", "PITCHER_HITS", "PITCHER_ER", "PITCHER_BB")})
    for p in set(pa.pitcher) - set(starters.pitcher):
        out.setdefault(str(int(p)), {"participated": True, "started": False})
    by_name = {}
    for pid in out:
        if (pk, int(pid)) in named:
            by_name.setdefault(name_key(named[pk, int(pid)]), []).append(pid)
    out.update({k: out[v[0]] for k, v in by_name.items() if len(v) == 1})
    return out


def _first(pa, r):
    """True when the batter took his slot's first plate appearance."""
    side = pa[(pa.top == r["top"]) & (pa.cls != frame.NO_PA)]
    return r["batter"] in set(side.batter[side.team_pa < 9])


def results(data, date, captured_utc, extra_names=None):
    season = int(date[:4])
    fr = frame.load(data, [season])
    sched = pd.read_parquet(os.path.join(data, f"mlb_schedule_{season}.parquet"))
    sched = sched[(sched.game_date == date) & sched.game_type.isin(list("RFDLW"))].drop_duplicates("game_pk", keep="last")
    named = {**names(data, season, sched.game_pk), **(extra_names or {})}
    events = []
    for g in sched.sort_values(["game_datetime", "game_pk"]).itertuples(index=False):
        e = {"sport": "MLB", "game_pk": int(g.game_pk), "home_team": g.home_team_name, "away_team": g.away_team_name,
             "start_utc": g.game_datetime, "status": STATUS.get(g.detailed_state, "not_final"), "players": {}}
        pa = fr.pa[fr.pa.game_pk == g.game_pk]
        if e["status"] in ("final", "shortened"):
            if len(pa) == 0:
                raise SystemExit(f"BLOCKED:NO_PLAYS_FOR_FINAL_GAME:{g.game_pk}")
            inn = innings(pa)
            got = [sum(p[i] or 0 for p in inn) for i in (0, 1)]
            if got != [g.away_score, g.home_score]:
                raise SystemExit(f"BLOCKED:PLAYS_DISAGREE_WITH_SCHEDULE_SCORE:{g.game_pk}")
            e.update(innings=inn, away_score=got[0], home_score=got[1], players=players(fr, g.game_pk, named))
            for i, side in enumerate(("away", "home")):
                ids = [v for k, v in e["players"].items() if k.isdigit() and v.get("side") == side]
                if sum(v.get("runs", 0) for v in ids) > got[i]:
                    raise SystemExit(f"BLOCKED:PLAYER_RUNS_ABOVE_TEAM_RUNS:{g.game_pk}")
        events.append(e)
    return {"schema": "sportsedge-results-v1", "name": "SportsDataverse mlb_pbp, mlb_runners, mlb_schedules, mlb_statcast (CC BY 4.0)",
            "origin": ORIGIN, "captured_utc": captured_utc, "events": events}


def replay(data, date):
    season = int(date[:4])
    fr = frame.load(data, [season])
    games = fr.games[(fr.games.game_date == date) & (fr.games.game_type == "R")]
    pa = fr.pa[fr.pa.game_pk.isin(games.game_pk)]
    nine, named = forecast.starting_nine(pa), names(data, season, games.game_pk)
    first = pa.groupby(["game_pk", "top"])
    sp, cat = first.pitcher.first(), first.fielder_2.first()
    out = []
    for g in games.itertuples(index=False):
        pk = int(g.game_pk)
        person = lambda i: {"id": int(i), "name": named.get((pk, int(i)), "")}
        side = lambda top: {"lineup": [person(b) for b in nine[pk, top][0]], "starter": person(sp[pk, not top]),
                            "catcher_id": int(cat[pk, not top])}
        out.append({"game_pk": pk, "home_team_id": int(g.home_team_id), "away_team_id": int(g.away_team_id), "venue_id": int(g.venue_id),
                    "start_utc": g.game_datetime, "game_type": "R", "umpire_id": int(g.ump) or None, "lineup_basis": REPLAY,
                    "captured_utc": None, "away": side(True), "home": side(False)})
    return {"schema": GAMES_SCHEMA, "note": "REPLAY: lineups of played games, hindsight", "games": out}


def games_names(path):
    """Names given in an inputs games.json, for players the feed does not name."""
    return {(g["game_pk"], p["id"]): p["name"] for g in json.load(open(path))["games"] for s in ("away", "home")
            for p in [*g[s]["lineup"], g[s]["starter"]] if p.get("name")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("results", "replay"))
    for k in ("data", "date", "out"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--captured-utc")
    ap.add_argument("--games", help="inputs games.json whose player names are used too")
    a = ap.parse_args()
    if a.what == "results" and not a.captured_utc:
        ap.error("--captured-utc is required for results")
    doc = replay(a.data, a.date) if a.what == "replay" else results(a.data, a.date, a.captured_utc,
                                                                      games_names(a.games) if a.games else None)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, allow_nan=False)
    print(json.dumps({"file": a.out, "games": len(doc.get("events", doc.get("games")))}))


if __name__ == "__main__":
    main()
