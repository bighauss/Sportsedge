"""Synthetic log rows only."""
from datetime import timedelta
import math

import pytest

from sportsedge.validation import forecast_grade as G
from sportsedge.validation import forecast_log as L
from sportsedge.validation import forecast_report as R
from sportsedge.validation.test_forecast_log import AFTER, NOW, RUN, START, frow, log, src  # noqa: F401


def season(log, n, wins, **kw):
    """n games, home side +100 / -120 at model .6: `wins(i)` says which home sides cover."""
    rows, events = [], []
    for i in range(n):
        start = f"2026-01-{2 + i // 10:02d}T{10 + i % 10}:00:00Z"
        base = dict(event_id=f"g{i}", start_utc=start, **kw)
        rows += [frow(price=100, price_other=-120, p_win=.6, p_push=0, p_model=.6, p_novig=.478, ev=.2, **base),
                 frow(price=-120, price_other=100, p_win=.4, p_push=0, p_model=.4, p_novig=.522, ev=-.267, side="AWAY", side_index=1, line=3.0, **base)]
        events.append({"sport": "NFL", "event_id": f"g{i}", "home_team": "H", "away_team": "W", "start_utc": start, "status": "final",
                       "home_score": 24 if wins(i) else 20, "away_score": 20})
    L.log_board(log, rows, RUN, now=NOW)
    s = [{**src(o, captured="2026-01-20T00:00:00Z"), "events": events} for o in ("A", "B")]
    G.grade(log, s, now=NOW + timedelta(days=30))
    return R.report(L.read(log), reps=200)


def test_empty_and_unsettled_logs_say_no_data(log):
    rep = R.report([])
    assert rep["state"] == "NO_DATA" and rep["groups"] == {} and "NO_DATA" in R.text(rep)
    L.log_board(log, [frow()], RUN, now=NOW)
    G.grade(log, [src("A")], now=AFTER)
    rep = R.report(L.read(log))
    assert rep["state"] == "NO_DATA" and rep["unsettled"] == {"HELD:SECOND_SOURCE_MISSING": 1} and rep["groups"] == {}
    assert rep["boards"]["states"] == {"PRICED": 1}


def test_numbers_match_hand_arithmetic(log):
    rep = season(log, 20, lambda i: i % 2 == 0)
    g = rep["groups"]["NFL|e|v1|SPREAD"]
    a, r = g["accuracy"], g["returns"]
    assert rep["state"] == "REPORT" and rep["settled"] == 40 and a["n"] == 20 == a["events"]        # one side per quote
    assert a["brier"] == pytest.approx((.4 ** 2 + .6 ** 2) / 2)
    assert a["log_loss"] == pytest.approx(-(math.log(.6) + math.log(.4)) / 2)
    assert a["vs_dk"]["brier_dk"] == pytest.approx((.522 ** 2 + .478 ** 2) / 2)
    assert r["n"] == 20 and r["return_per_unit"]["mean"] == pytest.approx(0) and r["expected_by_model"] == pytest.approx(.2)
    assert r["drawdown_units"] == 0 and r["days"] == 2 and r["exposure"]["days_over_day_cap"] == 2
    assert r["attribution"]["roi"]["mean"] == pytest.approx(0) and g["drift"]["state"] == "TOO_FEW_EVENTS"
    assert rep["groups"]["NFL|e|v1|ALL"]["settled"] == 40 and "Brier" in R.text(rep)


def test_drift_alarm_when_the_model_stops_working(log):
    rep = season(log, 100, lambda i: (i % 5 < 3) if i < 40 else False)
    d = rep["groups"]["NFL|e|v1|SPREAD"]["drift"]
    assert d["state"] == "ALARM" and d["direction"] == "DOWN"


def test_pushes_other_books_repeats_and_lanes(log):
    L.log_board(log, [frow(ev=.05)], RUN, now=NOW)
    L.log_board(log, [frow(ev=.5, line=2.0, captured_utc="2026-01-01T14:01:00Z")], RUN, now=NOW + timedelta(minutes=2))      # a later, better line
    L.log_board(log, [frow(book="Other Book")], RUN, now=NOW + timedelta(minutes=3))
    L.log_board(log, [frow(engine="demo", synthetic=True)], RUN, now=NOW + timedelta(minutes=4))
    G.grade(log, [src("A", 23, 20), src("B", 23, 20)], now=AFTER)                                            # -3 pushes
    rep = R.report(L.read(log), reps=50)
    assert rep["repeats_left_out"] == 1 and rep["synthetic_left_out"] == 1
    g = rep["groups"]["NFL|e|v1|SPREAD"]
    assert g["results"] == {"P": 2} and g["accuracy"]["state"] == "NO_DATA"
    assert g["returns"]["return_per_unit"]["mean"] == 0 and g["returns"]["return_per_unit"]["ci95"] is None
    assert "NFL|demo|v1|SPREAD" in R.report(L.read(log), include_synthetic=True, reps=50)["groups"]


def test_card_return_takes_one_side_per_exposure_group(log):
    two = [frow(ev=.05, exposure_group="g:side"), frow(ev=.09, line=-6.0, market="ALT_SPREAD", price=150, price_other=-180, exposure_group="g:side")]
    L.log_board(log, two, RUN, now=NOW)
    G.grade(log, [src("A"), src("B")], now=AFTER)                                                            # won by 4
    g = R.report(L.read(log), reps=50)["groups"]["NFL|e|v1|ALL"]
    assert g["returns"]["results"] == {"L": 1, "W": 1} and g["returns_as_carded"]["results"] == {"L": 1}


def test_another_book_is_never_the_draftkings_benchmark(log):
    rep = season(log, 6, lambda i: True, book="Other Book")
    a = rep["groups"]["NFL|e|v1|SPREAD"]["accuracy"]
    assert a["n"] == 6 and "vs_dk" not in a


def test_a_moved_start_time_does_not_make_one_game_two(log):
    later = dict(start_utc="2026-01-01T18:30:00Z", captured_utc="2026-01-01T14:30:00Z")
    L.log_board(log, [frow(event_id="77"), frow(event_id="W@H", market="TOTAL", side="OVER", line=40.5)], RUN, now=NOW)
    L.log_board(log, [frow(event_id="77", **later), frow(event_id="W@H", market="TOTAL", side="OVER", line=40.5, **later)], RUN, now=NOW + timedelta(hours=1))
    s = [src(o) for o in ("A", "B")]
    for x in s:
        e = x["events"][0]
        x["events"] = [{**e, "event_id": "77"}, {k: v for k, v in e.items() if k != "event_id"}]
    assert G.grade(log, s, now=AFTER)["counts"] == {"SETTLED": 4}
    rep = R.report(L.read(log), reps=10)
    assert rep["repeats_left_out"] == 2 and rep["groups"]["NFL|e|v1|ALL"]["accuracy"]["events"] == 2
    assert [g["events"] for g in L.public_summary(L.read(log))["groups"]] == [1, 1]


def test_two_games_of_the_same_teams_stay_two():
    a = {"home": "H", "away": "W", "event_id": "W@H", "start_utc": "2026-01-01T18:00:00Z"}
    key = lambda **k: L.game_key({**a, **k})
    assert key(sport="NFL") != key(sport="NFL", start_utc="2026-01-08T18:00:00Z")                      # a rematch
    assert key(sport="MLB") != key(sport="MLB", start_utc="2026-01-01T22:00:00Z")                      # a double-header without ids
    assert key(sport="CBB", start_utc="2026-01-01T23:30:00Z") == key(sport="CBB", start_utc="2026-01-02T00:30:00Z")   # past midnight UTC


def test_held_and_pending_rows_are_counted_beside_each_engines_results(log):
    L.log_board(log, [frow(), frow(market="TOTAL", side="OVER", line=40.5, engine="other")], RUN, now=NOW)
    L.log_board(log, [frow(event_id="late", start_utc="2026-02-01T18:00:00Z")], RUN, now=NOW)
    L.log_board(log, [frow(event_id="held")], RUN, now=NOW)
    G.grade(log, [src("A"), src("B")], now=AFTER)
    rep = R.report(L.read(log), reps=10)
    assert rep["unsettled"] == {"HELD:NO_USABLE_RESULT": 1, "PENDING": 1} and rep["settled"] == 2
    assert rep["unsettled_by_engine"] == {"NFL|e|v1": {"HELD:NO_USABLE_RESULT": 1, "PENDING": 1}}
    assert rep["forecasts"] == rep["settled"] + sum(rep["unsettled"].values()) + rep["repeats_left_out"]
    assert "NFL / e / v1: 1 HELD:NO_USABLE_RESULT, 1 PENDING" in R.text(rep)
