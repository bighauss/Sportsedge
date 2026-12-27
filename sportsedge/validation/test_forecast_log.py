"""Synthetic rows only."""
from datetime import datetime, timedelta, timezone
import json
import os
import sqlite3
import stat

import pytest

from sportsedge.validation import forecast_grade as G
from sportsedge.validation import forecast_log as L
from sportsedge.validation import paper_ledger as P

NOW = datetime(2026, 1, 1, 14, tzinfo=timezone.utc)
START = "2026-01-01T18:00:00Z"
AFTER = NOW + timedelta(hours=8)
RUN = {"sport": "NFL", "engine": "e", "source_sha256": "a" * 64, "counts": {"PRICED": 1}}


def frow(**kw):
    return {"sport": "NFL", "event_id": "g", "home": "H", "away": "W", "start_utc": START, "market": "SPREAD", "period": "FG",
            "side": "HOME", "side_index": 0, "line": -3.0, "player_id": None, "book": "dk", "price": -110, "price_other": -110,
            "captured_utc": "2026-01-01T13:00:00Z", "model_asof_utc": "2026-01-01T12:00:00Z", "source_sha256": "a" * 64,
            "inputs_sha256": "b" * 64, "draws_sha256": "c" * 64, "engine": "e", "model_version": "v1", "p_win": .5, "p_push": .1,
            "p_model": .5 / .9, "p_novig": .5, "ev": .05, "ev_mc_se": .01, "p_mc_se": .01, "n_draws": 1000,
            "status": L.STATUS, **kw}


@pytest.fixture
def log(tmp_path):
    os.chmod(tmp_path, 0o700)
    return tmp_path / "log.sqlite3"


def test_row_is_kept_whole_private_and_chained(log):
    out = L.log_board(log, [frow()], RUN, now=NOW)
    assert out["forecasts_added"] == 1 and out["refused"] == []
    rows = L.read(log)
    f, run = rows[0][1], rows[1][1]
    assert (f["book"], f["line"], f["price"], f["price_other"], f["approved_stake_u"]) == ("DraftKings", -3.0, -110, -110, 0)
    assert run["kind"] == "RUN" and run["counts"] == {"PRICED": 1} and run["new_forecasts"] == 1
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert P.verify_chain(log) == 2                          # the existing ledger's own check reads it


@pytest.mark.parametrize("change,code", [
    ({"book": ""}, "BOOK_REQUIRED"), ({"book": None}, "BOOK_REQUIRED"), ({"book": "Unknown"}, "BOOK_REQUIRED"),
    ({"captured_utc": ""}, "CAPTURE_TIME_REQUIRED"), ({"captured_utc": "2026-01-01T13:00:00"}, "CAPTURE_TIME_INVALID"),
    ({"start_utc": None}, "START_REQUIRED"), ({"start_utc": "2026-01-01T14:00:00Z"}, "LATE_ROW_EVENT_STARTED"),
    ({"captured_utc": START}, "CAPTURED_AFTER_START"), ({"captured_utc": "2026-01-01T14:00:01Z"}, "CAPTURED_IN_THE_FUTURE"),
    ({"model_asof_utc": "2026-01-01T15:00:00Z"}, "MODEL_ASOF_IN_THE_FUTURE"), ({"price": 50}, "PRICE_INVALID"),
    ({"p_win": float("nan")}, "MODEL_P_INVALID"), ({"p_win": .95}, "MODEL_P_INVALID"), ({"price_other": None}, "NOVIG_NEEDS_BOTH_PRICES"),
    ({"source_sha256": "x"}, "SOURCE_SHA256_REQUIRED"), ({"sport": "NBA"}, "SPORT_UNSUPPORTED"), ({"home": ""}, "TEAMS_REQUIRED")])
def test_bad_rows_are_refused_by_name_and_do_not_block_the_rest(log, change, code):
    out = L.log_board(log, [frow(**change), frow(side="AWAY", side_index=1, line=3.0)], RUN, now=NOW)
    assert [r["reason"] for r in out["refused"]] == [code] and out["forecasts_added"] == 1
    assert L.read(log)[-1][1]["refused"] == {code: 1}


def test_same_board_twice_adds_nothing_and_changed_content_is_refused(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    again = L.log_board(log, [frow()], RUN, now=NOW + timedelta(minutes=1))
    assert again["appended"] == [] and again["forecasts_already_logged"] == 1
    for change in ({"price": -105}, {"p_win": .51}, {"draws_sha256": "d" * 64}):
        out = L.log_board(log, [frow(**change)], RUN, now=NOW + timedelta(minutes=2))
        assert out["refused"][0]["reason"] == "ALREADY_LOGGED_WITH_OTHER_CONTENT" and out["forecasts_added"] == 0
    assert L.log_board(log, [frow(captured_utc="2026-01-01T13:30:00Z", price=-105)], RUN, now=NOW + timedelta(minutes=3))["forecasts_added"] == 1
    with pytest.raises(P.Blocked, match="CLOCK_BEFORE_LAST"):
        L.log_board(log, [frow(line=-4.0)], RUN, now=NOW)


def test_edits_deletes_and_cut_tails_are_caught(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    first = L.public_summary(L.read(log))
    L.log_board(log, [frow(line=-4.0)], RUN, now=NOW)
    assert L.read(log, anchor=first)
    last = L.public_summary(L.read(log))
    for sql in ("UPDATE ledger SET payload='{}'", "DELETE FROM ledger"):
        with sqlite3.connect(log) as db, pytest.raises(sqlite3.DatabaseError, match="APPEND_ONLY"):
            db.execute(sql)
    with sqlite3.connect(log) as db:
        db.execute("DROP TRIGGER ledger_no_delete")
        db.execute("DELETE FROM ledger WHERE seq=(SELECT max(seq) FROM ledger)")
    assert len(L.read(log)) == 3                             # a cut tail leaves a sound chain
    with pytest.raises(P.Blocked, match="ANCHOR"):           # the published head shows it
        L.read(log, anchor=last)
    with sqlite3.connect(log) as db:
        db.execute("DROP TRIGGER ledger_no_update")
        db.execute("UPDATE ledger SET payload=replace(payload,'-110','-105') WHERE seq=1")
    with pytest.raises(P.Blocked, match="CHAIN_DAMAGED"):
        L.read(log)
    with pytest.raises(P.Blocked, match="CHAIN_DAMAGED"):
        L.log_board(log, [frow(line=-7.0)], RUN, now=NOW)


def test_paths_inside_the_repo_or_open_to_others_are_refused(tmp_path):
    with pytest.raises(P.Blocked, match="Public repository"):
        L.log_board(P.REPO_ROOT / "log.sqlite3", [frow()], RUN, now=NOW)
    os.chmod(tmp_path, 0o755)
    with pytest.raises(P.Blocked, match="0700"):
        L.log_board(tmp_path / "log.sqlite3", [frow()], RUN, now=NOW)


def test_shares_a_database_with_the_existing_paper_ledger(log):
    P.append_ledger(log, {"pick_id": "old", "selection_identity": ["x"]})
    L.log_board(log, [frow()], RUN, now=NOW)
    P.append_ledger(log, {"pick_id": "old2", "selection_identity": ["y"]})
    assert P.verify_chain(log) == 4 and L.public_summary(L.read(log))["groups"][0]["forecasts"] == 1


def test_public_summary_carries_no_price_or_probability(log):
    assert L.public_summary([])["state"] == "NO_DATA"
    L.log_board(log, [frow(price=-137, price_other=119, line=-3.5, ev=.0777, player="Zed")], RUN, now=NOW)
    text = json.dumps(L.public_summary(L.read(log)))
    assert not any(x in text for x in ("137", "119", "3.5", "0777", "Zed", "p_"))


# -- grading --------------------------------------------------------------------------------------
def src(origin, home=24, away=20, captured="2026-01-01T22:00:00Z", **kw):
    e = {"sport": "NFL", "event_id": "g", "home_team": "H", "away_team": "W", "start_utc": START, "status": "final",
         "home_score": home, "away_score": away, **kw}
    return {"name": origin, "origin": origin, "captured": P.time_utc(captured), "sha256": (origin * 64)[:64], "events": [e]}


def outcomes(log):
    return [d for _, d in L.read(log) if d["kind"] == "OUTCOME"]


def test_two_agreeing_origins_settle_and_the_forecast_stays_as_written(log):
    L.log_board(log, [frow(), frow(side="AWAY", side_index=1, line=3.0)], RUN, now=NOW)
    before = [r for r in L.read(log) if r[1]["kind"] == "FORECAST"]
    out = G.grade(log, [src("A"), src("B")], now=AFTER)
    assert out["counts"] == {"SETTLED": 2} and [o["result"] for o in outcomes(log)] == ["W", "L"]
    assert outcomes(log)[0]["profit_units"] == pytest.approx(100 / 110)
    assert [r for r in L.read(log) if r[1]["kind"] == "FORECAST"] == before
    assert G.grade(log, [src("A"), src("B")], now=AFTER)["outcomes_added"] == 0
    changed = G.grade(log, [src("A", 20), src("B", 20)], now=AFTER)
    assert changed["counts"] == {"CONFLICTS_WITH_SETTLED": 2} and changed["outcomes_added"] == 0


def test_held_reasons_then_settled_when_the_second_source_arrives(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    held = lambda *s: G.grade(log, list(s), now=AFTER)["counts"]
    assert held(src("A")) == {"HELD:SECOND_SOURCE_MISSING": 1}
    assert held(src("A")) == {"HELD:SECOND_SOURCE_MISSING": 1} and len(outcomes(log)) == 1    # nothing new, nothing written
    assert held(src("A"), {**src("A"), "sha256": "9" * 64}) == {"HELD:SECOND_SOURCE_MISSING": 1}   # one origin, two copies
    assert held(src("A"), src("B", 25)) == {"HELD:SOURCES_DISAGREE": 1}
    assert held(src("A"), {**src("A", 25), "sha256": "8" * 64}) == {"HELD:ONE_ORIGIN_CONTRADICTS_ITSELF": 1}
    assert held(src("A", status="in_progress"), src("B")) == {"HELD:SECOND_SOURCE_MISSING": 1}
    assert "A:EVENT_NOT_FINAL" in outcomes(log)[-1]["detail"]
    assert held(src("A", home_team="W", away_team="H"), src("B", captured=START)) == {"HELD:NO_USABLE_RESULT": 1}
    assert held(src("A", start_utc="2026-01-03T18:00:00Z"), src("B")) == {"HELD:SECOND_SOURCE_MISSING": 1}
    assert held(src("A"), src("OWNER")) == {"SETTLED": 1}
    with pytest.raises(P.Blocked, match="SAME_RESULTS_FILE"):
        held(src("A"), src("A"))
    assert G.grade(log, [src("A")], now=NOW + timedelta(hours=8))["counts"] == {"ALREADY_SETTLED": 1}


def test_an_unstarted_game_is_not_graded(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    assert G.grade(log, [src("A", captured="2026-01-01T13:00:00Z")], now=NOW)["counts"] == {"NOT_STARTED": 1}


def test_owner_file_by_team_names_and_strict_loading(log, tmp_path):
    L.log_board(log, [frow()], RUN, now=NOW)
    doc = {"schema": G.SCHEMA, "name": "typed in by hand", "origin": "owner", "captured_utc": "2026-01-01T22:00:00Z",
           "events": [{"sport": "NFL", "home_team": "h", "away_team": "w", "start_utc": START, "status": "final", "home_score": 24, "away_score": 20}]}
    f = tmp_path / "owner.json"
    f.write_text(json.dumps(doc))
    os.chmod(f, 0o600)
    s = G.load_results(f)
    assert s["origin"] == "OWNER" and G.grade(log, [s, src("A")], now=AFTER)["counts"] == {"SETTLED": 1}
    f.write_text(json.dumps({**doc, "origin": ""}))
    with pytest.raises(P.Blocked, match="ORIGIN"):
        G.load_results(f)


def test_every_priced_family_has_a_settlement_shape():
    base = {"sport": "NFL", "event_id": "g", "home": "H", "away": "W", "price": -110, "period": "1H", "player_id": "p", "opponents": None}
    s = lambda **k: G.selection({**base, **k})
    assert s(market="ALT_TT_AWAY", side="OVER", line=10.5)["team"] == "away" and s(market="ML", side="HOME", line=None)["period"] == "H1"
    a = s(market="points_at_least", side="YES", line=10.0)
    assert (a["market"], a["side"], a["line"]) == ("pts", "over", 9.5) and s(market="points_at_least", side="NO", line=9.5)["line"] == 9.5
    m = s(sport="PGA", market="matchup", side="OPPONENT", line=None, opponents="q", period="R1")
    assert (m["player_id"], m["opponents"], m["side"], "home_team" in m) == ("q", ["p"], "yes", False)
    assert s(sport="MLB", market="NRFI", side="YES", line=None, period="1IN")["period"] == "FG"


def _writer(path, name, out):
    far, bad = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(), []
    for k in range(12):
        try:
            L.log_board(path, [frow(event_id=f"{name}-{k}", start_utc=far)], RUN)
        except Exception as e:
            bad.append(str(e))
    out.put(bad)


def test_writers_at_the_same_time_all_get_their_rows_in(log):
    import multiprocessing as mp
    ctx = mp.get_context("fork")
    q = ctx.Queue()
    ps = [ctx.Process(target=_writer, args=(log, i, q)) for i in range(6)]
    [p.start() for p in ps]
    bad = [e for _ in ps for e in q.get(timeout=120)]
    [p.join() for p in ps]
    assert bad == [] and len(L.read(log)) == 6 * 12 * 2


def test_the_row_is_stamped_when_the_lock_is_held_not_when_the_caller_queued(log, monkeypatch):
    start = datetime.now(timezone.utc) + timedelta(seconds=1)
    L.log_board(log, [frow(start_utc=(start + timedelta(days=1)).isoformat())], RUN)
    held = sqlite3.connect(log, isolation_level=None, check_same_thread=False)
    held.execute("BEGIN IMMEDIATE")
    import threading
    threading.Timer(1.3, held.execute, ("COMMIT",)).start()
    out = L.log_board(log, [frow(event_id="soon", start_utc=start.isoformat())], RUN)
    assert [r["reason"] for r in out["refused"]] == ["LATE_ROW_EVENT_STARTED"]


def mlb(origin, *games):
    """games: (start, home runs, away runs), matched by team names only."""
    s = src(origin)
    s["events"] = [{"sport": "MLB", "home_team": "H", "away_team": "W", "start_utc": t, "status": "final", "home_score": h, "away_score": a,
                    "innings": [[a, h]] + [[0, 0]] * 8} for t, h, a in games]
    return s


MLB = {"sport": "MLB", "event_id": "W@H", "market": "ML", "line": None}


def test_game_two_of_a_double_header_is_not_settled_with_game_one(log):
    L.log_board(log, [frow(**MLB)], RUN, now=NOW)
    one = ("2026-01-01T14:30:00Z", 5, 1)                                                                    # 3.5 hours earlier
    assert G.grade(log, [mlb("A", one), mlb("B", one)], now=AFTER)["counts"] == {"HELD:NO_USABLE_RESULT": 1}
    assert "EVENT_START_DOES_NOT_MATCH" in outcomes(log)[-1]["detail"]
    two = ("2026-01-01T18:05:00Z", 2, 3)
    assert G.grade(log, [mlb("A", one, two), mlb("B", one, two)], now=AFTER)["counts"] == {"SETTLED": 1}
    assert outcomes(log)[-1]["result"] == "L"


def test_mlb_sources_that_disagree_on_the_score_are_held_even_when_the_winner_is_the_same(log):
    L.log_board(log, [frow(**MLB), frow(**{**MLB, "market": "TOTAL", "line": 4.5}, side="OVER")], RUN, now=NOW)
    assert G.grade(log, [mlb("A", (START, 5, 1)), mlb("B", (START, 9, 1))], now=AFTER)["counts"] == {"HELD:SOURCES_DISAGREE": 2}
    assert G.grade(log, [mlb("A", (START, 5, 1)), mlb("C", (START, 5, 1))], now=AFTER)["counts"] == {"SETTLED": 2}
    assert [o["graded_value"] for o in outcomes(log)[-2:]] == [4.0, 6.0]


def test_one_malformed_box_record_does_not_stop_the_rest_from_settling(log):
    L.log_board(log, [frow(market="rush_yds", side="OVER", player_id="p", line=50.5), frow()], RUN, now=NOW)
    for bad in ({"p": "oops"}, {"p": ["x"]}, {"p": 7}):
        assert G.grade(log, [src("A", players=bad), src("B", players=bad)], now=AFTER)["counts"].get("HELD:NO_USABLE_RESULT") == 1
    assert outcomes(log)[1]["state"] == "SETTLED"


def test_minus_zero_is_the_same_line_as_zero(log):
    out = L.log_board(log, [frow(line=0.0), frow(line=-0.0)], RUN, now=NOW)
    assert out["forecasts_added"] == 1 and out["refused"] == [] and str(L.read(log)[0][1]["line"]) == "0.0"


def test_a_named_player_without_an_id_is_refused(log):
    # The id is part of the selection; without it two players' identical props shared one pick id.
    p = dict(market="points", side="OVER", line=9.5)
    out = L.log_board(log, [frow(player="Al Bee", **p), frow(player="Cy Dee", price=120, **p), frow(player="Al Bee", player_id="1", **p)], RUN, now=NOW)
    assert [r["reason"] for r in out["refused"]] == ["PLAYER_ID_REQUIRED"] * 2 and out["forecasts_added"] == 1


def test_a_cut_short_or_foreign_file_is_blocked_by_name(log, capsys):
    for i in range(30):
        L.log_board(log, [frow(event_id=str(i))], RUN, now=NOW)
    whole = log.read_bytes()
    for raw in (whole[:-5000], whole[:len(whole) // 2], b"not a database " * 500):
        log.write_bytes(raw)
        with pytest.raises(P.Blocked, match="FORECAST_LOG_UNREADABLE"):
            L.read(log)
        with pytest.raises(P.Blocked, match="FORECAST_LOG_UNREADABLE"):
            L.log_board(log, [frow(event_id="new")], RUN, now=NOW)
        assert log.read_bytes() == raw and L.main([str(log)]) == 2 and "BLOCKED:FORECAST_LOG_UNREADABLE" in capsys.readouterr().out


def test_a_malformed_anchor_is_blocked_not_ignored(log):
    L.log_board(log, [frow()], RUN, now=NOW)
    head = L.read(log)[-1][0]
    assert L.read(log, anchor={"rows": 2, "head_sha256": head})
    for bad in ({"rows": 2}, {"rows": "2", "head_sha256": head}, {"rows": -1, "head_sha256": L.read(log)[-2][0]}, {"rows": True, "head_sha256": L.read(log)[0][0]}, {}, [], 0):
        with pytest.raises(P.Blocked, match="ANCHOR_INVALID"):
            L.read(log, anchor=bad)


def test_an_unusable_anchor_file_is_blocked(log, tmp_path, capsys):
    L.log_board(log, [frow()], RUN, now=NOW)
    a = tmp_path / "anchor.json"
    for text in ("null", "{", "", "[]"):
        a.write_text(text)
        assert L.main([str(log), "--anchor", str(a)]) == 2 and "ANCHOR_INVALID" in capsys.readouterr().out
    assert L.main([str(log), "--anchor", str(tmp_path / "absent.json")]) == 2


def test_a_foreign_database_with_a_ledger_table_is_blocked(log):
    log.unlink(missing_ok=True)
    with sqlite3.connect(log) as db:
        db.execute("CREATE TABLE ledger(x)")
    db.close()
    log.chmod(0o600)
    with pytest.raises(P.Blocked, match="FORECAST_LOG_UNREADABLE"):
        L.read(log)


def test_a_locked_log_is_busy_not_unreadable(log, monkeypatch):
    L.log_board(log, [frow()], RUN, now=NOW)

    def locked(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(L.sqlite3, "connect", locked)
    for call in (lambda: L.read(log), lambda: L.log_board(log, [frow(event_id="new")], RUN, now=NOW)):
        with pytest.raises(P.Blocked, match="FORECAST_LOG_BUSY"):
            call()
