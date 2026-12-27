"""The adapter's input folder: cut it to a date, then check it before every use. PAPER / 0u, never the network.

python3 -m research.cfb_drive_sim.inputs RAW PARAMS OUT --season 2026 --through 2026-12-15T12:00:00Z [--recruits DIR]

RAW holds the SportsDataverse files of SOURCES.json for the season and the two before it. The copy keeps
games that were final four hours or more before --through, so nothing later can leak in. Refusals name the file:
MISSING_INPUT, INPUT_CHANGED, FUTURE_DATED_INPUT, STALE_INPUT, NOT_THE_FROZEN_PARAMS.

lineups.json (optional, written by hand or by another tool, one per slate) names starting quarterbacks and
players who are out:
  {"as_of_utc": "...", "source": "...", "teams": {"Texas": {"qb": "First Last", "out": ["First Last"]}}}
`out` is for players who pass, run or catch.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import pickle
import shutil

import pandas as pd

from sportsedge.data import entities as E
from sportsedge.sim import NoModel

from . import data, players as P

SCHEMA = "cfb-drive-sim-inputs-v1"
TABLES = ("sched", "ls", "drives", "pbp", "pbox")
GAME_LASTS, MAX_AGE = timedelta(hours=4), timedelta(days=8)
FROZEN = {"cfb_drive_sim_v1_tables.pkl": "fae989426529b23f8c50ad0d2f34630e91edf2401e052ca84d729e83e557fb7c",
          "cfb_drive_sim_v2_tables.pkl": "6b393664621f54834e7c3d132dd25554fcc7194f610550683d919044125c963f",
          "cfb_player_params_2021_2024.json": "1f59aa68cde8a76bdd3cc20f83a8c462f50b62eab2537627e06f0e52b238ff5b"}
# points a drive was worth by start spot, 2016-2019 drives (data.start_worth), so those files need not be loaded
START_WORTH = (5.577519379844961, 4.208067940552017, 3.6672231496939345, 3.695587506197323, 3.3287888395688014,
               2.8401354482266976, 2.432902445829071, 1.987237436851901, 1.8165310865775712, 1.5461820606868957)
DEAD = ("STATUS_CANCELED", "STATUS_POSTPONED")
SOURCE = "SportsDataverse data releases, CC BY 4.0, ESPN-derived; play-by-play from cfbfastR (CFBD-derived)"


def utc(s):
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIME")
    return t.astimezone(timezone.utc)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def season_of(start):
    return start.year - (start.month < 7)            # January bowls belong to the season before


def table_names(season):
    return [f"{t}_{y}.parquet" for y in range(season - 2, season + 1) for t in TABLES]


def recruit_names(season):
    return [f"cfb_recruits_{y}.parquet" for y in range(season - 3, season + 1)]


def _final(s, through):
    start = pd.to_datetime(s.start_date, utc=True, format="ISO8601")
    return (s.status == "STATUS_FINAL") & (start + GAME_LASTS <= through)


def prepare(raw, params, out, *, season, through, recruits=None):
    """Write a new folder with every table cut at `through`, the frozen parameters and a manifest."""
    raw, params, out, through = Path(raw), Path(params), Path(out), utc(through)
    out.mkdir(parents=True)
    for y in range(season - 2, season + 1):
        s = pd.read_parquet(raw / f"sched_{y}.parquet")
        done = _final(s, through)
        for c in ("home_points", "away_points", "home_winner", "away_winner"):
            s[c] = s[c].astype(object if c.endswith("winner") else float).where(done)
        s.loc[~done & ~s.status.isin(DEAD), "status"] = None
        s.to_parquet(out / f"sched_{y}.parquet")
        for t in TABLES[1:]:
            d = pd.read_parquet(raw / f"{t}_{y}.parquet", columns=data.PBP_COLS if t == "pbp" else None)
            d[d.game_id.isin(s.game_id[done])].to_parquet(out / f"{t}_{y}.parquet")
    for name in FROZEN:
        if (params / name).exists():
            shutil.copyfile(params / name, out / name)
    for name in recruit_names(season) if recruits else ():
        shutil.copyfile(Path(recruits) / name, out / name)
    files = {f.name: sha(f) for f in sorted(out.iterdir())}
    (out / "manifest.json").write_text(json.dumps({"schema": SCHEMA, "season": season, "data_through_utc": through.isoformat(),
                                                   "source": SOURCE, "files": files}, indent=1) + "\n")


class Inputs:
    """One checked folder. `tg` holds one row per offence per finished game, `box` one per player and game."""

    def __init__(self, root):
        self.root = Path(root)
        m = json.loads((self.root / "manifest.json").read_text())
        if m.get("schema") != SCHEMA:
            raise NoModel("INPUT_CHANGED:manifest.json")
        self.season, self.through, self.files = int(m["season"]), utc(m["data_through_utc"]), m["files"]
        self.sha = sha(self.root / "manifest.json")
        for name in table_names(self.season):
            self.file(name)
        years = range(self.season - 2, self.season + 1)
        sched = []
        for y in years:
            s = pd.read_parquet(self.root / f"sched_{y}.parquet")
            done = _final(s, self.through)
            if (~done & (s.home_points.notna() | s.away_points.notna())).any():
                raise NoModel(f"FUTURE_DATED_INPUT:sched_{y}.parquet")
            for t in TABLES[1:]:
                ids = pd.read_parquet(self.root / f"{t}_{y}.parquet", columns=["game_id"]).game_id
                if not ids.isin(s.game_id[done]).all():
                    raise NoModel(f"FUTURE_DATED_INPUT:{t}_{y}.parquet")
            sched.append(s)
        self.sched = sched[-1].assign(start=pd.to_datetime(sched[-1].start_date, utc=True, format="ISO8601"), final=done)
        late = self.sched[(self.sched.home_division == "fbs") & (self.sched.away_division == "fbs") & ~self.sched.final]
        if (~late.status.isin(DEAD) & (late.start < self.through - timedelta(days=1))).any():      # ratings would miss it
            raise NoModel(f"STALE_INPUT:sched_{self.season}.parquet")
        g = data.load_games(root, years)
        d = data.load_drives(root, years, g)
        self.games, self.tg = g, data.load_team_games(root, years, g, d, worth=pd.Series(START_WORTH))
        self.box = P.load_box(root, years, g)
        self.teams = teams(self.sched)

    def file(self, name):
        """Path of a listed file whose content is still what the manifest says."""
        path = self.root / name
        if name not in self.files or not path.is_file():
            raise NoModel("MISSING_INPUT:" + name)
        if sha(path) != self.files[name]:
            raise NoModel("INPUT_CHANGED:" + name)
        if name in FROZEN and self.files[name] != FROZEN[name]:
            raise NoModel("NOT_THE_FROZEN_PARAMS:" + name)
        return path

    @lru_cache
    def tables(self, version):
        """Fitted drive tables. Unpickled only when the bytes are the pinned ones."""
        return pickle.loads(self.file(f"cfb_drive_sim_{version}_tables.pkl").read_bytes())

    @lru_cache
    def player_params(self):
        return json.loads(self.file("cfb_player_params_2021_2024.json").read_text())

    def check_dates(self, now, start, team_ids):
        """Refuse a folder from the future, one older than eight days, or one that misses a game of these teams."""
        if self.through > now:
            raise NoModel("FUTURE_DATED_INPUT:manifest.json")
        if now - self.through > MAX_AGE:
            raise NoModel("STALE_INPUT:manifest.json")
        s = self.sched[(self.sched.home_id.isin(team_ids) | self.sched.away_id.isin(team_ids)) & ~self.sched.status.isin(DEAD)]
        if (~s.final & (s.start < min(now, start - GAME_LASTS))).any():
            raise NoModel(f"STALE_INPUT:sched_{self.season}.parquet")
        for t in team_ids:
            last = s[s.final & ((s.home_id == t) | (s.away_id == t))].sort_values("start").tail(1)
            for name, have in (("drives", self.tg.game_id[self.tg.n.notna()]), ("pbp", self.tg.game_id[self.tg.epa.notna()]),
                               ("ls", self.games.game_id[self.games.home_q1.notna()])):
                if not last.game_id.isin(have).all():
                    raise NoModel(f"STALE_INPUT:{name}_{self.season}.parquet")


def teams(sched):
    return E.college_teams("CFB", sched.to_dict("records"), division="fbs")


def find_game(sched, ents, event):
    """(schedule row, True if the board lists the teams the other way round), or NoModel.
    Only a neutral-site game may be listed the other way round. sched needs a `start` column."""
    ids = []
    for side in ("home", "away"):
        try:
            ids.append(int(ents.resolve("team", event[side]).rsplit(":", 1)[1]))
        except E.Unresolved as x:
            raise NoModel("TEAM_NOT_FBS_OR_NOT_RECOGNISED:" + str(x).split(":")[0]) from None
    try:
        start = utc(event["start_utc"])
    except ValueError:
        raise NoModel("START_TIME_REQUIRED") from None
    m = sched[(sched.home_id.isin(ids)) & (sched.away_id.isin(ids)) & ((sched.start - start).abs() <= timedelta(hours=12))]
    if len(m) != 1 or ids[0] == ids[1]:
        raise NoModel("GAME_NOT_ON_SCHEDULE_FILE")
    m = m.iloc[0]
    if m.status in DEAD:
        raise NoModel("GAME_CANCELLED_OR_POSTPONED")
    swapped = int(m.home_id) != ids[0]
    if swapped and not bool(m.neutral_site):
        raise NoModel("HOME_AWAY_REVERSED")
    return m, swapped


def load(root):
    if root is None:
        raise NoModel("MISSING_INPUT:inputs folder")
    path = Path(root) / "manifest.json"
    if not path.is_file():
        raise NoModel("MISSING_INPUT:manifest.json")
    seen = tuple((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in sorted(Path(root).iterdir()) if f.name != "lineups.json")
    return _load(str(root), seen)


@lru_cache(maxsize=2)
def _load(root, _seen):
    return Inputs(root)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for a in ("raw", "params", "out"):
        p.add_argument(a, type=Path)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--through", required=True, help="the time up to which RAW is complete, never later than its download")
    p.add_argument("--recruits", type=Path, help="folder of cfb_recruits files, needed by v2 only")
    a = p.parse_args(argv)
    prepare(a.raw, a.params, a.out, season=a.season, through=a.through, recruits=a.recruits)
    print(sha(a.out / "manifest.json"))


if __name__ == "__main__":
    main()
