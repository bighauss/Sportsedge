"""Offline tests of the board adapter, the input folder and the results converter. Made-up games under real team
codes, because the board resolves team names. No real data, no real prices."""
import json
import shutil
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from research.nfl_unified import adapter as A
from research.nfl_unified import build_inputs as BI
from research.nfl_unified import build_results as BR
from research.nfl_unified import defense as DF
from research.nfl_unified import drives as D
from research.nfl_unified import players as PL
from research.nfl_unified import synthetic as S
from sportsedge.sim import engines
from sportsedge.sim.draws import NoModel
from sportsedge.validation import forecast_grade as FG
from sportsedge.validation import forecast_log as L
from tools import run_sim_board as T

CODES = ("KC", "DEN", "LV", "LAC")
WEEK, ASOF = 8, datetime(2024, 9, 23, 12, tzinfo=timezone.utc)
NOW, START = datetime(2024, 9, 24, 12, tzinfo=timezone.utc), "2024-09-24T17:00:00Z"
FIRST_LAST = lambda pid: ("Al" + pid.split("-")[1].lower(), "Of" + pid.split("-")[0].lower())  # noqa: E731


def everyone(team):
    r = S.roster(team)
    dfn = [(p, ("DE", "DT", "LB", "CB", "S")[i % 5]) for i, p in enumerate(r["DEF"])]
    return [(r["QB"], "QB"), (r["K"], "K"), *[(p, q) for q in ("RB", "WR", "TE") for p in r[q]], *dfn]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """(nflverse-like folder, cache folder, home code, away code of one week-8 game)."""
    data, cache = tmp_path_factory.mktemp("data"), tmp_path_factory.mktemp("cache")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(S, "TEAMS", CODES)
        pbp = pd.concat([S.season_pbp(y, WEEK) for y in (2022, 2023, 2024)], ignore_index=True)
        dr, pl = D.parse(pbp, frozenset(f"{t}-QB" for t in CODES))
        off, dfn = S.snaps(dr)
    dr.to_parquet(cache / "drives.parquet")
    pl.to_parquet(cache / "plays.parquet")
    PL.player_games(dr, pl, off).to_parquet(cache / "offense.parquet")
    ids = {"game_id": dfn.game_id, "player_id": dfn.player_id}
    DF.player_games(pd.DataFrame({**ids, "sacks": .2, "tackles": 4., "ints": .05}), dfn, pd.DataFrame({**ids, "pressures": 1.})).to_parquet(cache / "defense.parquet")
    side = lambda q: "O" if q in ("RB", "WR", "TE") else "K" if q == "K" else "D"  # noqa: E731
    pd.DataFrame([dict(season=2024, week=WEEK, team=t, gsis_id=p, side=side(q), pos=q, q=False, raw=.95, played=1.)
                  for t in CODES for p, q in everyone(t) if q != "QB"]).to_parquet(cache / "avail.parquet")
    g = pbp.groupby("game_id", sort=False).agg(season=("season", "first"), week=("week", "first"), gameday=("game_date", "first"), away_team=("away_team", "first"),
                                               home_team=("home_team", "first"), away_score=("total_away_score", "last"), home_score=("total_home_score", "last")).reset_index()
    g = g.assign(game_type="REG", gametime="13:00", home_rest=7, away_rest=7, location="Home", roof="outdoors", result="1", total="1", overtime="0", temp="50", wind="5",
                 home_qb_id=g.home_team + "-QB", away_qb_id=g.away_team + "-QB", home_qb_name="x", away_qb_name="x", **{k: "-110" for k in BI.MARKET})
    g.to_csv(data / "games.csv", index=False)
    ro = [dict(week=WEEK, team=t, position=q, gsis_id=p, full_name=" ".join(FIRST_LAST(p)), football_name=FIRST_LAST(p)[0] + "ie", last_name=FIRST_LAST(p)[1])
          for t in CODES for p, q in everyone(t)]
    pd.DataFrame(ro).to_parquet(data / "rw_2024.parquet")
    pd.DataFrame([dict(gsis_id=r["gsis_id"], pfr_id="pfr" + r["gsis_id"]) for r in ro]).to_parquet(data / "players.parquet")
    last = g[(g.season == 2024) & (g.week == WEEK)].iloc[0]
    p = pbp[(pbp.season == 2024) & (pbp.week == WEEK)]
    c = lambda k: p[p[k].notna()]  # noqa: E731
    st = pd.DataFrame({"player_id": sorted({*c("receiver_player_id").receiver_player_id, *c("rusher_player_id").rusher_player_id, *c("passer_player_id").passer_player_id})})
    total = lambda who, what: st.player_id.map(p.groupby(who)[what].sum()).fillna(0.)  # noqa: E731
    st = st.assign(season=2024, week=WEEK, season_type="REG", team=st.player_id.str.split("-").str[0], receiving_yards=total("receiver_player_id", "receiving_yards"),
                   receptions=total("receiver_player_id", "complete_pass"), receiving_tds=total("receiver_player_id", "pass_touchdown"),
                   carries=total("rusher_player_id", "rush_attempt"), rushing_yards=total("rusher_player_id", "rushing_yards"), rushing_tds=total("rusher_player_id", "rush_touchdown"),
                   passing_yards=total("passer_player_id", "passing_yards"), completions=total("passer_player_id", "complete_pass"), attempts=total("passer_player_id", "pass_attempt"))
    st.to_parquet(data / "spw_2024.parquet")
    bench = f"{last.home_team}-D10"                                # rostered, never took a snap
    snap = [dict(game_id=r.game_id, game_type="REG", week=WEEK, pfr_player_id="pfr" + p, offense_snaps=30, defense_snaps=0, st_snaps=0)
            for r in g[(g.season == 2024) & (g.week == WEEK)].itertuples() for t in (r.home_team, r.away_team) for p, _ in everyone(t) if p != bench]
    pd.DataFrame(snap).to_parquet(data / "snaps_2024.parquet")
    scorer = p.receiver_player_id.fillna(p.rusher_player_id)
    p = p.assign(order_sequence=p.play_id, home_score=p.groupby("game_id").total_home_score.transform("last"), away_score=p.groupby("game_id").total_away_score.transform("last"),
                 td_player_id=scorer.where(p.touchdown == 1), two_point_attempt=0., lateral_reception=0., lateral_rush=0.)
    p[BR.PBP].to_parquet(data / "pbp_2024.parquet")
    return data, cache, last.home_team, last.away_team


@pytest.fixture(scope="module")
def built(world, tmp_path_factory):
    out = tmp_path_factory.mktemp("in") / "w8"
    BI.build(world[0], world[1], out, 2024, WEEK, ASOF, slate_from_schedule=True)
    return out


@pytest.fixture
def folder(built, tmp_path):
    return shutil.copytree(built, tmp_path / "w8")


@pytest.fixture
def event(world):
    _, _, h, a = world
    return dict(sport="NFL", event_id=f"{a}@{h}", home=h, away=a, start_utc=START, now_utc=L._iso(NOW), players=[name(h, "WR1"), "Nobody Here"])


def name(team, slot):
    return " ".join(FIRST_LAST(f"{team}-{slot}"))


def go(event, folder, n=300):
    return A.ENGINE.simulate(event, n=n, seed=3, inputs=folder)


def edit(folder, file="slate.json", **kw):
    f = folder / file
    f.write_text(json.dumps({**json.loads(f.read_text()), **kw}))


def test_folder_holds_no_price_result_or_later_game(folder):
    g = pd.read_csv(folder / "games.csv", dtype=str, keep_default_na=False)
    first = json.loads((folder / "manifest.json").read_text())["first_date"]
    assert (g[list(BI.MARKET)] == "").all().all()
    assert (g[g.gameday >= first][list(BI.RESULT)] == "").all().all() and (g[g.gameday < first].home_score != "").all()
    dr, pl = pd.read_parquet(folder / "drives.parquet"), pd.read_parquet(folder / "plays.parquet")
    assert dr.date.max() < first and len(pl) == dr.n_plays.sum()
    assert all(pd.read_parquet(folder / f"{k}.parquet").date.max() < first for k in ("offense", "defense"))
    assert "played" not in pd.read_parquet(folder / "avail.parquet")


def test_engine_answers_the_board_event(event, folder):
    j = go(event, folder)
    h = event["home"]
    assert (j.sport, j.event_id, j.n, j.asof_utc) == ("NFL", event["event_id"], 300, "2024-09-23T12:00:00Z")
    assert j.model_version.endswith("+replay")                     # the source files already held the results
    who = A.resolve_player({"team": h, "player": name(h, "WR1")})
    assert {k[0] for k in j.keys()} == {"HOME", "AWAY", who} and j.has(who, "REC_YDS")
    assert go(event, folder).digest() == j.digest()


def test_result_and_prices_of_the_game_cannot_reach_the_draws(world, event, folder, tmp_path):
    """Rewrite every price and the week's scores in the source: the same folder comes out."""
    data = shutil.copytree(world[0], tmp_path / "data")
    g = pd.read_csv(data / "games.csv", dtype=str, keep_default_na=False)
    g[list(BI.MARKET)] = "777"
    g.loc[(g.season == "2024") & (g.week == str(WEEK)), ["home_score", "away_score"]] = "99"
    g.to_csv(data / "games.csv", index=False)
    m = BI.build(data, world[1], tmp_path / "again", 2024, WEEK, ASOF, slate_from_schedule=True)
    assert m["files"]["games.csv"] == json.loads((folder / "manifest.json").read_text())["files"]["games.csv"]
    assert go(event, tmp_path / "again").digest() == go(event, folder).digest()


def test_bad_inputs_are_refused_by_name(event, folder):
    def why(e=event, f=folder):
        with pytest.raises(NoModel) as x:
            go(e, f)
        return str(x.value)
    h = event["home"]
    good = json.loads((folder / "slate.json").read_text())
    assert why(f=None) == "INPUTS_FOLDER_REQUIRED"
    assert why({**event, "now_utc": "2024-09-23T11:00:00Z"}) == "INPUTS_DATED_AFTER_THE_CLOCK"
    assert why({**event, "now_utc": "2024-09-25T12:00:01Z"}) == "INPUTS_STALE:OLDER_THAN_48_HOURS"
    assert why({**event, "start_utc": "2024-09-26T17:00:00Z"}) == "START_DOES_NOT_MATCH_THE_SCHEDULE"
    assert why({**event, "home": "Springfield"}) == "TEAM_NOT_RECOGNISED"
    assert why({**event, "home": event["away"], "away": h}) == "GAME_NOT_IN_THIS_WEEK_OF_THE_REGULAR_SEASON"
    for change, code in (({"starters": {k: v for k, v in good["starters"].items() if k != h}}, "STARTING_QB_NOT_SUPPLIED:" + h),
                         ({"starters": {**good["starters"], h: "Nobody Here"}}, "STARTING_QB_NOT_ON_ROSTER:" + h),
                         ({"starters": {**good["starters"], h: name(h, "WR1")}}, "STARTER_IS_NOT_A_QB:" + h),
                         ({"out": {h: [name(h, "QB")]}}, "STARTING_QB_LISTED_OUT:" + h),
                         ({"out": {h: ["Nobody Here"]}}, f"OUT_PLAYER_NOT_ON_ROSTER:{h}:Nobody Here"),
                         ({"week": 7}, "SLATE_IS_FOR_ANOTHER_WEEK"), ({"asof_utc": "yesterday"}, "INPUT_TIME_MISSING")):
        edit(folder, **{**good, **change})
        assert why() == code
    edit(folder, **{**good, "out": {}, "asof_utc": good["asof_utc"]})
    with open(folder / "games.csv", "a") as f:
        f.write("\n")
    edit(folder, source="changed file")                            # the slate text is part of the cache key
    assert why() == "INPUT_CHANGED:games.csv"
    (folder / "slate.json").unlink()
    assert why() == "INPUT_MISSING:slate.json"


def test_missing_earlier_game_is_stale(world, event, tmp_path):
    cache = shutil.copytree(world[1], tmp_path / "cache")
    dr = pd.read_parquet(cache / "drives.parquet")
    last = dr[dr.date < "2024-09-24"].game_id.iat[-1]
    cut = int(np.flatnonzero(dr.game_id == last)[0])
    dr.iloc[:cut].to_parquet(cache / "drives.parquet")
    BI.build(world[0], cache, tmp_path / "in", 2024, WEEK, ASOF, slate_from_schedule=True)
    with pytest.raises(NoModel, match="INPUT_STALE:1_EARLIER_GAMES_MISSING"):
        go(event, tmp_path / "in")


def test_a_player_listed_out_is_not_projected(event, folder):
    edit(folder, out={event["home"]: [name(event["home"], "WR1")]})
    assert {k[0] for k in go(event, folder).keys()} == {"HOME", "AWAY"}


def test_asof_after_the_build_and_an_existing_folder_are_refused(world, folder, tmp_path):
    with pytest.raises(BI.Refused, match="ASOF_IN_THE_FUTURE"):
        BI.build(*world[:2], tmp_path / "x", 2024, WEEK, datetime(2999, 1, 1, tzinfo=timezone.utc))
    with pytest.raises(FileExistsError):
        BI.build(*world[:2], folder, 2024, WEEK, ASOF)


def test_board_to_log_to_grade(world, event, folder, tmp_path, monkeypatch):
    data, _, h, a = world
    monkeypatch.setitem(engines.ENGINES, "nfl_unified", "research.nfl_unified.adapter:ENGINE")
    nick = "Alwr1ie " + FIRST_LAST(f"{h}-WR1")[1]                  # the same man under his other spelling
    games = f"home,away,market,period,side,line,price_a,price_b\n{h},{a},spread,FG,home,-2.5,-110,-110\n{h},{a},total,FG,,41.5,-110,-110\n"
    props = "player,team,market,line,price_over,price_under,period\n" + "".join(f"{p},{h},{m},{x},-110,-110,FG\n" for p, m, x in (
        (name(h, "WR1"), "Receiving Yards", 40.5), (nick, "Receiving Yards", 39.5), (name(h, "D10"), "Sacks", 0.75), ("Nobody Here", "Receptions", 1.5),
        (name(h, "D0"), "Sacks", 0.25)))
    rows = T.load_board("NFL", games.encode(), props.encode(), starts={event["event_id"]: START}, captured_utc="2024-09-24T11:00:00Z")
    out = T.run(rows, sport="NFL", engine="nfl_unified", book="DraftKings", log=tmp_path / "log.sqlite3", n=400, seed=3, inputs=folder, now=NOW)
    c = out["receipt"]["counts"]
    assert (c["PRICED"], c["NO_MODEL"]) == (6, 1), out["receipt"]["reasons"]
    assert out["receipt"]["official_model_weight"] == 0 and out["receipt"]["approved_stake_u"] == 0
    ev = BR.logged_events(tmp_path / "log.sqlite3")
    doc, left = BR.build(data, 2024, WEEK, ev, datetime(2024, 9, 25, tzinfo=timezone.utc))
    assert left == [] and doc["origin"] == "NFLVERSE"
    (tmp_path / "r.json").write_text(json.dumps(doc, allow_nan=False))
    src = FG.load_results(tmp_path / "r.json")
    g = FG.grade(tmp_path / "log.sqlite3", [src])
    assert g["counts"] == {"HELD:SECOND_SOURCE_MISSING": 12}       # one origin never settles anything
    got = {(d["player"] or d["market"], d["line"]): FG._settle(d, src)[0] for _, d in L.read(tmp_path / "log.sqlite3")
           if d["kind"] == "FORECAST" and not d["side_index"]}
    st = pd.read_parquet(data / "spw_2024.parquet").set_index("player_id")
    yards = st.receiving_yards.get(f"{h}-WR1", 0.)
    assert got[(name(h, "WR1"), 40.5)].graded_value == got[(nick, 39.5)].graded_value == yards
    assert got[(name(h, "D10"), 0.75)].result == "VOID"             # rostered, no snap
    assert got[(name(h, "D0"), 0.25)].result == "L" and got[(name(h, "D0"), 0.25)].graded_value == 0
    e = doc["events"][0]
    assert got[("TOTAL", 41.5)].graded_value == e["home_score"] + e["away_score"] == sum(e["home_periods"]) + sum(e["away_periods"])


def test_nobody_is_called_absent_without_named_snap_counts(world, event, tmp_path):
    data = shutil.copytree(world[0], tmp_path / "data")
    s = pd.read_parquet(data / "snaps_2024.parquet")
    s.loc[s.index[0], "pfr_player_id"] = "unknown"
    s.to_parquet(data / "snaps_2024.parquet")
    e = [{**{k: event[k] for k in ("event_id", "home", "away", "start_utc")}, "player_ids": set()}]
    doc, _ = BR.build(data, 2024, WEEK, e, datetime(2024, 9, 25, tzinfo=timezone.utc))
    assert all(p["participated"] for p in doc["events"][0]["players"].values())
    assert f"{event['home']}-D10" not in doc["events"][0]["players"]
