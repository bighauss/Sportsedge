"""Data layer over the chain data dir (read-only).

Mirrors the incumbent roles.py normalization *definitions* (both depth
schemas, designation table, participation-share role classes) so the
challenger consumes exactly the inputs the incumbent takes, but the
code is independent: nothing here imports the incumbent tree.

PIT discipline: every accessor takes (season, week) of the target game
and only returns evidence dated strictly before that game's kickoff
(weekly charts are the chart OF that week, published pre-game in the
nflverse release schema; ESPN snapshots are bisected strictly before
kickoff, same as roles.py).
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

CHAIN_DATA = Path.home() / "workspace/ngs_challenger_20261206/data"
ET = ZoneInfo("America/New_York")

PRIMARY_STAT = {"QB": "attempts", "RB": "carries", "WR": "targets",
                "TE": "targets"}
# Participation-share role-class thresholds (design values, copied from
# the incumbent ROLE_REPAIR_DESIGN via roles.py so classes are
# comparable across incumbent and challenger).
STARTER_MIN = {"QB": 0.65, "RB": 0.30, "WR": 0.15, "TE": 0.12}
ROTATIONAL_MIN = {"QB": 0.25, "RB": 0.12, "WR": 0.06, "TE": 0.05}
CAMEO_MAX_VOLUME = {"QB": 3, "RB": 2, "WR": 2, "TE": 2}
CAMEO_MAX_SHARE = {"QB": 0.15, "RB": 0.05, "WR": 0.03, "TE": 0.03}

_DEPTH_RE = re.compile(r"^(QB|RB|FB|LWR|RWR|SWR|WR|TE)(\d+)$")
_GROUP = {"LWR": "WR", "RWR": "WR", "SWR": "WR", "FB": "RB"}


def _key(season, week):
    return season * 100 + week


class ChainData:
    def __init__(self, data_dir: Path = CHAIN_DATA):
        self.dir = Path(data_dir)
        self._load_games()
        self._load_stats()
        self._load_depth()
        self._load_injuries()
        self._participation()

    # ---------------------------------------------------------- games
    def _load_games(self):
        self.games = {}          # game_id -> row dict
        self.team_games = {}     # (season, week, team) -> game row + side
        self.game_date = {}
        self.game_kickoff = {}
        with open(self.dir / "games.csv") as f:
            for r in csv.DictReader(f):
                if r["game_type"] not in ("REG", "POST"):
                    continue
                season, week = int(r["season"]), int(r["week"])
                gd = dt.date.fromisoformat(r["gameday"])
                ko = self._kickoff_utc(gd, r.get("gametime") or "")
                r["_season"], r["_week"] = season, week
                r["_kickoff"] = ko
                self.games[r["game_id"]] = r
                for team, side in ((r["away_team"], "away"),
                                   (r["home_team"], "home")):
                    self.team_games[(season, week, team)] = (r, side)
                    self.game_date[(season, week, team)] = gd
                    self.game_kickoff[(season, week, team)] = ko

    @staticmethod
    def _kickoff_utc(gd, gametime):
        m = re.match(r"(\d+):(\d+)\s*([AP]M)", gametime.strip(), re.I)
        if not m:
            return dt.datetime(gd.year, gd.month, gd.day, 23, 59,
                               tzinfo=dt.timezone.utc)
        hh = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)
        local = dt.datetime(gd.year, gd.month, gd.day, hh, int(m.group(2)),
                            tzinfo=ET)
        return local.astimezone(dt.timezone.utc)

    def margin(self, game_row, team):
        """Final margin from `team`'s perspective (validation only)."""
        if game_row["home_team"] == team:
            return int(game_row["home_score"]) - int(game_row["away_score"])
        return int(game_row["away_score"]) - int(game_row["home_score"])

    def closing_spread_margin(self, game_row, team):
        """Pre-game expected margin for `team` from the closing spread.
        Verified on this file (2018-2024 REG): expected home margin =
        +spread_line (positive = home favoured); residual SD 12.84
        under that sign, 17.99 under the other."""
        sl = game_row.get("spread_line")
        if sl in (None, ""):
            return 0.0
        sl = float(sl)
        return sl if game_row["home_team"] == team else -sl

    # ---------------------------------------------------------- stats
    def _load_stats(self):
        frames = []
        for y in range(2018, 2027):
            p = self.dir / f"splayer_week_{y}.parquet"
            if not p.exists():
                continue
            d = pd.read_parquet(p, columns=[
                "player_id", "player_name", "position", "season", "week",
                "season_type", "game_id", "team", "opponent_team",
                "attempts", "carries", "targets"])
            frames.append(d[d.season_type == "REG"])
        s = pd.concat(frames, ignore_index=True)
        for c in ("attempts", "carries", "targets"):
            s[c] = s[c].fillna(0).astype(float)
        self.stats = s
        self.by_player = {}
        for r in s.itertuples(index=False):
            self.by_player.setdefault(r.player_id, []).append(r)
        # (season, week, team, stat) -> total; (pid, season, week) -> row
        self._row = {}
        for r in s.itertuples(index=False):
            self._row[(r.player_id, int(r.season), int(r.week))] = r

    def player_row(self, pid, season, week):
        return self._row.get((pid, season, week))

    def team_week_rows(self, season, week, team):
        if not hasattr(self, "_tw"):
            self._tw = {(int(s), int(w), t): g for (s, w, t), g in
                        self.stats.groupby(["season", "week", "team"])}
        return self._tw.get((season, week, team),
                            self.stats.iloc[0:0])

    def player_games_before(self, pid, season, week):
        """Player's stat rows in games strictly before (season, week),
        chronological. Only rows on his current (modal recent) team are
        the caller's concern; this returns all rows."""
        out = [r for r in self.by_player.get(pid, [])
               if _key(int(r.season), int(r.week)) < _key(season, week)]
        out.sort(key=lambda r: _key(int(r.season), int(r.week)))
        return out

    def team_games_before(self, team, season, week):
        """(season, week) pairs in which `team` played, before target."""
        ks = sorted({(int(r.season), int(r.week))
                     for r in self.stats[self.stats.team == team]
                     .itertuples(index=False)
                     if _key(int(r.season), int(r.week)) < _key(season, week)})
        return ks

    # ---------------------------------------------------------- depth
    def _load_depth(self):
        self.depth_weekly = {}   # (season, week, team) -> {pid: info}
        self.depth_snaps = {}    # team -> ([datetimes], [{pid: info}])
        for y in range(2018, 2027):
            p = self.dir / f"depth_{y}.parquet"
            if not p.exists():
                continue
            d = pd.read_parquet(p)
            if "depth_position" in d.columns:            # nflverse weekly
                # SCHEMA NOTE (verified on disk, Dec 8 2026): in this
                # chain copy, depth_position holds the position label
                # ("RB") and depth_team holds the rank ("1","2","3").
                # The incumbent roles.py regex expects the digit
                # inside depth_position ("RB1") and therefore reads
                # almost nothing from these files; the challenger
                # reads the fields as they actually are on disk.
                d = d[d.game_type.isin(["REG", "POST"])]
                for r in d.itertuples(index=False):
                    pos = str(r.depth_position or "")
                    grp = _GROUP.get(pos, pos)
                    if grp not in PRIMARY_STAT:
                        continue
                    try:
                        rank = int(str(r.depth_team).strip())
                    except (TypeError, ValueError):
                        continue
                    if pos == "FB":
                        rank += 20   # fullbacks rank below the RB slots
                    key = (int(r.season), int(r.week), r.club_code)
                    cur = self.depth_weekly.setdefault(key, {}).get(
                        r.gsis_id)
                    cand = {"group": grp, "rank": rank,
                            "slot_first": rank == 1,
                            "source": "nflverse_depth_charts"}
                    if cur is None or rank < cur["rank"]:
                        self.depth_weekly[key][r.gsis_id] = cand
            else:                                        # ESPN snapshots
                d = d[d.pos_abb.isin(list(PRIMARY_STAT) + ["FB"])]
                d = d.assign(_dt=pd.to_datetime(d.dt))
                for (team, snap), g in d.groupby(["team", "_dt"]):
                    info = {}
                    for r in g.itertuples(index=False):
                        grp = _GROUP.get(r.pos_abb, r.pos_abb)
                        rk = int(r.pos_rank) + (20 if r.pos_abb == "FB"
                                                else 0)
                        cand = {"group": grp, "rank": rk,
                                "slot_first": int(r.pos_rank) == 1,
                                "source": "espn_depth_snapshot"}
                        cur = info.get(r.gsis_id)
                        if cur is None or cand["rank"] < cur["rank"]:
                            info[r.gsis_id] = cand
                    lst = self.depth_snaps.setdefault(team, ([], []))
                    lst[0].append(snap.to_pydatetime())
                    lst[1].append(info)
        for team, (dts_, _) in self.depth_snaps.items():
            order = np.argsort(dts_)
            self.depth_snaps[team] = ([dts_[i] for i in order],
                                      [self.depth_snaps[team][1][i]
                                       for i in order])

    def depth_group(self, team, season, week, group):
        """{pid: info} for one position group in the chart applicable
        to the game (weekly chart 2018-2024; latest ESPN snapshot
        strictly before kickoff 2025+)."""
        if season <= 2024:
            return {pid: i for pid, i in
                    self.depth_weekly.get((season, week, team),
                                          {}).items()
                    if i["group"] == group}
        ko = self.game_kickoff.get((season, week, team))
        if ko is None or team not in self.depth_snaps:
            return {}
        dts_, snaps = self.depth_snaps[team]
        i = bisect.bisect_left(dts_, ko) - 1
        if i < 0:
            return {}
        return {pid: inf for pid, inf in snaps[i].items()
                if inf["group"] == group}

    # ------------------------------------------------------- injuries
    def _load_injuries(self):
        self.designation = {}    # (season, week, pid) -> report_status
        for y in range(2018, 2027):
            p = self.dir / f"injuries_{y}.parquet"
            if not p.exists():
                continue
            d = pd.read_parquet(p, columns=["season", "week", "gsis_id",
                                            "report_status"])
            for r in d.itertuples(index=False):
                st = r.report_status
                if isinstance(st, str) and st:
                    self.designation[(int(r.season), int(r.week),
                                      r.gsis_id)] = st

    def designation_of(self, pid, season, week):
        return self.designation.get((season, week, pid))

    # -------------------------------------------------- participation
    def _participation(self):
        totals = {}
        all_totals = {}
        for r in self.stats.itertuples(index=False):
            # all-position team totals per stat (the simulator's
            # allocation basis: team carries include QB/WR carries)
            for stat in ("carries", "attempts", "targets"):
                k = (r.team, int(r.season), int(r.week), stat)
                all_totals[k] = all_totals.get(k, 0.0) + getattr(r, stat)
            stat = PRIMARY_STAT.get(r.position)
            if stat is None:
                continue
            k = (r.team, int(r.season), int(r.week), stat)
            totals[k] = totals.get(k, 0.0) + getattr(r, stat)
        self.team_stat_total = all_totals
        # group-denominator totals, kept ONLY for role-class fidelity
        # (the incumbent's share construction, roles.py _participation)
        self.team_volume = totals   # (team, season, week, stat) -> float
        self.share, self.volume = {}, {}
        for r in self.stats.itertuples(index=False):
            stat = PRIMARY_STAT.get(r.position)
            if stat is None:
                continue
            tot = totals.get((r.team, int(r.season), int(r.week), stat), 0.0)
            k = (r.player_id, int(r.season), int(r.week))
            self.volume[k] = getattr(r, stat)
            self.share[k] = (getattr(r, stat) / tot) if tot > 0 else 0.0

    def game_role_class(self, pid, position, season, week):
        """Realized-participation class of a PAST game (same thresholds
        as the incumbent; PIT-safe — only used for games before the
        target)."""
        k = (pid, season, week)
        if k not in self.share:
            return "inactive"
        share, vol = self.share[k], self.volume[k]
        grp = position if position in STARTER_MIN else "WR"
        if vol <= CAMEO_MAX_VOLUME[grp] and share <= CAMEO_MAX_SHARE[grp]:
            return "cameo"
        if share >= STARTER_MIN[grp]:
            return "starter"
        if share >= ROTATIONAL_MIN[grp]:
            return "rotational"
        return "backup"

    def weeks_between(self, team, s1, w1, s2, w2):
        d1 = self.game_date.get((s1, w1, team))
        d2 = self.game_date.get((s2, w2, team))
        if d1 is None or d2 is None:
            return max(0.0, ((s2 - s1) * 20 + (w2 - w1)))
        return max(0.0, (d2 - d1).days / 7.0)
