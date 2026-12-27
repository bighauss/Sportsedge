"""Board runner adapter for the plate-appearance simulator: a game not yet played. PAPER / 0u, research only.

`inputs` is a folder of files already on disk; nothing is downloaded and no price is read:
  state.npz    from state.py, cut off the day before the game;
  games.json   {"schema": "mlb-pa-sim-games-v1", "games": [{"game_pk", "home_team_id", "away_team_id", "venue_id",
               "start_utc", "game_type": "R", "umpire_id" (null = not announced, league average is used),
               "lineup_basis", "captured_utc", "away": SIDE, "home": SIDE}]}
  SIDE         {"lineup": [nine {"id", "name", "no_history"}], "starter": {...}, "catcher_id"}; ids are MLBAM ids.

lineup_basis POSTED: captured_utc is when the lineup was read; it must be before the first pitch and before now.
lineup_basis REPLAY_REALISED: the lineup comes from the played game. That is hindsight, so the draws carry
"+REPLAY" in model_version and can never be mixed with forecasts made from posted lineups.

A missing, stale or future-dated input is refused by name. A player the state has never seen is refused too,
unless his entry says "no_history": true; he is then a league-average player.
A name on the board reaches a player only when it matches exactly one of the listed starters.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np

from sportsedge.data.entities import norm, person
from sportsedge.sim.draws import NoModel
from sportsedge.sim.engines import Engine
from . import sim, state

SCHEMA = "mlb-pa-sim-games-v1"
START_SLACK = timedelta(minutes=90)
TWO_WORDS = ("redsox", "whitesox", "bluejays")
BATTER_STATS = sim.PLAYER_STATS
REPLAY = "REPLAY_REALISED"


def _no(why):
    raise NoModel("NO_MODEL:" + why)


def _utc(text, code):
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        t = None
    if t is None or t.tzinfo is None:
        _no(code)
    return t


def name_key(name):
    """Subject id a board name stands for until simulate() ties it to a listed starter."""
    return "name:" + person(name)


def resolve_player(row):
    return name_key(row["player"]) if row.get("player") else None


def team_id(name, teams):
    """The club a board name means: full name, nickname, or DraftKings' 'PIT Pirates'."""
    k = norm(name)
    hits = []
    for tid, full in teams.items():
        f = norm(full)
        nick = next((w for w in TWO_WORDS if f.endswith(w)), norm(full.split()[-1]))
        short = k[:-len(nick)] if k.endswith(nick) else None
        if k == f or short is not None and len(short) <= 3:
            hits.append(int(tid))
    return hits[0] if len(hits) == 1 else _no(f"TEAM_NOT_IDENTIFIED:{name}")


@lru_cache(maxsize=2)
def _state(path, _stamp):
    try:
        return state.load(path)
    except state.StateError as e:
        _no(str(e))


def load_state(folder):
    path = Path(folder) / "state.npz"
    if not path.is_file():
        _no("STATE_FILE_MISSING")
    st = path.stat()
    return _state(str(path), (st.st_mtime_ns, st.st_size))


def load_games(folder):
    path = Path(folder) / "games.json"
    if not path.is_file():
        _no("GAMES_FILE_MISSING")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        games = doc["games"]
        good = doc["schema"] == SCHEMA and isinstance(games, list) and all(isinstance(g, dict) for g in games)
    except (ValueError, KeyError, TypeError):
        good = False
    return games if good else _no("GAMES_FILE_UNREADABLE")


def find(event, games, teams):
    """The one inputs entry for a board event: same clubs, same side, start within 90 minutes."""
    home, away, start = team_id(event["home"], teams), team_id(event["away"], teams), _utc(event["start_utc"], "START_REQUIRED")
    pair = [g for g in games if {g.get("home_team_id"), g.get("away_team_id")} == {home, away}]
    near = [g for g in pair if abs(_utc(g.get("start_utc"), "INPUT_START_INVALID") - start) <= START_SLACK]
    if len(near) != 1:
        _no("GAME_AMBIGUOUS_IN_INPUTS" if near else "GAME_NOT_IN_INPUTS")
    if near[0]["home_team_id"] != home:
        _no("HOME_AWAY_REVERSED")
    return near[0]


def _int(x, code):
    return x if type(x) is int and x > 0 else _no(code)


def _side(g, side, known):
    """(nine ids, starter id, catcher id, listed players) of one club, or a refusal that names the gap."""
    s, S = g.get(side), side.upper()
    s = s if isinstance(s, dict) else {}
    order, sp = s.get("lineup"), s.get("starter")
    sp = sp if isinstance(sp, dict) else {}
    if not isinstance(order, list) or len(order) != 9 or not all(isinstance(p, dict) for p in order):
        _no(f"LINEUP_MISSING:{S}")
    ids = [_int(p.get("id"), f"LINEUP_ID_INVALID:{S}") for p in order]
    if len(set(ids)) != 9:
        _no(f"LINEUP_REPEATS_A_PLAYER:{S}")
    starter = _int(sp.get("id"), f"STARTER_MISSING:{S}")
    catcher = _int(s.get("catcher_id"), f"CATCHER_MISSING:{S}")
    if catcher not in ids:
        _no(f"CATCHER_NOT_IN_LINEUP:{S}")
    for p in [*order, sp]:
        if p["id"] not in known and p.get("no_history") is not True:
            _no(f"PLAYER_NOT_IN_STATE:{S}:{p['id']}")
    return ids, starter, catcher, [*order, sp]


def game_input(event, folder):
    """(GameInput with the game_pk as id, tables, model version, asof, listed players)."""
    W, tables, meta = load_state(folder)
    g = find(event, load_games(folder), meta["teams"])
    start, now = _utc(event["start_utc"], "START_REQUIRED"), _utc(event["now_utc"], "NOW_REQUIRED")
    if g.get("game_type") != "R":
        _no("ONLY_REGULAR_SEASON_GAMES_ARE_COVERED")
    day = state.day(start.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d"))
    gap = day - state.day(meta["through"])
    if gap != 1:
        _no(f"STATE_{'STALE' if gap > 1 else 'NOT_BEFORE_THE_GAME'}:THROUGH_{meta['through']}_GAME_{state.iso(day)}")
    asof = _utc(meta["asof_utc"], "STATE_TIME_INVALID")
    if asof > now:
        _no("STATE_FROM_THE_FUTURE")
    version, basis = sim.MODEL_VERSION, g.get("lineup_basis")
    if basis == REPLAY:
        version, asof = version + "+REPLAY", now
    elif basis == "POSTED":
        seen = _utc(g.get("captured_utc"), "LINEUP_CAPTURE_TIME_REQUIRED")
        if seen >= start or seen > now:
            _no("LINEUP_CAPTURED_AFTER_START" if seen >= start else "LINEUP_FROM_THE_FUTURE")
        if start - seen > timedelta(hours=24):
            _no("LINEUP_STALE")
        asof = max(asof, seen)
    else:
        _no("LINEUP_BASIS_REQUIRED")
    ump = 0 if g.get("umpire_id", 0) is None else _int(g.get("umpire_id"), "UMPIRE_ID_OR_NULL_REQUIRED")
    known = set(W.code["player"].vals.tolist())
    away, home = (_side(g, s, known) for s in ("away", "home"))
    if {*away[0], away[1]} & {*home[0], home[1]}:
        _no("PLAYER_ON_BOTH_TEAMS")
    last = W.U.team                                         # club of each pitcher's latest appearance
    if (last.get(away[1]), last.get(home[1])) == (g["home_team_id"], g["away_team_id"]):
        _no("STARTERS_SWAPPED")
    pk, venue = _int(g.get("game_pk"), "GAME_PK_REQUIRED"), _int(g.get("venue_id"), "VENUE_ID_REQUIRED")
    if venue not in W.code["park"].vals:
        _no(f"VENUE_NOT_IN_STATE:{venue}")
    row = SimpleNamespace(game_pk=pk, home_team_id=g["home_team_id"], away_team_id=g["away_team_id"], venue_id=venue,
                          ump=ump, game_type="R", season=meta["season"], double_header="N",
                          game_datetime=asof.isoformat().replace("+00:00", "Z"))
    if start.year != meta["season"]:
        _no("STATE_OF_ANOTHER_SEASON")
    flat = np.zeros(9, bool)
    out = W.slate(day, [row], {(pk, True): (away[0], flat), (pk, False): (home[0], flat)},
                  {(pk, True): home[1], (pk, False): away[1]}, {(pk, True): home[2], (pk, False): away[2]})
    return out[0][0], tables, version, away[3] + home[3]


def simulate(event, *, n, seed, inputs=None):
    if inputs is None:
        _no("INPUTS_FOLDER_REQUIRED")
    game, tables, version, listed = game_input(event, inputs)
    raw = sim.simulate([game], tables, n=n, seed=seed)
    d = sim.joint_draws(replace(game, event_id=event["event_id"]), raw, 0, tables)
    d.model_version = version
    ids = {}
    for p in listed:
        if p.get("name"):
            ids.setdefault(name_key(p["name"]), set()).add(str(p["id"]))
    for key in {name_key(x) for x in event.get("players") or ()}:
        if len(ids.get(key, ())) == 1:
            who = next(iter(ids[key]))
            for subject, stat, period in d.keys():
                if subject == who:
                    d.add(key, stat, d.col(who, stat, period), period)
    return d


ENGINE = Engine("mlb_pa", ("MLB",), simulate, resolve_player=resolve_player)
