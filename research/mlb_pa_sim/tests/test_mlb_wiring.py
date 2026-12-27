"""Offline tests for the saved daily state, the board adapter and the results converter. Synthetic games only."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research.mlb_pa_sim import adapter, day_files, etl, forecast, sim, state
from research.mlb_pa_sim.tests.test_mlb_pa_sim import tables
from research.mlb_pa_sim.tests.test_statcast_and_board import season
from sportsedge.sim import engines
from sportsedge.sim.draws import NoModel
from sportsedge.validation import forecast_grade as G
from tools import run_sim_board as RB

TEAMS = {"10": "Boston Red Sox", "20": "Pittsburgh Pirates"}
START, NOW = "2023-04-06T23:00:00Z", datetime(2023, 4, 6, 22, 0, tzinfo=timezone.utc)
BETA = np.zeros((sim.CATS, 11))


def dated():
    fr, shift = season(), state.day("2023-04-01") - 100
    for d, cols in ((fr.pa, ("day", "known")), (fr.games, ("day", "known"))):
        for c in cols:
            d[c] += shift
    return fr


def side(d, top):
    ids = d[d.top == top].batter.tolist()[:9]
    sp, cat = int(d[d.top != top].pitcher.iloc[0]), int(d[d.top != top].fielder_2.iloc[0])
    return {"lineup": [{"id": int(i), "name": f"Bat {chr(97 + int(i) % 100)}{'x' if top else 'y'}"} for i in ids],
            "starter": {"id": sp, "name": f"Arm {'x' if top else 'y'}"}, "catcher_id": cat}


@pytest.fixture(scope="module")
def whole():
    fr = dated()
    return fr, list(forecast.build_inputs(fr, [2023], None, BETA))[-1][1]


@pytest.fixture
def folder(tmp_path, whole):
    """Inputs for the sixth game, with a state that has seen the first five only."""
    fr = dated()
    d = fr.pa[fr.pa.game_pk == 5]
    g = {"game_pk": 5, "home_team_id": 20, "away_team_id": 10, "venue_id": 3, "start_utc": START, "game_type": "R",
         "umpire_id": 7, "lineup_basis": "POSTED", "captured_utc": "2023-04-06T20:00:00Z", "away": side(d, True), "home": side(d, False)}
    fr.pa = fr.pa[fr.pa.game_pk < 5]
    W = state.walk(fr, None, BETA)
    state.save(tmp_path / "state.npz", W, tables(), {"season": 2023, "through": "2023-04-05", "asof_utc": "2023-04-06T03:00:00Z",
                                                      "teams": TEAMS, "rate_cfg": None, "league_tau": 80.0})
    put(tmp_path, g)
    return tmp_path, g


def put(path, g, **kw):
    g = {**g, **kw}
    (path / "games.json").write_text(json.dumps({"schema": adapter.SCHEMA, "games": [g]}))
    return g


def event(**kw):
    return {"sport": "MLB", "event_id": "e1", "home": "PIT Pirates", "away": "BOS Red Sox", "start_utc": START,
            "now_utc": "2023-04-06T22:00:00Z", "players": ["Bat ax", "Arm y", "Nobody Here"], **kw}


def refused(ev, path):
    with pytest.raises(NoModel) as x:
        adapter.simulate(ev, n=50, seed=1, inputs=path)
    return str(x.value).removeprefix("NO_MODEL:")


def test_saved_state_gives_the_same_game_as_the_full_walk(folder, whole):
    got = adapter.game_input(event(), folder[0])[0]
    want = whole[1]
    for f in ("p", "rel_w", "sp_pitches"):
        assert np.array_equal(getattr(got, f), getattr(want, f)), f
    assert (got.lineup, got.starters) == (want.lineup, want.starters)


def test_draws_carry_the_event_the_newest_input_and_only_matched_names(folder):
    d = adapter.simulate(event(), n=400, seed=3, inputs=folder[0])
    assert (d.sport, d.event_id, d.n, d.model_version) == ("MLB", "e1", 400, sim.MODEL_VERSION)
    assert d.asof_utc.startswith("2023-04-06T20:00:00")                 # the lineup, newer than the state
    hitter = str(folder[1]["away"]["lineup"][0]["id"])
    named = {k[0] for k in d.keys()}
    assert "name:" + adapter.person("Bat ax") in named and "name:" + adapter.person("Nobody Here") not in named
    assert (d.col("name:" + adapter.person("Bat ax"), "HITS") == d.col(hitter, "HITS")).all()
    assert d.digest() == adapter.simulate(event(), n=400, seed=3, inputs=folder[0]).digest()


def test_a_name_two_starters_share_reaches_neither(folder):
    path, g = folder
    g["home"]["lineup"][4]["name"] = "Bat ax"
    put(path, g)
    d = adapter.simulate(event(), n=50, seed=3, inputs=path)
    assert "name:" + adapter.person("Bat ax") not in {k[0] for k in d.keys()}


def test_every_bad_input_is_refused_by_name(folder):
    path, g = folder
    old = lambda s, **kw: {**g[s], **kw}
    for kw, why in (({"lineup_basis": None}, "LINEUP_BASIS_REQUIRED"),
                    ({"captured_utc": "2023-04-06T23:00:00Z"}, "LINEUP_CAPTURED_AFTER_START"),
                    ({"captured_utc": "2023-04-06T22:30:00Z"}, "LINEUP_FROM_THE_FUTURE"),
                    ({"captured_utc": "2023-04-05T20:00:00Z"}, "LINEUP_STALE"),
                    ({"captured_utc": None}, "LINEUP_CAPTURE_TIME_REQUIRED"),
                    ({"game_type": "S"}, "ONLY_REGULAR_SEASON_GAMES_ARE_COVERED"),
                    ({"venue_id": 99}, "VENUE_NOT_IN_STATE:99"),
                    ({"start_utc": "2023-04-06T20:00:00Z"}, "GAME_NOT_IN_INPUTS"),
                    ({"home_team_id": 10, "away_team_id": 20}, "HOME_AWAY_REVERSED"),
                    ({"away": old("away", lineup=g["away"]["lineup"][:8])}, "LINEUP_MISSING:AWAY"),
                    ({"away": old("away", lineup=g["away"]["lineup"][:8] * 2)}, "LINEUP_MISSING:AWAY"),
                    ({"away": old("away", lineup=[*g["away"]["lineup"][:8], g["away"]["lineup"][0]])}, "LINEUP_REPEATS_A_PLAYER:AWAY"),
                    ({"home": old("home", starter={})}, "STARTER_MISSING:HOME"),
                    ({"home": old("home", catcher_id=1050)}, "CATCHER_NOT_IN_LINEUP:HOME"),
                    ({"home": old("home", starter={"id": 777})}, "PLAYER_NOT_IN_STATE:HOME:777")):
        put(path, g, **kw)
        assert refused(event(), path) == why
    put(path, {k: v for k, v in g.items() if k != "umpire_id"})
    assert refused(event(), path) == "UMPIRE_ID_OR_NULL_REQUIRED"
    put(path, g)
    assert refused(event(home="Pirates Bay"), path) == "TEAM_NOT_IDENTIFIED:Pirates Bay"
    assert refused(event(start_utc="2023-04-08T23:00:00Z"), path) == "GAME_NOT_IN_INPUTS"
    assert refused(event(now_utc="2023-04-06T02:00:00Z"), path) == "STATE_FROM_THE_FUTURE"
    put(path, g, start_utc="2023-04-07T23:00:00Z", captured_utc="2023-04-07T20:00:00Z")
    late = event(start_utc="2023-04-07T23:00:00Z", now_utc="2023-04-07T22:00:00Z")
    assert refused(late, path).startswith("STATE_STALE:THROUGH_2023-04-05")
    put(path, g, start_utc="2023-04-05T23:00:00Z", captured_utc="2023-04-05T20:00:00Z")
    assert refused(event(start_utc="2023-04-05T23:00:00Z"), path).startswith("STATE_NOT_BEFORE_THE_GAME")
    assert refused(event(), None) == "INPUTS_FOLDER_REQUIRED"
    (path / "games.json").write_text("[]")
    assert refused(event(), path) == "GAMES_FILE_UNREADABLE"
    (path / "state.npz").write_bytes(b"not a state")
    assert refused(event(), path) == "STATE_FILE_UNREADABLE"
    (path / "state.npz").unlink()
    assert refused(event(), path) == "STATE_FILE_MISSING"


def test_a_debut_needs_saying_so_and_a_replay_is_marked(folder):
    path, g = folder
    g["home"]["starter"] = {"id": 777, "name": "New Arm", "no_history": True}
    put(path, g)
    assert adapter.simulate(event(), n=50, seed=1, inputs=path).col("777", "PITCHER_OUTS").max() > 0
    put(path, g, lineup_basis=adapter.REPLAY, captured_utc=None)
    d = adapter.simulate(event(), n=50, seed=1, inputs=path)
    assert d.model_version.endswith("+REPLAY") and d.asof_utc.startswith("2023-04-06T22:00:00")


def test_state_build_refuses_unfinished_or_missing_days(tmp_path):
    (tmp_path / "derived").mkdir()
    s = pd.DataFrame({"game_pk": [1, 2], "game_date": ["2023-04-01", "2023-04-02"], "game_type": "R",
                      "abstract_state": ["Final", "Live"], "detailed_state": ["Final", "In Progress"]})
    s.to_parquet(tmp_path / "mlb_schedule_2023.parquet")
    pd.DataFrame({"game_pk": [9]}).to_parquet(tmp_path / "derived" / "games_2023.parquet")
    for day, why in (("2023-04-03", "SCHEDULE_ENDS_2023-04-02"), ("2023-04-02", "RESULTS_NOT_FINAL:1"),
                     ("2023-04-01", "DERIVED_TABLES_BEHIND:1"), ("2023-03-01", "NO_GAME_THIS_SEASON_YET")):
        with pytest.raises(state.StateError, match=why):
            state.check_data(tmp_path, 2023, day)


def test_a_suspended_game_does_not_block_the_days_after_it(tmp_path):
    """Regression: one suspended game stopped every state build until it was resumed, sometimes two months later."""
    (tmp_path / "derived").mkdir()
    s = pd.DataFrame({"game_pk": [1, 2, 3], "game_date": ["2023-04-01", "2023-04-01", "2023-04-02"], "game_type": "R",
                      "abstract_state": ["Final", "Live", "Final"], "detailed_state": ["Final", "Suspended: Rain", "Final"]})
    s.to_parquet(tmp_path / "mlb_schedule_2023.parquet")
    pd.DataFrame({"game_pk": [1, 3]}).to_parquet(tmp_path / "derived" / "games_2023.parquet")
    state.check_data(tmp_path, 2023, "2023-04-02")


def test_a_resumed_game_keeps_the_day_it_started():
    """Regression: the schedule lists a resumed game twice and the later row won, so game 746942 of 2024, begun on
    June 26, was forecast from everything known on August 25."""
    s = pd.DataFrame({"game_pk": [1, 1, 2, 2, 3], "game_date": ["2024-08-26", "2024-06-26", "2024-05-01", "2024-05-02", "2024-05-03"],
                      "detailed_state": ["Final", "Final", "Postponed", "Final", "Suspended: Rain"]})
    got = etl.played_games(s).set_index("game_pk").game_date.to_dict()
    assert got == {1: "2024-06-26", 2: "2024-05-02"}


def test_swapped_or_shared_starters_and_odd_ids_are_refused(folder):
    """Regression: the two starters written under the wrong club gave a normal-looking forecast."""
    path, g = folder
    put(path, g, home={**g["home"], "starter": g["away"]["starter"]}, away={**g["away"], "starter": g["home"]["starter"]})
    assert refused(event(), path) == "STARTERS_SWAPPED"
    put(path, g, home={**g["home"], "starter": g["away"]["starter"]})
    assert refused(event(), path) == "PLAYER_ON_BOTH_TEAMS"
    put(path, g, home={**g["home"], "starter": g["away"]["lineup"][0]})
    assert refused(event(), path) == "PLAYER_ON_BOTH_TEAMS"
    for bad in ("7", 7.5, True, -3, "abc"):
        put(path, g, umpire_id=bad)
        assert refused(event(), path) == "UMPIRE_ID_OR_NULL_REQUIRED"
    for bad in ([1] * 9, {}, "x"):
        put(path, g, home={**g["home"], "lineup": bad})
        assert refused(event(), path) == "LINEUP_MISSING:HOME"
    put(path, g, home={**g["home"], "starter": "Joe"})
    assert refused(event(), path) == "STARTER_MISSING:HOME"
    put(path, g, umpire_id=None)
    adapter.simulate(event(), n=20, seed=1, inputs=path)


# -- board to graded log ---------------------------------------------------------------------------
@pytest.fixture
def played(monkeypatch):
    """One finished game: only home runs score, one run each. Returns (frame, converter output)."""
    fr = season()
    pa = fr.pa[fr.pa.game_pk == 5].reset_index(drop=True)
    pa.loc[pa.index[-1], "cls"] = etl.HR                 # the home side ends one run ahead
    pa["rbi"] = pa.runs = (pa.cls == etl.HR).astype(int)
    pa["outs0"], pa["outs2"] = 0, pa.cls.isin((0, 7, 8)).astype(int)
    pa["away_post"], pa["home_post"] = (pa.runs * pa.top).cumsum(), (pa.runs * ~pa.top).cumsum()
    a, h = int(pa.away_post.iloc[-1]), int(pa.home_post.iloc[-1])
    assert a != h
    runs = pa[pa.runs > 0].groupby("batter").size()
    fr = SimpleNamespace(pa=pa, games=fr.games, scored=pd.DataFrame({"game_pk": 5, "runner_id": runs.index, "runs": runs.values}),
                         er=pd.DataFrame({"game_pk": [5], "pitcher": [2050], "er": [2]}))
    sched = pd.DataFrame([dict(game_pk=5, game_date="2023-04-06", game_type="R", game_datetime=START, home_team_name="PIT Pirates",
                               away_team_name="BOS Red Sox", detailed_state="Final", away_score=a, home_score=h)])
    monkeypatch.setattr(day_files.frame, "load", lambda *x, **k: fr)
    monkeypatch.setattr(day_files.pd, "read_parquet", lambda *x, **k: sched)
    monkeypatch.setattr(day_files, "names", lambda *x: {(5, 1000): "Bat ax", (5, 1001): "Same Name", (5, 1002): "Same Name"})
    return pa, sched


def test_results_match_a_plain_count(played):
    pa, _ = played
    doc = day_files.results("x", "2023-04-06", "2023-04-07T12:00:00Z")
    e = doc["events"][0]
    assert doc["origin"] == "MLB_STATSAPI" and e["status"] == "final" and len(e["innings"]) == 9
    assert [sum(i[k] for i in e["innings"]) for k in (0, 1)] == [e["away_score"], e["home_score"]]
    mine = pa[pa.batter == 1000]
    hits = int(mine.cls.between(3, 6).sum())
    box = e["players"]["1000"]
    assert (box["hits"], box["walks"], box["home_runs"], box["started"]) == (hits, (mine.cls == 1).sum(), (mine.cls == 6).sum(), True)
    assert box["total_bases"] == int((mine.cls.map({3: 1, 4: 2, 5: 3, 6: 4}).fillna(0)).sum())
    faced = pa[pa.pitcher == 2050]
    arm = e["players"]["2050"]
    assert (arm["pitcher_k"], arm["pitcher_bb"], arm["pitcher_er"]) == ((faced.cls == 0).sum(), (faced.cls == 1).sum(), 2)
    assert e["players"][adapter.name_key("Bat ax")] == box and adapter.name_key("Same Name") not in e["players"]


def test_results_that_do_not_add_up_are_refused(played):
    played[1]["home_score"] += 1
    with pytest.raises(SystemExit, match="PLAYS_DISAGREE_WITH_SCHEDULE_SCORE"):
        day_files.results("x", "2023-04-06", "2023-04-07T12:00:00Z")


def test_board_to_graded_log(folder, played, monkeypatch, tmp_path):
    """Made-up prices. One feed leaves every row HELD; a second origin with the same numbers settles them."""
    monkeypatch.setitem(engines.ENGINES, "mlb_pa", "research.mlb_pa_sim.adapter:ENGINE")
    base = "MLB,BOS Red Sox,PIT Pirates,{},{},-110,-110,FG,{},{},2023-04-06T23:00:00Z,2023-04-06T21:00:00Z\n"
    csv = "sport,away,home,market,line,price_a,price_b,period,player,player_id,tip_utc,captured_utc\n" + "".join(
        base.format(*x) for x in (("ML", "", "", ""), ("TOTAL", "7.5", "", ""), ("hits", "0.5", "Bat ax", ""),
                                  ("pitcher strikeouts", "4.5", "Arm x", "1050"), ("hits", "0.5", "Nobody Here", ""),
                                  ("stolen_bases", "0.5", "Bat ax", "")))
    log = tmp_path / "PRIVATE_log.sqlite3"
    out = RB.run(RB.load_board("MLB", csv.encode()), sport="MLB", engine="mlb_pa", book="DraftKings", log=log, n=500,
                 inputs=folder[0], now=NOW)
    assert out["receipt"]["counts"] == {"PRICED": 4, "NO_MODEL": 2, "NO_PRICE": 0, "WITHHELD": 0}
    assert out["receipt"]["log"]["forecasts_added"] == 8 and out["receipt"]["official_counted"] == 0
    doc = day_files.results("x", "2023-04-06", "2023-04-07T12:00:00Z")
    files = []
    for origin in ("MLB_STATSAPI", "TEST_SECOND_ORIGIN"):
        files.append(tmp_path / f"{origin}.json")
        files[-1].write_text(json.dumps({**doc, "origin": origin}))
    later = datetime(2023, 4, 8, tzinfo=timezone.utc)
    assert G.grade(log, [G.load_results(files[0])], now=later)["counts"] == {"HELD:SECOND_SOURCE_MISSING": 8}
    assert G.grade(log, [G.load_results(f) for f in files], now=later)["counts"] == {"SETTLED": 8}
