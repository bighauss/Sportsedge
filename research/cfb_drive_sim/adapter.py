"""Registers the drive simulator with tools/run_sim_board.py for games not yet played. PAPER / 0u, research lane.

    "cfb_drive_sim": "research.cfb_drive_sim.adapter:ENGINE"          v1, the default
    "cfb_drive_sim_v2": "research.cfb_drive_sim.adapter:ENGINE_V2"    v1 plus signed talent; it only counts
                                                                      under its own forward test (PREREG_v2.md)
--inputs is a folder made by inputs.py. Both teams must be FBS. Bowls and playoff games run like any other:
no home edge at a neutral site, either listing order there, and the overtime rule of the season the game
belongs to (a January game belongs to the season before).

A team's players are priced only when lineups.json names its starting quarterback; otherwise each player row
is refused by name. A player listed out is taken off; the carries and catches he would have had go to his
listed team-mates in proportion. That split has not been scored, and team strength does not move for it.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import re

import numpy as np
import pandas as pd

from sportsedge.data.entities import person
from sportsedge.sim import NoModel, price_board as B
from sportsedge.sim.engines import Engine

from . import engine as X, inputs as I, players as P, pregame
from .ratings import block_of

RATES = ("e_prate", "e_ypa", "e_ypc", "e_cp")
NAME = "name:"
DST = re.compile(r"\s*(d/st|dst|defense)\s*$", re.I)


@lru_cache(maxsize=8)
def _pregame(inp, version, block):
    """Pregame rates of every FBS game of one weekly block, from games finished before it: indexed by (game, home)."""
    s = inp.sched[~inp.sched.final & (inp.sched.home_division == "fbs") & (inp.sched.away_division == "fbs")]
    day = (s.start - pd.Timestamp("2016-01-01", tz="UTC")).dt.total_seconds() / 86400
    s = s.assign(day=day)[block_of(day) == block]
    base = pd.DataFrame({"game_id": s.game_id, "season": inp.season, "day": s.day, "neutral_site": s.neutral_site.astype(bool), "fbs": True})
    h, a = s.home_id.astype(int), s.away_id.astype(int)
    new = pd.concat([base.assign(home=True, o=h, d=a), base.assign(home=False, o=a, d=h)])
    tg = pd.concat([inp.tg, new], ignore_index=True)
    mine = np.arange(len(tg)) >= len(inp.tg)
    feat = pregame.features(tg, [inp.season], only=mine)
    if version == "v2":
        signed = pd.concat([pd.read_parquet(inp.file(f)) for f in I.recruit_names(inp.season)])
        feat = feat.join(pregame.talent_columns(tg, pregame.talent_scores(signed, [inp.season])))
    out = pregame.apply_combiner(inp.tables(version)["combiner"], feat).add_prefix("x_").assign(game_id=tg.game_id, home=tg.home)[mine]
    rate = P.team_rates(P.team_box(inp.box), tg, [inp.season], only=mine)[mine]
    return out.merge(rate[["game_id", "home", *RATES]], on=["game_id", "home"]).set_index(["game_id", "home"])


def _lineups(inp, now):
    """(team id -> entry, as-of time, None), or ({}, None, the reason nobody can be priced)."""
    path = inp.root / "lineups.json"
    if not path.is_file():
        return {}, None, "MISSING_INPUT:lineups.json"
    try:
        doc = json.loads(path.read_text())
        asof = I.utc(doc["as_of_utc"])
        if not str(doc["source"]).strip():
            raise ValueError
        by = {int(inp.teams.resolve("team", k).rsplit(":", 1)[1]): dict(v) for k, v in doc["teams"].items()}
    except (ValueError, KeyError, TypeError, LookupError, AttributeError):
        return {}, None, "INPUT_NOT_READABLE:lineups.json"
    why = "FUTURE_DATED_INPUT:lineups.json" if asof > now else "STALE_INPUT:lineups.json" if now - asof > I.MAX_AGE else None
    return ({}, None, why) if why else (by, asof, None)


def _find(names, box):
    """The one player id behind each name in a team's box rows, or None."""
    ids = box[box.pid > 0].groupby("pid").name.last().map(person)
    hit = [ids.index[ids == person(n)] for n in names]
    return [int(h[0]) if len(h) == 1 else None for h in hit]


def _side(inp, team, day, entry, asof):
    """(shares frame, starter id) of one team, or NoModel with the reason."""
    mine = inp.box[inp.box.team_id == team]
    sched = inp.sched[inp.sched.final & ((inp.sched.home_id == team) | (inp.sched.away_id == team))]
    if len(sched) and not mine.game_id.isin([sched.sort_values("start").game_id.iloc[-1]]).any():
        raise NoModel(f"STALE_INPUT:pbox_{inp.season}.parquet")
    if not entry.get("qb"):
        raise NoModel("STARTING_QB_NOT_NAMED")
    if len(sched) and asof < sched.start.max():
        raise NoModel("STALE_INPUT:lineups.json")
    qb = _find([entry["qb"]], mine)[0]
    if qb is None:
        raise NoModel("STARTING_QB_NOT_IN_BOX_ROWS")
    out = _find(entry.get("out") or [], mine)
    if None in out:
        raise NoModel("OUT_NAME_NOT_IN_BOX_ROWS")
    if qb in out:
        raise NoModel("STARTING_QB_IS_LISTED_OUT")
    got = P.Usage(mine).shares(team, day, inp.season, starter=qb)
    if got is None:
        raise NoModel("NO_RECENT_BOX_ROWS")
    sh = got[0]
    gone = sh.index.intersection(out)
    keep = sh.drop(gone)
    for c in ("ra_s", "rec_s"):
        base = keep[c].where(keep.index != qb, 0.0) if c == "ra_s" else keep[c]
        if base.sum() > 0:
            keep[c] += sh[c][gone].sum() * base / base.sum()
    return keep, qb, set(gone)


def simulate(event, *, n, seed, inputs=None, version="v1"):
    now, start = I.utc(event["now_utc"]), event["start_utc"]
    inp = I.load(inputs)
    if not start or I.utc(start) <= now:
        raise NoModel("START_TIME_REQUIRED" if not start else "GAME_ALREADY_STARTED")
    if I.season_of(I.utc(start)) != inp.season:
        raise NoModel("INPUTS_ARE_FOR_ANOTHER_SEASON")
    game, swapped = I.find_game(inp.sched, inp.teams, event)
    if game.start <= now:                       # either clock, the board's or the schedule's
        raise NoModel("GAME_ALREADY_STARTED")
    ids = [int(game.home_id), int(game.away_id)][::-1 if swapped else 1]
    inp.check_dates(now, game.start, ids)
    day = (game.start - pd.Timestamp("2016-01-01", tz="UTC")).total_seconds() / 86400
    r = _pregame(inp, version, int(block_of(day))).loc[game.game_id]
    homes = (False, True) if swapped else (True, False)
    x = dict(s_home=r.x_s[homes[0]], s_away=r.x_s[homes[1]], spp_home=r.x_spp[homes[0]], spp_away=r.x_spp[homes[1]],
             neutral=bool(game.neutral_site), season=inp.season)
    if not np.isfinite([v for k, v in x.items() if k[:2] in ("s_", "sp")]).all():
        raise NoModel("TEAM_RATING_MISSING")
    lineups, asof, why = _lineups(inp, now)
    sides, reasons, used, gone = [], [], [], set()
    for team, home in zip(ids, homes):
        try:
            if why:
                raise NoModel(why)
            sh, qb, off = _side(inp, team, day, lineups.get(team, {}), asof)
            if not np.isfinite(r.loc[home, list(RATES)].to_numpy(float)).all():
                raise NoModel("TEAM_RATING_MISSING")
            sides.append({"rate": r.loc[home], "shares": sh, "qb": qb})
            reasons.append(None)
            gone |= off
            used = [asof]
        except NoModel as e:
            sides.append(None)
            reasons.append(str(e))
    t, pp = inp.tables(version)["tables"], inp.player_params() if any(sides) else {"team": None, "league": None}
    j = X.run_game(t, pp["team"], pp["league"], x, sides, event_id=event["event_id"], n=n, seed=seed,
                   asof_utc=max([inp.through, *used]).isoformat())
    # the simulator stamps v1 and the game's own numbers; the run is also defined by its files
    j.model_version = f"cfb_drive_sim_{version}"
    j.inputs_sha256 = hashlib.sha256(json.dumps([j.model_version, j.inputs_sha256, inp.sha, sorted(gone)]).encode()).hexdigest()
    j.cfb_players = _subjects(inp, event["players"], ids, sides, reasons, gone)
    return j


def _subjects(inp, wanted, ids, sides, reasons, gone):
    """Board name -> the draws' subject, or a NoModel reason."""
    out = {}
    names = [b[(b.pid > 0) & (b.season >= inp.season - 1)].groupby("pid").name.last().map(person) for b in (inp.box[inp.box.team_id == t] for t in ids)]
    for w in wanted:
        if DST.search(w):
            try:
                k = ids.index(int(inp.teams.resolve("team", DST.sub("", w)).rsplit(":", 1)[1]))
                got = reasons[k] or ("HOME_DST", "AWAY_DST")[k]
            except (ValueError, LookupError):
                got = "DST_TEAM_NOT_RECOGNISED"
        else:
            hits = [(k, p) for k in (0, 1) for p in names[k].index[names[k] == person(w)]]
            if len(hits) != 1:
                got = "PLAYER_NAME_FITS_TWO" if hits else next((r for r in reasons if r), "PLAYER_NOT_IN_BOX_ROWS")
            else:
                k, p = hits[0]
                got = reasons[k] or ("PLAYER_LISTED_OUT" if p in gone else str(p) if p in sides[k]["shares"].index else "PLAYER_HAS_NO_RECENT_ROLE")
        out[resolve_player({"player": w})] = got
    return out


def resolve_player(row):
    """The board gives a name before anything is simulated; settle() turns it into the draws' subject."""
    return NAME + ("dst:" if DST.search(row["player"]) else "") + person(DST.sub("", row["player"]))


def settle(draws, market, period, line, player, others):
    if player is not None and player.startswith(NAME):
        got = getattr(draws, "cfb_players", {}).get(player, "PLAYER_NOT_ASKED_FOR")
        if not (got.isdigit() or got in ("HOME_DST", "AWAY_DST")):
            raise NoModel("NO_MODEL:" + got)
        player = got
    return B._settle(draws, market, period, line, player, others)


def _v2(event, *, n, seed, inputs=None):
    return simulate(event, n=n, seed=seed, inputs=inputs, version="v2")


ENGINE = Engine("cfb_drive_sim", ("CFB",), simulate, resolve_player=resolve_player, settler=settle)
ENGINE_V2 = Engine("cfb_drive_sim_v2", ("CFB",), _v2, resolve_player=resolve_player, settler=settle)
