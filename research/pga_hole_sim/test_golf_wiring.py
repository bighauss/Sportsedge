"""Golf inputs file, board rows and the runner, end to end. Every golfer, score and price here is MADE UP."""
from datetime import datetime, timezone
import copy
import json

import numpy as np
import pandas as pd
import pytest

from research.pga_hole_sim import adapter, golf_board, synthetic
from research.pga_hole_sim.engine import COMPLETED, UNOFFICIAL
from sportsedge.sim import engines
from sportsedge.sim.draws import NoModel
from sportsedge.validation import forecast_grade as G, forecast_log as L, forecast_report as R
from tools import run_sim_board as RB

START, SEEN, NOW = "2020-10-08T11:00:00Z", "2020-10-07T15:00:00Z", datetime(2020, 10, 7, 20, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def world():
    return synthetic.seasons(n_events=40, n_players=80, field=48, cut_top=20, n_courses=8, seed=5)


@pytest.fixture
def folder(tmp_path, world):
    rounds, events = world[0], world[1]
    last = events.iloc[-1]
    old = rounds.assign(event_end=rounds.event_end - pd.Timedelta(days=3))     # newest: Sunday Oct 4 2020; the event is the week after
    old.drop(columns="wave").to_csv(tmp_path / "rounds.csv", index=False)
    ids = sorted(rounds[rounds.event_id == last.event_id].player_id.unique())
    tee = lambda day, late: f"2020-10-{day:02d}T{17 if late else 11}:00:00Z"
    doc = {"schema": adapter.SCHEMA, "synthetic": True, "source": "made up", "event_id": "syn", "course_id": "c3", "start_utc": START,
           "captured_utc": SEEN, "history_source": "research/pga_hole_sim/synthetic.py", "history_captured_utc": "2020-10-06T00:00:00Z",
           "pars": [4, 4, 3, 5, 4, 4, 3, 4, 5, 4, 4, 3, 5, 4, 4, 3, 4, 5], "hole_over_par": None, "rounds": 4,
           "cuts": [{"after_round": 2, "top": 20, "within": None}], "playoff": {"format": "SUDDEN_DEATH", "hole": 18},
           "p_no_start": 0.0, "p_wd_round": 0.0,
           "field": [{"player_id": p, "name": f"Golfer {p}", "tee_utc": {"R1": tee(8, i % 2), "R2": tee(9, 1 - i % 2)}} for i, p in enumerate(ids)]}
    return tmp_path, doc


def put(path, doc, **kw):
    (path / "event.json").write_text(json.dumps({**doc, **kw}))


def ask(path, engine=adapter.ENGINE_SYNTHETIC, n=300, **kw):
    ev = {"sport": "PGA", "event_id": "syn", "home": "", "away": "", "start_utc": START, "now_utc": "2020-10-07T20:00:00Z", "players": [], **kw}
    return engine.simulate(ev, n=n, seed=4, inputs=path)


def refused(path, **kw):
    with pytest.raises(NoModel) as x:
        ask(path, **kw)
    return str(x.value).removeprefix("NO_MODEL:")


def test_draws_follow_the_event_file(folder):
    path, doc = folder
    put(path, doc)
    d = ask(path)
    assert (d.sport, d.event_id, d.asof_utc, len(d.player_ids)) == ("PGA", "syn", SEEN, 48) and d.model_version.endswith("+SYNTHETIC")
    assert d.digest() == ask(path).digest() and not d.unseen
    made = np.stack([d.col(p, "MADE_CUT") for p in d.player_ids]).sum(0)
    assert made.min() >= 20 and made.max() < 48
    put(path, doc, field=doc["field"][::-1])
    assert ask(path).digest() == d.digest()                                 # field order does not matter
    put(path, doc, cuts=[])
    assert not ask(path).has_cut
    put(path, doc, rounds=3)
    assert ask(path).rounds == 3
    put(path, doc, field=[{**g, "tee_utc": None} for g in doc["field"]])   # tee times not announced yet
    assert ask(path).digest() != d.digest()


def test_waves_come_from_tee_times(folder):
    doc = folder[1]
    w = adapter.waves(doc, adapter._utc(START, "x"))
    assert [w[g["player_id"]] for g in doc["field"][:2]] == [(0, 1, 0, 0), (1, 0, 0, 0)]


def test_every_bad_or_missing_input_is_refused_by_name(folder):
    path, doc = folder
    f = doc["field"]
    for kw, why in (({"synthetic": None}, "SYNTHETIC_TRUE_OR_FALSE_REQUIRED"), ({"synthetic": False}, "SYNTHETIC_ENGINE_TAKES_MADE_UP_INPUT_ONLY"),
                    ({"cuts": None}, "CUT_RULE_REQUIRED"), ({"cuts": [{"after_round": 2, "top": 65}]}, "CUT_RULE_INCOMPLETE"),
                    ({"cuts": [{"after_round": 4, "top": 65, "within": None}]}, "INPUT_REFUSED:INVALID_CUT"),
                    ({"playoff": None}, "PLAYOFF_RULE_REQUIRED"), ({"playoff": {"format": "AGGREGATE_3"}}, "PLAYOFF_FORMAT_NOT_COVERED"),
                    ({"playoff": {"format": "SUDDEN_DEATH"}}, "PLAYOFF_HOLE_REQUIRED"), ({"rounds": None}, "INPUT_REFUSED:ROUNDS_INVALID"),
                    ({"p_wd_round": None}, "P_WD_ROUND_REQUIRED"), ({"p_no_start": True}, "P_NO_START_REQUIRED"),
                    ({"pars": [4] * 17}, "PARS_REQUIRED_18"), ({"hole_over_par": [0.1]}, "HOLE_OVER_PAR_NEEDS_18"),
                    ({"field": f + f[:1]}, "DUPLICATE_PLAYER"), ({"field": []}, "FIELD_REQUIRED"),
                    ({"field": [{**f[0], "tee_utc": None}, *f[1:]]}, "TEE_TIMES_FOR_PART_OF_THE_FIELD"),
                    ({"field": [{**g, "tee_utc": {"R1": "2020-10-08T14:00:00Z", "R2": "2020-10-09T14:00:00Z"}} for g in f]}, "FIRST_TEE_TIME_IS_NOT_THE_START"),
                    ({"field": f + [{"player_id": f"new{i}", "name": f"New {i}", "tee_utc": f[0]["tee_utc"]} for i in range(20)]}, "NO_HISTORY_FOR_20_OF_68_GOLFERS"),
                    ({"event_id": "other"}, "EVENT_NOT_IN_INPUTS"), ({"start_utc": "2020-10-09T11:00:00Z"}, "START_DOES_NOT_MATCH_INPUTS"),
                    ({"captured_utc": "2020-10-07T21:00:00Z"}, "INPUT_FROM_THE_FUTURE"), ({"captured_utc": "2020-09-20T00:00:00Z"}, "FIELD_STALE"),
                    ({"history_captured_utc": "2020-10-01T00:00:00Z"}, "ROUND_HISTORY_FROM_THE_FUTURE"), ({"history_source": ""}, "HISTORY_SOURCE_REQUIRED")):
        put(path, doc, **kw)
        assert refused(path) == why, kw
    put(path, doc)
    assert refused(path, engine=adapter.ENGINE) == "SYNTHETIC_INPUT_NEEDS_THE_SYNTHETIC_ENGINE"
    d = pd.read_csv(path / "rounds.csv")
    d[d.event_end < "2020-07-01"].to_csv(path / "rounds.csv", index=False)
    assert refused(path) == "ROUND_HISTORY_STALE"
    d.assign(event_end=d.event_end.replace(d.event_end.max(), "2020-10-08")).to_csv(path / "rounds.csv", index=False)
    put(path, doc, start_utc=START, history_captured_utc="2020-10-08T01:00:00Z")
    assert refused(path, now_utc="2020-10-08T02:00:00Z") == "ROUND_HISTORY_REACHES_THE_EVENT"
    d.drop(columns="strokes").to_csv(path / "rounds.csv", index=False)
    put(path, doc)
    assert refused(path) == "ROUND_HISTORY_INVALID:MISSING_COLUMNS:strokes"
    (path / "rounds.csv").unlink()
    assert refused(path) == "ROUND_HISTORY_MISSING"
    (path / "event.json").write_text('{"p_no_start": NaN}')
    assert refused(path) == "EVENT_FILE_UNREADABLE"


def board(doc):
    a, b, c, e = (g["name"] for g in doc["field"][:4])
    o = lambda n, odds, line=None: {"name": n, "odds": odds, "line": line}
    return {"book": "DraftKings", "captured_utc": SEEN, "event_id": "syn", "start_utc": START, "markets": [
        {"name": "Winner", "outcomes": [o(a, "+900"), o(b, "+2500"), o("Not Playing", "+5000")]},
        {"name": "Top 10 Finish", "outcomes": [o(a, "\u2212110")]},
        {"name": "Top 10 Finish (Inc. Ties)", "outcomes": [o(a, "-130")]},
        {"name": "To Make The Cut", "outcomes": [o(a, "-250"), o(b, "-150")]},
        {"name": "To Miss The Cut", "outcomes": [o(a, "+190"), o(c, "+140")]},
        {"name": "1st Round Leader", "outcomes": [o(a, "+3000")]},
        {"name": "Tournament Matchups", "outcomes": [o(a, "-120"), o(b, "+100")]},
        {"name": "Tournament Matchups", "outcomes": [o(a, "-110"), o(b, "+105"), o("Tie", "+1800")]},
        {"name": "Round 1 Matchups", "outcomes": [o(c, "-110"), o(e, "-110")]},
        {"name": "Round 1 3-Balls", "outcomes": [o(a, "+150"), o(b, "+170"), o(c, "+190")]},
        {"name": f"Round 1 Score - {a}", "outcomes": [o("Over", "-115", 70.5), o("Under", "-105", 70.5)]},
        {"name": f"Round 1 Birdies or Better - {a}", "outcomes": [o("Over", "-115", 3.5), o("Under", "-105", 3.5)]}]}


def test_board_rows_keep_every_line_offered(folder):
    doc = folder[1]
    rs = golf_board.rows(board(doc), adapter.golfer_ids(doc))
    assert len(rs) == 19
    by = lambda m: [r for r in rs if r["market"] == m]
    ids = [g["player_id"] for g in doc["field"]]
    assert [r["player_id"] for r in by("outright")] == [ids[0], ids[1], ""] and by("top_10")[0]["price_a"] == "-110"
    cut = {r["player_id"]: (r["price_a"], r["price_b"]) for r in by("make_cut")}
    assert cut == {ids[0]: ("-250", "+190"), ids[1]: ("-150", ""), ids[2]: ("", "+140")}
    assert [(r["opponents"], r["period"]) for r in by("matchup")] == [(ids[1], "FG"), (ids[3], "R1")]
    assert [r["opponents"] for r in by("three_ball")] == [f"{ids[1]}|{ids[2]}", f"{ids[0]}|{ids[2]}", f"{ids[0]}|{ids[1]}"]
    assert (by("round_strokes")[0]["line"], by("round_strokes")[0]["period"]) == (70.5, "R1")
    twins = copy.deepcopy(doc)
    twins["field"][1]["name"] = twins["field"][0]["name"]
    assert golf_board.rows(board(doc), adapter.golfer_ids(twins))[0]["player_id"] == ""
    bad = board(doc)
    bad["markets"][-1]["outcomes"].pop()
    with pytest.raises(ValueError, match="OVER_UNDER_INCOMPLETE"):
        golf_board.rows(bad, adapter.golfer_ids(doc))


def results(d, i, origin):
    """One simulated draw written as if it were the finished event."""
    g = lambda p, s, per="FG": int(d.col(p, s, per)[i])
    rounds = ("R1", "R2", "R3", "R4")
    field = {p: {"started": bool(g(p, "STARTED")), "made_cut": bool(g(p, "MADE_CUT")), "completed_rounds": g(p, "ROUNDS"),
                 "finish": g(p, "FINISH") if g(p, "FINISH") < UNOFFICIAL else None, "total_strokes": g(p, "STROKES"),
                 "rounds": {r: g(p, "STROKES", r) for r in rounds if g(p, "ROUND_STATE", r) == COMPLETED},
                 "withdrawn": any(g(p, "ROUND_STATE", r) == 1 for r in rounds)} for p in d.player_ids}
    return {"schema": G.SCHEMA, "name": "MADE UP", "origin": origin, "captured_utc": "2020-10-12T12:00:00Z", "events": [
        {"sport": "PGA", "event_id": "syn", "start_utc": START, "status": "final", "holes_completed": 72, "official_result": True,
         "field_complete": True, "playoff_held": any(g(p, "PLAYOFF") for p in d.player_ids), "field": field}]}


def test_made_up_board_to_graded_report(folder, tmp_path, monkeypatch):
    path, doc = folder
    put(path, doc)
    monkeypatch.setitem(engines.ENGINES, "pga_hole_synthetic", "research.pga_hole_sim.adapter:ENGINE_SYNTHETIC")
    csv = golf_board.to_csv(golf_board.rows(board(doc), adapter.golfer_ids(doc)))
    log = tmp_path / "PRIVATE.sqlite3"
    out = RB.run(RB.load_board("PGA", csv.encode()), sport="PGA", engine="pga_hole_synthetic", book="DraftKings", log=log, n=2000,
                 inputs=path, now=NOW)
    r = out["receipt"]
    # NO_MODEL: no golfer of that name. NO_PRICE: (Inc. Ties), three rows with a tie option, one lone "miss the cut" price.
    assert r["counts"] == {"PRICED": 13, "NO_MODEL": 1, "NO_PRICE": 5, "WITHHELD": 0}
    assert r["synthetic"] is True and r["official_counted"] == 0 and "MADE-UP NUMBERS" in out["card"]
    truth = ask(path, n=40)
    files = []
    for origin in ("MADE_UP_A", "MADE_UP_B"):
        files.append(tmp_path / f"{origin}.json")
        files[-1].write_text(json.dumps(results(truth, 7, origin)))
    later = datetime(2020, 10, 13, tzinfo=timezone.utc)
    n = r["log"]["forecasts_added"]
    assert n == 18 and G.grade(log, [G.load_results(files[0])], now=later)["counts"].keys() <= {"HELD:SECOND_SOURCE_MISSING", "HELD:NO_USABLE_RESULT"}
    got = G.grade(log, [G.load_results(f) for f in files], now=later)["counts"]
    assert got == {"SETTLED": 16, "HELD:NO_USABLE_RESULT": 2}                # the grader has no birdies market
    docs = L.read(log)
    assert R.report(docs)["synthetic_left_out"] == n                         # never in a normal report


def test_a_repeated_miss_the_cut_price_is_not_dropped():
    """Regression: of two prices to miss the cut the later one won in silence and was paired with the make side."""
    o = lambda price, name="Golfer A": {"name": name, "odds": price}
    make, miss = lambda *x: {"name": "To Make The Cut", "outcomes": list(x)}, lambda *x: {"name": "To Miss The Cut", "outcomes": list(x)}
    board = lambda *m: golf_board.rows({"book": "DK", "captured_utc": SEEN, "event_id": "syn", "start_utc": START, "markets": list(m)}, {})
    got = lambda *m: sorted((r["price_a"], r["price_b"]) for r in board(*m))
    assert got(make(o("-200")), miss(o("+150"))) == [("-200", "+150")]
    assert got(make(o("-200")), miss(o("+150"), o("+190"))) == [("", "+150"), ("", "+190"), ("-200", "")]
    assert got(make(o("-200")), make(o("-300")), miss(o("+150"))) == [("", "+150"), ("-200", ""), ("-300", "")]
    assert got(make(o("-200")), miss(o("+150")), miss(o("+150"))) == [("-200", "+150")]
