"""The unified NFL draw as an engine for tools/run_sim_board.py. Research lane, PAPER / 0u.

`inputs` is a folder written by build_inputs.py plus its slate.json (designated starting quarterbacks, optional
list of players who are out). Nothing is downloaded and no price or line is read. Anything missing, changed,
stale, or dated after the clock is refused by name.

Board player ids are "TEAM:name" (nflverse team code, `entities.person` key), because the runner resolves names
before the engine sees its inputs. build_results.py writes the same ids. A name that fits two men on one roster
gets no id in the draws, so the row is NO_MODEL.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import pandas as pd

from sportsedge.data import entities as ENT
from sportsedge.sim.draws import JointDraws, NoModel
from sportsedge.sim.engines import Engine

from . import anchor as A
from . import drives as D
from . import game as G
from . import inputs as IN
from . import pricing as PR
from . import score_dk as SD
from .build_cache import R2_CFG
from .build_inputs import FILES, SCHEMA, SLATE_SCHEMA

R2_DIR = Path(__file__).resolve().parents[2] / "models" / "nfl" / "game_model_r2"
MAX_AGE = timedelta(hours=48)            # an older injury list or starter list is not this game's
START_SLACK = timedelta(hours=12)


def _need(ok, code):
    if not ok:
        raise NoModel(code)


def _utc(raw, code):
    try:
        t = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        raise NoModel(code) from None
    _need(t.tzinfo is not None, code)
    return t.astimezone(timezone.utc)


@lru_cache(maxsize=1)
def _teams():
    return ENT.nfl_teams()


def code(team):
    return SD.team_code(_teams(), team) if str(team or "").strip() else None


def resolve_player(row):
    c = code(row.get("team"))
    return f"{c}:{ENT.person(row['player'])}" if c and row.get("player") else None


class Inputs:
    """One checked folder, loaded once."""

    def __init__(self, folder, manifest, slate):
        self.m, self.slate = json.loads(manifest), json.loads(slate)
        _need(self.m.get("schema") == SCHEMA, "INPUT_NOT_READABLE:manifest.json")
        _need(self.slate.get("schema") == SLATE_SCHEMA and isinstance(self.slate.get("starters"), dict), "INPUT_NOT_READABLE:slate.json")
        for f in FILES:
            _need((folder / f).is_file(), "INPUT_MISSING:" + f)
            _need(hashlib.sha256((folder / f).read_bytes()).hexdigest() == self.m["files"].get(f), "INPUT_CHANGED:" + f)
        self.season, self.week, self.first = self.m["season"], self.m["week"], self.m["first_date"]
        _need((self.slate.get("season"), self.slate.get("week")) == (self.season, self.week), "SLATE_IS_FOR_ANOTHER_WEEK")
        self.asof = [_utc(x.get("asof_utc"), "INPUT_TIME_MISSING") for x in (self.m, self.slate)]
        self.data = G.Data.load(folder)
        _need((self.data.drives.date < self.first).all(), "INPUT_FROM_THE_FUTURE:drives.parquet")
        self.names = pd.read_parquet(folder / "names.parquet")
        self.avail = pd.read_parquet(folder / "avail.parquet")
        g = pd.read_csv(folder / "games.csv", dtype=str, keep_default_na=False)
        self.slate_games = g[(g.season == str(self.season)) & (g.week == str(self.week)) & (g.game_type == "REG")]
        _need((self.slate_games.home_score == "").all(), "INPUT_FROM_THE_FUTURE:games.csv")
        gone = self.slate.get("out") or {}
        _need(isinstance(gone, dict) and all(isinstance(v, list) for v in gone.values()), "OUT_LIST_NOT_READABLE")
        lost = sorted(set(gone) - set(self.slate_games.home_team) - set(self.slate_games.away_team))
        _need(not lost, "OUT_TEAM_NOT_THIS_WEEK:" + ",".join(lost))      # skipping it would project a man ruled out
        before = g[(g.season == str(self.season)) & (g.game_type == "REG") & (g.gameday < self.first)]
        n = int((~before.game_id.isin(self.data.drives.game_id) | (before.home_score == "")).sum())
        _need(n == 0, f"INPUT_STALE:{n}_EARLIER_GAMES_MISSING")
        self.anchor = self._anchor(folder / "games.csv")
        self.week_state = G.Week(self.data, self.first, self.season)

    def who(self, team, value):
        """The one rostered man of a team with this id or name -> (id, position), or None."""
        t = self.names[self.names.team == team]
        t = t[(t.gsis_id == value) | (t.key == ENT.person(value))]
        return (t.gsis_id.iat[0], t.position.iat[0]) if t.gsis_id.nunique() == 1 else None

    def starter(self, team):
        v = self.slate["starters"].get(team)
        _need(isinstance(v, str) and v.strip(), "STARTING_QB_NOT_SUPPLIED:" + team)
        x = self.who(team, v)
        _need(x is not None, "STARTING_QB_NOT_ON_ROSTER:" + team)
        _need(x[1] == "QB", "STARTER_IS_NOT_A_QB:" + team)
        _need(x[0] not in self.out(team), "STARTING_QB_LISTED_OUT:" + team)
        return x[0]

    def out(self, team):
        ids = set()
        for v in (self.slate.get("out") or {}).get(team, []):
            x = self.who(team, v)
            _need(x is not None, f"OUT_PLAYER_NOT_ON_ROSTER:{team}:{v}")
            ids.add(x[0])
        return ids

    def _anchor(self, path):
        """Frozen R2 fitted on the games before this week, as build_cache.r2_anchor does. No weather, no prices."""
        sys.path.insert(0, str(R2_DIR))
        try:
            import nfl_game_model as R2  # frozen, read-only import
        finally:
            sys.path.remove(str(R2_DIR))
        past = R2.load(path)
        for g in past:
            g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
        start = dt.date.fromisoformat(self.first).toordinal()
        known = R2.qb_change_flags(past)
        model = R2.Model(R2_CFG).fit([g for g in known if g["day"] < start and g["season"] >= self.season - 3], start)

        def project(row, home_qb, away_qb):
            g = {k: getattr(row, k) for k in ("game_id", "gameday", "gametime", "home_team", "away_team")}
            g.update(home_qb_id=home_qb, away_qb_id=away_qb, home_rest=int(row.home_rest), away_rest=int(row.away_rest), temp=None, wind=None,
                     neutral=row.location == "Neutral", indoor=row.roof in ("dome", "closed"))
            return model.project(R2.qb_change_flags([dict(x) for x in past] + [g])[-1])
        return project


@lru_cache(maxsize=1)
def _load(folder, manifest, slate):
    return Inputs(Path(folder), manifest, slate)


def open_inputs(folder):
    _need(folder, "INPUTS_FOLDER_REQUIRED")
    folder, text = Path(folder), []
    for f in ("manifest.json", "slate.json"):
        _need((folder / f).is_file(), "INPUT_MISSING:" + f)
        text.append((folder / f).read_text(encoding="utf-8"))
    try:
        return _load(str(folder.resolve()), *text)
    except NoModel:
        raise
    except D.NoData as e:
        raise NoModel("NOT_ENOUGH_HISTORY:" + str(e)) from None
    except (ValueError, KeyError, TypeError) as e:
        raise NoModel("INPUT_NOT_READABLE:" + type(e).__name__) from None


def simulate(event, *, n, seed, inputs=None):
    x = open_inputs(inputs)
    now, start = _utc(event["now_utc"], "CLOCK_REQUIRED"), _utc(event["start_utc"], "START_TIME_REQUIRED")
    _need(max(x.asof) <= now, "INPUTS_DATED_AFTER_THE_CLOCK")
    _need(max(x.asof) < start, "INPUTS_DATED_AFTER_THE_START")
    _need(now - min(x.asof) <= MAX_AGE, "INPUTS_STALE:OLDER_THAN_48_HOURS")
    home, away = code(event["home"]), code(event["away"])
    _need(home and away, "TEAM_NOT_RECOGNISED")
    s = x.slate_games
    s = s[(s.home_team == home) & (s.away_team == away)]
    _need(len(s) == 1, "GAME_NOT_IN_THIS_WEEK_OF_THE_REGULAR_SEASON")
    row = next(s.itertuples())
    _need(abs(SD.kickoff(row) - start) <= START_SLACK, "START_DOES_NOT_MATCH_THE_SCHEDULE")
    qb = {t: x.starter(t) for t in (home, away)}
    gone = x.out(home) | x.out(away)
    a = x.avail[x.avail.team.isin([home, away]) & ~x.avail.gsis_id.isin(gone)]
    for t in (home, away):
        _need({"O", "D"} <= set(a[a.team == t].side), "ROSTER_MISSING:" + t)
    mu = x.anchor(row, qb[home], qb[away])
    _need(mu is not None, "TEAM_WITHOUT_HISTORY")
    w = x.week_state
    g = IN.game_of(pd.Series(dict(game_id=row.game_id, season=x.season, week=x.week, home=home, away=away, home_qb=qb[home], away_qb=qb[away])),
                   IN.Rosters(a, w.p["play"]), A.expected_points(mu["home"], mu["away"], w.p["anchor"]))
    try:
        j = w.simulate(g, n, seed)
    except D.NoData as e:
        raise NoModel("NOT_ENOUGH_HISTORY:" + str(e)) from None
    G.reconcile(j, g)
    return _board_view(j, x, event, (home, away))


def _board_view(j, x, event, teams):
    """The same draws under the board's event id: both teams, and each named player under his board id."""
    out = JointDraws(sport="NFL", event_id=event["event_id"], n=j.n, seed=j.seed, asof_utc=max(x.asof).isoformat().replace("+00:00", "Z"),
                     model_version=j.model_version + ("+replay" if x.m.get("replay") else ""), inputs_sha256=j.inputs_sha256)
    want = {}
    for name in event.get("players") or ():
        for t in teams:
            r = x.names[(x.names.team == t) & (x.names.key == ENT.person(name))].gsis_id.unique()
            if len(r) == 1:                                       # two men with one name: refuse
                want.setdefault(r[0], set()).add(f"{t}:{ENT.person(name)}")
    for subj, stat, per in j.keys():
        for k in (subj,) if subj in ("HOME", "AWAY") else sorted(want.get(subj, ())):
            out.add(k, stat, j.col(subj, stat, per), per)
    return out


ENGINE = Engine("nfl_unified", ("NFL",), simulate, resolve_player=resolve_player, settler=PR.settle)
