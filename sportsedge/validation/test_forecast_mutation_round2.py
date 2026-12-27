"""Forecast log and grader lines that could be broken without a test noticing (mutation check, Dec 26 2026).
Synthetic rows only."""
from datetime import timedelta
import json
import os
import sqlite3

import pytest

from sportsedge.validation import forecast_grade as G
from sportsedge.validation import forecast_log as L
from sportsedge.validation import paper_ledger as P
from sportsedge.validation.test_forecast_log import AFTER, MLB, NOW, RUN, START, frow, log, mlb, outcomes, src  # noqa: F401


def refusal(**kw):
    with pytest.raises(L.Refused) as e:
        L.forecast(frow(**kw), NOW)
    return str(e.value)


@pytest.mark.parametrize("change,code", [
    ({"p_win": True, "p_push": 0}, "MODEL_P_INVALID"), ({"p_win": "0.5"}, "MODEL_P_INVALID"), ({"p_win": -.01}, "MODEL_P_INVALID"),
    ({"p_push": 1.2, "p_win": 0}, "PUSH_P_INVALID"), ({"p_model": 1.2}, "MODEL_P_INVALID"), ({"p_novig": 1.2}, "NOVIG_P_INVALID"),
    ({"p_win": 1.2, "p_push": 0}, "MODEL_P_INVALID"), ({"ev": float("inf")}, "EV_INVALID"), ({"ev": None}, "EV_INVALID"),
    ({"ev_mc_se": -.01}, "MC_ERROR_INVALID"), ({"n_draws": 0}, "DRAW_COUNT_INVALID"), ({"line": "3"}, "LINE_INVALID"),
    ({"market": 7}, "MARKET_REQUIRED"), ({"market": " "}, "MARKET_REQUIRED"),
    ({"draws_sha256": None}, "DRAWS_SHA256_REQUIRED"), ({"draws_sha256": "a" * 63}, "DRAWS_SHA256_REQUIRED"),
    ({"draws_sha256": "g" * 64}, "DRAWS_SHA256_REQUIRED"), ({"draws_sha256": ["a"] * 64}, "DRAWS_SHA256_REQUIRED"),
    ({"side_index": 2}, "SIDE_INDEX_INVALID")])
def test_bad_numbers_are_refused_by_name(change, code):
    assert refusal(**change) == code


def test_edges_of_the_valid_range_are_kept():
    f = L.forecast(frow(p_win=1, p_push=0, p_model=1, p_novig=1, captured_utc="2026-01-01T14:00:00Z", model_asof_utc="2026-01-01T14:00:00Z",
                        draws_sha256="0123456789abcdef" * 4), NOW)
    assert (f["p_win"], f["official_model_weight"], f["official_counted"], f["approved_stake_u"]) == (1, 0, 0, 0)
    assert len(f["pick_id"]) == 41
    assert L.forecast(frow(p_win=.6, p_push=.4), NOW)["p_push"] == .4
    golf = L.forecast(frow(sport="PGA", home=None, away=None, player_id="p"), NOW)
    assert (golf["home"], golf["away"]) == (None, None)


def test_content_order_and_accents_do_not_change_the_hash_input():
    assert L._stable({"b": 1, "a": "José"}) == '{"a":"José","b":1}'
    with pytest.raises(ValueError):
        L._stable({"a": float("nan")})


def test_a_pick_id_column_that_does_not_match_its_row_is_caught(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    with sqlite3.connect(log) as db:
        db.execute("DROP TRIGGER ledger_no_update")
        db.execute("UPDATE ledger SET pick_id='Fother' WHERE seq=1")
    with pytest.raises(P.Blocked, match="CHAIN_DAMAGED"):
        L.read(log)


def test_an_anchor_with_another_head_or_no_rows(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    good = L.public_summary(L.read(log))
    assert len(L.read(log, anchor=good)) == 2                                   # as long as the log itself
    assert len(L.read(log, anchor={"rows": 0, "head_sha256": L.GENESIS})) == 2
    for bad in ({**good, "head_sha256": "f" * 64}, {"rows": 0, "head_sha256": "f" * 64}, {**good, "rows": 3}):
        with pytest.raises(P.Blocked, match="DOES_NOT_CONTAIN_ANCHOR"):
            L.read(log, anchor=bad)


def test_a_file_without_a_ledger_table_is_an_empty_log(log):
    sqlite3.connect(log).close()
    os.close(os.open(log, os.O_CREAT, 0o600))
    os.chmod(log, 0o600)
    assert L.read(log) == []


def test_the_answer_counts_rows_and_returns_what_stands(log):
    a, b = frow(), frow(side="AWAY", side_index=1, line=3.0)
    out = L.log_board(log, [a, b], RUN, now=NOW)
    assert out["rows"] == len(L.read(log)) == 3 and [d["side"] for d in out["accepted"]] == ["HOME", "AWAY"]
    run = L.read(log)[-1][1]
    assert (run["official_counted"], run["approved_stake_u"], len(run["pick_id"])) == (0, 0, 41)
    out = L.log_board(log, [a, {**b, "price": -105}], RUN, now=NOW + timedelta(minutes=1))
    assert [d["side"] for d in out["accepted"]] == ["HOME"] and out["rows"] == 3


def test_an_added_field_is_other_content(log):
    ident = {"pick_id": "X1", "selection_identity": ["X"]}
    L.append(log, lambda *_: ([{**ident, "a": 1}], []), now=NOW)
    out = L.append(log, lambda *_: ([{**ident, "a": 1, "b": 2}], []), now=NOW)
    assert out["already"] == [] and out["refused"][0]["reason"] == "ALREADY_LOGGED_WITH_OTHER_CONTENT"


def test_a_provider_event_id_is_one_game_when_its_start_moves_and_a_name_key_is_split_by_day():
    d = dict(sport="CBB", home="H", away="W", event_id="espn:1", start_utc=START)
    assert L.game_key(d) == L.game_key({**d, "start_utc": "2026-01-03T18:00:00Z"}) == "espn:1"
    d["event_id"] = "W@H"
    assert L.game_key(d) == L.game_key({**d, "start_utc": "2026-01-02T03:00:00Z"}) != L.game_key({**d, "start_utc": "2026-01-03T18:00:00Z"})


def test_summary_counts_runs_and_shows_zero_units(log):
    L.log_board(log, [frow(), frow(side="AWAY", side_index=1, line=3.0)], RUN, now=NOW)
    s = L.public_summary(L.read(log))
    assert (s["runs"], s["official_counted"], s["approved_stake_u"], s["groups"][0]["forecasts"]) == (1, 0, 0, 2)


# -- grading --------------------------------------------------------------------------------------
def one(log, change, *sources, now=AFTER):
    L.log_board(log, [frow(**change)], {**RUN, "sport": change.get("sport", "NFL")}, now=NOW)
    counts = G.grade(log, list(sources), now=now)["counts"]
    return counts, outcomes(log)


def test_a_result_without_an_id_for_other_teams_or_another_sport_is_not_used(log):
    for wrong in ({"home_team": "X"}, {"away_team": "X"}, {"home_team": None}, {"sport": "CFB"}):
        srcs = [src(o, event_id=None, **wrong) for o in "AB"]
        assert G.judge(L.forecast(frow(), NOW), srcs)["reason"] == "NO_USABLE_RESULT"
    assert G.judge(L.forecast(frow(), NOW), [src(o, event_id=None, home_team=" h ") for o in "AB"])["state"] == "SETTLED"


def test_no_result_names_its_reason():
    held = G.judge(L.forecast(frow(), NOW), [src("A", event_id="other"), src("B", home_score=2.5)])
    assert held["detail"] == "A:EVENT_NOT_IN_RESULTS; B:BAD_SCORE:home_score"
    golf = L.forecast(frow(sport="PGA", home=None, away=None, event_id="g1", player_id="p", market="outright"), NOW)
    nameless = {**src("A", sport="PGA", home_team=None, away_team=None), "events": [{"sport": "PGA", "start_utc": START}]}
    assert G.judge(golf, [nameless])["detail"] == "A:EVENT_NOT_IN_RESULTS"


@pytest.mark.parametrize("change,hours,state", [
    ({}, 12, "SETTLED"), ({}, 12.5, "HELD"),                               # football: half a day
    ({"sport": "MLB", "event_id": "77"}, 12, "SETTLED"),                   # a real id survives a rain delay
    ({"sport": "MLB", "event_id": "W@H"}, 1, "SETTLED"), ({"sport": "MLB", "event_id": "W@H"}, 1.5, "HELD")])
def test_how_far_a_start_may_move(change, hours, state):
    f = L.forecast(frow(**change, market="ML", line=None), NOW)
    moved = L._iso(P.time_utc(START) - timedelta(hours=hours))
    kw = {"event_id": f["event_id"], "start_utc": moved, "sport": f["sport"], "innings": [[20, 24]] + [[0, 0]] * 8}
    assert G.judge(f, [src(o, **kw) for o in "AB"])["state"] == state


def test_outcome_rows_cite_both_sources_and_stay_at_zero_units(log):
    counts, rows = one(log, {}, src("A"), src("B"))
    assert counts == {"SETTLED": 1}
    assert [(s["origin"], s["captured_utc"]) for s in rows[0]["sources"]] == [(o, "2026-01-01T22:00:00.000000Z") for o in "AB"]
    assert (rows[0]["detail"], rows[0]["official_counted"], rows[0]["approved_stake_u"]) == (None, 0, 0)


def test_results_from_the_future_are_refused_and_a_game_at_its_start_is_not_graded(log):
    with pytest.raises(P.Blocked, match="CAPTURED_IN_THE_FUTURE"):
        one(log, {}, src("A", captured="2026-01-01T22:00:01Z"), src("B"))
    assert G.grade(log, [src("A", captured=START)], now=P.time_utc(START))["counts"] == {"NOT_STARTED": 1}


def test_a_line_free_and_a_lined_selection_keep_their_shape():
    f = L.forecast(frow(market="ML", line=None), NOW)
    assert "line" not in G.selection(f) and G.selection(L.forecast(frow(), NOW))["line"] == -3.0
    m = L.forecast(frow(sport="PGA", home=None, away=None, market="matchup", side="PLAYER", line=None, player_id="p", opponents="q|r"), NOW)
    assert (G.selection(m)["player_id"], G.selection(m)["opponents"]) == ("p", ["q", "r"])


GOOD = {"schema": G.SCHEMA, "name": "n", "origin": "o", "captured_utc": START, "events": [{"sport": "NFL", "start_utc": START}]}


@pytest.mark.parametrize("doc,code", [
    ([], "RESULTS_FILE_SHAPE"), ({**GOOD, "schema": "x"}, "RESULTS_FILE_SHAPE"), ({**GOOD, "events": {}}, "RESULTS_FILE_SHAPE"),
    ({**GOOD, "name": 7}, "RESULTS_FILE_NAME_REQUIRED"), ({**GOOD, "events": ["x"]}, "RESULTS_EVENT_SHAPE"),
    ({**GOOD, "events": [{"sport": "NBA", "start_utc": START}]}, "RESULTS_EVENT_SHAPE"), (GOOD, None)])
def test_results_file_shape(tmp_path, doc, code):
    f = tmp_path / "r.json"
    f.write_text(json.dumps(doc))
    if code is None:
        assert G.load_results(f)["events"] == GOOD["events"]
    else:
        with pytest.raises(P.Blocked, match=code):
            G.load_results(f)
