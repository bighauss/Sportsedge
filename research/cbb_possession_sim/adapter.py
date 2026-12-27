"""Prices a game that has not been played: the engine tools/run_sim_board.py loads. PAPER / 0u, research lane.

Register with one line in sportsedge/sim/engines.py:
    "cbb_possession": "research.cbb_possession_sim.adapter:ENGINE",

`inputs` is a directory written by cbb_refresh.py. Nothing is downloaded here and no price or line is read.
A game's ratings and player rates use finished games on earlier dates only. asof_utc is two hours after the
last tip among them (about when it ended), or the newest active-player note if that is later.

active.csv (optional, in the same directory): game_date,team,player,status,asof_utc with status IN or OUT.
Players named on the board are taken as playing, as in board.py. Everyone else plays with the chance his
own recent games give. OUT wins over the board.

Refused (NoModel, by name): MISSING_INPUT, CHANGED_INPUT, FUTURE_DATED_INPUT, STALE_INPUT, INCOMPLETE_INPUT,
INVALID_INPUT, unknown or ambiguous teams, a game not in the schedule, a reversed home team.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

from sportsedge.data.entities import Unresolved, college_teams, person
from sportsedge.sim.draws import JointDraws, NoModel
from sportsedge.sim.engines import Engine

HERE = Path(__file__).resolve().parent
OWN = ("extract", "sim", "fit_constants", "matchup", "calibrate", "ratings", "players", "build", "score",
       "evaluate_game", "run_players", "dk", "board")               # imports before importers
SCHEMA = "cbb-possession-inputs-v1"
FILES = ("schedule.parquet", "games.parquet", "design.parquet", "players.parquet", "prior.json")
GAME, DAY_DONE = pd.Timedelta(hours=2), pd.Timedelta(hours=3)
ACTIVE = ["game_date", "team", "player", "status", "asof_utc"]
STATS = ("POINTS", "REBOUNDS", "ASSISTS", "3PM")


def _own_modules():
    """This folder's modules under private names. They import each other by bare name (sim, board, ...), and
    other engines have files with the same names, so sys.modules, sys.path and the environment are put back."""
    held = {n: sys.modules.pop(n) for n in OWN if n in sys.modules}
    path, threads, out = list(sys.path), os.environ.get("OPENBLAS_NUM_THREADS"), {}
    try:
        for n in OWN:
            spec = spec_from_file_location("_cbb_possession_sim_" + n, HERE / (n + ".py"))
            out[n] = sys.modules[spec.name] = sys.modules[n] = module_from_spec(spec)
            spec.loader.exec_module(out[n])
    finally:
        for n in OWN:
            sys.modules.pop(n, None)
        sys.modules.update(held)
        sys.path[:] = path
        if threads is None:
            os.environ.pop("OPENBLAS_NUM_THREADS", None)
    return SimpleNamespace(**out)


M = _own_modules()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def utc(x):
    t = pd.Timestamp(x)
    if t is pd.NaT or t.tzinfo is None:
        raise ValueError("NAIVE_OR_MISSING_TIME")
    return t.tz_convert("UTC")


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def eastern_day(t):
    return pd.Timestamp(t.tz_convert("America/New_York").date())


def name_id(name):
    return "name:" + person(name)


def find_game(entities, schedule, home, away, start, neutral=None):
    """The scheduled game of a board event, turned round if a neutral-floor game is listed the other way."""
    try:
        h, a = (int(entities.resolve("team", x).split(":")[-1]) for x in (home, away))
    except Unresolved as e:
        raise NoModel("TEAM_" + str(e)) from None
    day = eastern_day(start)
    s = schedule[(schedule.date == day) & (((schedule.home_id == h) & (schedule.away_id == a)) |
                                           ((schedule.home_id == a) & (schedule.away_id == h)))]
    if len(s) == 1:
        g = s.iloc[0].to_dict()
    elif len(s) or neutral is None:
        raise NoModel("GAME_AMBIGUOUS_IN_SCHEDULE" if len(s) else "GAME_NOT_IN_SCHEDULE")
    else:                                              # the caller states the site of an unlisted game
        pool = {int(t): int(p) for side in ("home", "away") for t, p in zip(schedule[side + "_id"], schedule[side])}
        g = {"game_id": 0, "date": day, "neutral": bool(neutral), "home_id": h, "away_id": a, "home": pool[h], "away": pool[a]}
    if int(g["home_id"]) != h:
        if not g["neutral"]:
            raise NoModel("HOME_AWAY_REVERSED")
        for k in ("", "_id"):
            g["home" + k], g["away" + k] = g["away" + k], g["home" + k]
    return g


class Inputs:
    """One checked input directory."""

    def __init__(self, folder):
        raw = {}
        for n in ("manifest.json", *FILES):
            if not (folder / n).is_file():
                raise NoModel("MISSING_INPUT:" + n)
            raw[n] = (folder / n).read_bytes()
        man = json.loads(raw["manifest.json"])
        if man.get("schema") != SCHEMA:
            raise NoModel("INVALID_INPUT:manifest.json")
        for n in FILES:
            if sha(raw[n]) != man["files"].get(n):
                raise NoModel("CHANGED_INPUT:" + n)
        self.season = int(man["season"])
        self.schedule, self.games, self.design, self.players = (pd.read_parquet(folder / n) for n in FILES[:4])
        self.start = {k: {"level": s["level"], "edge": s["edge"], **{x: {int(t): v for t, v in s[x].items()} for x in ("off", "def")}}
                      for k, s in json.loads(raw["prior.json"])["states"].items()}
        if set(self.start) != set(M.build.RIDGE):
            raise NoModel("INVALID_INPUT:prior.json")
        self.tips = pd.to_datetime(self.games.tip_utc, utc=True)
        self.entities = college_teams("CBB", self.schedule.to_dict("records"))
        self.params, self.par = (json.loads((HERE / n).read_text()) for n in ("params.json", "players_params.json"))
        self.frozen = sha((HERE / "params.json").read_bytes() + (HERE / "players_params.json").read_bytes())
        self.active = self._active(folder / "active.csv")
        self._states = {}

    def _active(self, path):
        if not path.exists():
            return pd.DataFrame(columns=ACTIVE)
        a = pd.read_csv(path, dtype=str, keep_default_na=False)
        try:
            if not set(ACTIVE) <= set(a) or not a.status.isin(["IN", "OUT"]).all():
                raise ValueError
            a["noted"], a["date"] = [utc(x) for x in a.asof_utc], pd.to_datetime(a.game_date, format="%Y-%m-%d")
            a["team_id"] = [int(self.entities.resolve("team", x).split(":")[-1]) for x in a.team]
        except ValueError:
            raise NoModel("INVALID_INPUT:active.csv") from None
        return a

    def check(self, day, now):
        """Refuse results from after the clock, and results that stop before the last finished day."""
        if len(self.tips) and self.tips.max() + GAME > now:
            raise NoModel("FUTURE_DATED_INPUT:games.parquet")
        if len(self.active) and self.active.noted.max() > now:
            raise NoModel("FUTURE_DATED_INPUT:active.csv")
        used = self.games.date < day
        if not used.any():
            raise NoModel("MISSING_INPUT:games.parquet:NO_FINISHED_GAME_THIS_SEASON")
        s = self.schedule[self.schedule.date < day]
        done = (pd.to_datetime(s.start_date, utc=True) + DAY_DONE <= now).groupby(s.date).all()
        done = done[done].index
        if len(done) and self.games.date[used].max() < done.max():
            raise NoModel(f"STALE_INPUT:games.parquet:HAS_{self.games.date[used].max():%Y-%m-%d}_NEEDS_{done.max():%Y-%m-%d}")
        have = s[s.date.isin(done)].assign(have=lambda x: x.game_id.isin(self.games.game_id)).groupby("date").have.agg(["sum", "size"])
        short = have[(have["size"] - have["sum"] >= 3) & (have["sum"] < .8 * have["size"])]      # 93% is the worst day on record
        if len(short):
            raise NoModel(f"INCOMPLETE_INPUT:games.parquet:{short.index.max():%Y-%m-%d}")
        return self.tips[used].max() + GAME

    def ratings(self, day):
        """{rate: state} for games on `day`: the same fit build.py's backtest used for that date."""
        if day not in self._states:
            d = self.design[self.design.date < day]
            teams = np.unique(self.schedule[["home", "away"]].to_numpy())
            blank = pd.DataFrame({"game_id": -1, "season": self.season, "date": day, "off": teams, "def": teams, "site": 0., "is_home": True})
            for k in M.ratings.RATES:
                blank[k], blank[k + "_d"] = np.nan, 0.
            last = {}
            M.build.pregame(pd.concat([d, blank], ignore_index=True), start=self.start, finals=last)
            self._states[day] = {k: v[self.season] for k, v in last.items()}
        return self._states[day]

    def rates(self, g):
        """{rate: (1, 2)}, home offense then away offense."""
        edge = 0. if g["neutral"] else .5
        return {k: np.array([[s["level"] + s["off"].get(o, 0.) + s["def"].get(d, 0.) + s["edge"] * x
                              for o, d, x in ((g["home"], g["away"], edge), (g["away"], g["home"], -edge))]])
                for k, s in self.ratings(g["date"]).items()}

    def played(self, g):
        b = self.games[self.games.date < g["date"]]
        return min(int(((b.home == g[s]) | (b.away == g[s])).sum()) for s in ("home", "away"))

    def roster(self, g):
        """(rows, features) of the players in each team's latest box score who have played for it this season."""
        p = self.players[self.players.date < g["date"]]
        now = p[(p.season == self.season) & p.team_id.isin([g["home_id"], g["away_id"]])]
        last = now[now.game_id == now.groupby("team_id").game_id.transform("last")]
        new = last.assign(game_id=int(g["game_id"]), date=g["date"], starter=False)
        num = [c for c in new.columns if c not in ("game_id", "season", "athlete_id", "athlete_display_name", "team_id", "starter", "date")]
        new[num] = 0.
        r = pd.concat([p[p.athlete_id.isin(new.athlete_id)], new.sort_values(["team_id", "athlete_id"])], ignore_index=True)
        f, _ = M.players.features(r, **M.players.FEATURES, league=self.par["league"])
        tail = slice(len(r) - len(new), None)
        r, f = r.iloc[tail].reset_index(drop=True), f.iloc[tail].reset_index(drop=True)
        keep = (f.n_prior >= 1).to_numpy()
        return r[keep].reset_index(drop=True), f[keep].reset_index(drop=True)

    def notes(self, g):
        """({(team id, player key): IN or OUT}, newest note time or None): the latest note on each player wins."""
        a = self.active
        if len(a):
            a = a[(a.date == g["date"]) & a.team_id.isin([g["home_id"], g["away_id"]])].sort_values("noted")
        return {(t, person(p)): s for t, p, s in zip(a.get("team_id", []), a.player, a.status)}, a.noted.max() if len(a) else None


@lru_cache(maxsize=2)
def _open(folder, _stamp):
    return Inputs(Path(folder))


def open_inputs(folder):
    if folder is None or not Path(folder).is_dir():
        raise NoModel("MISSING_INPUT:DIRECTORY")
    files = [Path(folder) / n for n in ("manifest.json", *FILES, "active.csv")]
    return _open(str(Path(folder).resolve()), tuple((f.stat().st_mtime_ns, f.stat().st_size) if f.exists() else None for f in files))


def simulate(event, *, n, seed, inputs=None):
    I = open_inputs(inputs)
    try:
        now, start = utc(event.get("now_utc")), utc(event.get("start_utc"))
    except ValueError:
        raise NoModel("EVENT_TIME_REQUIRED") from None
    g = find_game(I.entities, I.schedule, event["home"], event["away"], start, event.get("neutral"))
    if not g["home"] and not g["away"]:
        raise NoModel("BOTH_TEAMS_OUTSIDE_DIVISION_I")
    asof = I.check(g["date"], now)
    rows, feats = I.roster(g)
    keys = [person(x) for x in rows.athlete_display_name]
    notes, noted = I.notes(g)
    asof = max(asof, noted) if noted is not None else asof
    said = [notes.get((int(t), k)) for t, k in zip(rows.team_id, keys)]
    keep = np.array([x != "OUT" for x in said], bool)
    board = {person(x) for x in event.get("players") or ()}
    active = {(int(g["game_id"]), a) for a, k, x in zip(rows.athlete_id, keys, said) if x == "IN" or k in board}
    rows, feats, keys = rows[keep].reset_index(drop=True), feats[keep].reset_index(drop=True), [k for k, x in zip(keys, keep) if x]
    game = pd.DataFrame([g])
    inp = M.matchup.inputs(I.rates(g), I.params, I.params["cal"], np.array([I.played(g)]), game.neutral)
    # a seed per game: with one shared seed the games of a slate would move together
    own = int(sha(f"{seed}|{event['event_id']}".encode())[:7], 16)
    [(_, raw)] = M.board.game_draws(game, inp, I.params, I.par, rows, feats, n, own, active)
    d = JointDraws(sport="CBB", event_id=event["event_id"], n=n, seed=own, model_version="cbb_possession_sim:" + I.frozen[:12],
                   asof_utc=iso(asof), inputs_sha256=sha((raw.inputs_sha256 + I.frozen).encode()))
    for k in raw.keys():
        d.add(k[0], k[1], raw.col(*k), k[2])
    for who, k in zip(rows.athlete_id, keys):          # board names, unless two players of the game share one
        if keys.count(k) == 1 and raw.has(str(int(who)), "POINTS"):
            for s in STATS:
                d.add("name:" + k, s, raw.col(str(int(who)), s))
    return d


ENGINE = Engine("cbb_possession", ("CBB",), simulate, resolve_player=lambda row: name_id(row["player"]) if row.get("player") else None)
