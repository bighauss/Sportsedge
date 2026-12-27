"""board -> draws -> prices -> log -> grade -> report for every sport's board shape. All made up."""
from datetime import datetime, timedelta, timezone
import json
import os
import re
import stat

import pytest

from sportsedge.sim import JointDraws, NoModel
from sportsedge.sim import engines as E
from sportsedge.validation import forecast_grade as G
from sportsedge.validation import forecast_log as L
from sportsedge.validation import forecast_report as R
from tools import run_sim_board as T

NOW = datetime(2026, 1, 4, 14, tzinfo=timezone.utc)
CAP, START = "2026-01-04T13:30:00Z", "2026-01-04T18:00:00Z"
HEAD = "sport,away,home,market,line,price_a,price_b,period,player,dk_event_id,tip_utc,captured_utc,source,note,opponents\n"
P = {"participated": True}


def csv_board(sport, away, home, rows):
    return (HEAD + "".join(f"{sport},{away},{home},{m},{ln},{a},{b},{per},{who},ev1,{START},{CAP},synthetic,,{opp}\n"
                           for m, ln, a, b, per, who, opp in rows)).encode()


def fg(m, ln, a=-110, b=-110, per="FG", who="", opp=""):
    return m, ln, a, b, per, who, opp


def cbb():
    rows = [fg("SPREAD", -3.5), fg("TOTAL", 140.5), fg("ML", "", -150, 130), fg("TT_HOME", 70.5), fg("TOTAL", 66.5, per="H1"),
            fg("points", 12.5, who="Al Bee"), fg("PLAYER_POINTS_AT_LEAST", 15, 180, "", who="Al Bee"), fg("double-double", "", 200, "", who="Al Bee")]
    ev = {"home_team": "UNC", "away_team": "Duke", "home_score": 80, "away_score": 70, "home_periods": [40, 40], "away_periods": [30, 40],
          "players": {"Al Bee": {**P, "points": 20, "rebounds": 10, "assists": 1, "steals": 0, "blocks": 0}}}
    # home -3.5 W, over 140.5 W, home ML W, UNC over 70.5 W, 1H over 66.5 W, points over W, 15+ W, double-double W
    return dict(board=csv_board("CBB", "Duke", "UNC", rows), ev=ev, id="ev1", a="WWWWWWWW")


def nfl():
    games = ("home,away,market,period,side,line,price_a,price_b\nKC,DEN,spread,FG,away,3.5,-105,-115\nKC,DEN,total,FG,,44.5,-110,-110\n"
             "KC,DEN,moneyline,FG,home,,-170,150\nKC,DEN,team_total,1H,home,10.5,-110,-110\nKC,DEN,total,1Q,,9.5,-110,-110\n")
    props = ("player,team,market,line,price_over,price_under\nCy,KC,rec yds,50.5,-110,-110\nCy,KC,anytime td,,150,\nCy,KC,rush+rec yds,60.5,-110,-110\n")
    ev = {"home_team": "KC", "away_team": "DEN", "home_score": 27, "away_score": 24, "home_periods": [7, 10, 0, 10], "away_periods": [0, 14, 3, 7],
          "players": {"Cy": {**P, "receiving_yards": 40, "rushing_yards": 21, "receiving_tds": 0, "rushing_tds": 1, "special_teams_tds": 0,
                             "fumble_recovery_tds": 0, "def_tds": 0}}}
    # KC -3.5 L, over 44.5 W, KC ML W, KC 1H over 10.5 W, 1Q over 9.5 L, rec yds over L, TD W, rush+rec over W
    return dict(board=games.encode(), props=props.encode(), starts={"DEN@KC": START}, ev=ev, id="DEN@KC", a="LWWWLLWW")


def cfb():
    doc = {"captured": CAP, "lines": [{"homeTeam": "Iowa", "awayTeam": "Ohio", "dk_event_id": "ev1", "kickoff_utc": START, "h1Total": 24.5,
                                       "h1Over": -110, "h1Under": -110, "homeMoneyline": -150, "awayMoneyline": 130}],
           "props": [{"away": "Ohio", "home": "Iowa", "player": "Dee", "teamAbbr": "IOW", "market": "rush_yds", "line": 50.5, "overOdds": -110}]}
    ev = {"home_team": "Iowa", "away_team": "Ohio", "home_score": 20, "away_score": 27, "home_periods": [10, 7, 3, 0], "away_periods": [7, 7, 6, 7],
          "players": {"Dee": {**P, "rushing_yards": 90}}}
    return dict(board=json.dumps(doc).encode(), ev=ev, id="ev1", a={"TOTAL": "W", "ML": "L", "rush_yds": "W"})


def mlb():
    rows = [fg("SPREAD", -1.5, 140, -160), fg("TOTAL", 8.5), fg("ML", "", -130, 110), fg("NRFI", "", -120, 100), fg("TOTAL", 4.5, per="F5"),
            fg("Pitcher Strikeouts", 5.5, who="Eli"), fg("Total Bases", 1.5, 110, -140, who="Gus")]
    ev = {"home_team": "CHC", "away_team": "STL", "home_score": 3, "away_score": 2, "innings":
          [[0, 0], [1, 0], [0, 2], [0, 0], [1, 0], [0, 0], [0, 1], [0, 0], [0, None]],
          "players": {"Eli": {**P, "started": True, "pitcher_k": 7}, "Gus": {**P, "total_bases": 1}}}
    # CHC -1.5 L, over 8.5 L, CHC W, NRFI W, F5 over 4.5 (2+2) L, K over W, TB over L
    return dict(board=csv_board("MLB", "STL", "CHC", rows), ev=ev, id="ev1", a="LLWWLWL")


def pga():
    rows = [fg("outright", "", 900, "", who="Ann"), fg("top_10", "", -120, "", who="Bo"), fg("make_cut", "", -300, 240, who="Bo"),
            fg("matchup", "", -110, -110, "R1", "Ann", "Bo"), fg("round_strokes", 70.5, -110, -110, "R1", "Cal")]
    g = lambda f, r1: {"started": True, "made_cut": True, "finish": f, "completed_rounds": 4, "total_strokes": 270 + f, "rounds": {"R1": r1}}
    ev = {"holes_completed": 72, "official_result": True, "field_complete": True, "playoff_held": False,
          "field": {"Ann": g(1, 68), "Bo": g(2, 70), "Cal": g(3, 72)}}
    return dict(board=csv_board("PGA", "", "", rows), ev=ev, id="ev1", a="WWWWW")


CASES = {"CBB": cbb, "NFL": nfl, "CFB": cfb, "MLB": mlb, "PGA": pga}


@pytest.fixture
def private(tmp_path):
    os.chmod(tmp_path, 0o700)
    return tmp_path


def results(private, sport, case, origin):
    doc = {"schema": G.SCHEMA, "name": origin, "origin": origin, "captured_utc": "2026-01-05T12:00:00Z",
           "events": [{"sport": sport, "event_id": case["id"], "start_utc": START, "status": "final", **case["ev"]}]}
    f = private / f"{origin}.json"
    f.write_text(json.dumps(doc))
    return G.load_results(f)


@pytest.mark.parametrize("sport", CASES)
def test_end_to_end(private, sport):
    c = CASES[sport]()
    log = private / "log.sqlite3"
    rows = T.load_board(sport, c["board"], c.get("props"), starts=c.get("starts"), captured_utc=CAP)
    out = T.run(rows, sport=sport, engine="demo", book="DK", log=log, n=2000, now=NOW)
    # board -> prices: every line offered is priced or named
    rec = out["receipt"]
    assert rec["counts"]["PRICED"] == len(rows) == rec["denominator"], rec["reasons"]
    assert rec["official_model_weight"] == 0 and rec["official_counted"] == 0 and rec["approved_stake_u"] == 0
    # log: one row per priced side, everything the audit said was missing is there
    fs = [d for _, d in L.read(log) if d["kind"] == "FORECAST"]
    assert len(fs) == sum(2 if r["price_b"] not in ("", None) else 1 for r in rows)
    assert all(f["book"] == "DraftKings" and f["captured_utc"].startswith("2026-01-04T13:30") and f["start_utc"].startswith("2026-01-04T18")
               and f["approved_stake_u"] == 0 and f["synthetic"] for f in fs)
    # card
    assert "Sun Jan 4, 12:00 PM CT" in out["card"] and "MADE-UP" in out["card"] and "research lane" in out["card"]
    evs = [float(x) for x in re.findall(r"EV \+([\d.]+)%", out["card"])]
    assert evs == sorted(evs, reverse=True)
    # grade: one source holds, two settle, and the forecasts are the same bytes as before
    a, b = results(private, sport, c, "LEAGUE"), results(private, sport, c, "OWNER")
    later = NOW + timedelta(days=2)
    assert G.grade(log, [a], now=later)["counts"] == {"HELD:SECOND_SOURCE_MISSING": len(fs)}
    assert G.grade(log, [a, b], now=later)["counts"] == {"SETTLED": len(fs)}
    after = L.read(log)
    assert [d for _, d in after if d["kind"] == "FORECAST"] == fs
    got = {d["forecast_pick_id"]: d["result"] for _, d in after if d["kind"] == "OUTCOME" and d["state"] == "SETTLED"}
    first = [f for f in fs if f["side_index"] == 0]
    if isinstance(c["a"], dict):
        assert {f["market"]: got[f["pick_id"]] for f in first} == c["a"]
    else:
        assert "".join(got[f["pick_id"]] for f in first) == c["a"]
    for f in fs:                                             # the two sides of one quote settle opposite ways
        if f["side_index"] == 1 and got[f["pick_id"]] != "P":
            mate = next(x for x in first if (x["market"], x["period"], x["player_id"]) == (f["market"], f["period"], f["player_id"]))
            assert {got[f["pick_id"]], got[mate["pick_id"]]} == {"W", "L"}
    # report: made-up numbers stay out unless asked for
    assert R.report(after)["state"] == "NO_DATA"
    rep = R.report(after, include_synthetic=True, reps=50)
    g = rep["groups"][f"{sport}|demo|SYNTHETIC_DEMO_1|ALL"]
    assert g["settled"] == len(fs) and g["accuracy"]["n"] == len(first)
    assert g["accuracy"]["brier"] == pytest.approx(sum((f["p_model"] - (got[f["pick_id"]] == "W")) ** 2 for f in first) / len(first))


def test_receipt_has_no_price_line_or_probability(private):
    c = cbb()
    rows = T.load_board("CBB", c["board"].replace(b"-150,130", b"-157,133"))
    rec = T.run(rows, sport="CBB", engine="demo", book="DK", log=private / "l", n=500, now=NOW)["receipt"]
    keys = set()

    def walk(x):
        if isinstance(x, dict):
            keys.update(x)
            [walk(v) for v in x.values()]
        elif isinstance(x, list):
            [walk(v) for v in x]
    walk(rec)
    assert not keys & {"price", "price_other", "line", "ev", "p_win", "p_novig", "risk_if_1u_each_play"}
    assert not any(x in json.dumps(rec).replace(rec["log"]["head_sha256"], "") for x in ('"-157', "-157,", "133,", "140.5", "Al Bee"))


def test_missing_parts_are_named_not_hidden(private):
    rows = T.load_board("CBB", csv_board("CBB", "Duke", "UNC", [fg("SPREAD", -3.5), fg("coin_toss", 1), fg("TOTAL", "x"), fg("ML", "", -300, 250)]))
    rows.append({**rows[0], "dk_event_id": "ev2", "tip_utc": "", "home": "NC State"})
    rows.append({**rows[0], "dk_event_id": "ev3", "captured_utc": "", "home": "Wake"})
    out = T.run(rows, sport="CBB", engine="demo", book="DK", log=private / "l", n=500, now=NOW)
    assert out["receipt"]["counts"] == {"PRICED": 3, "NO_MODEL": 1, "NO_PRICE": 1, "WITHHELD": 1}
    assert out["receipt"]["log"]["refused"] == {"CAPTURE_TIME_REQUIRED": 2, "START_REQUIRED": 2}
    assert "Not logged" in out["card"] and "NC State" not in out["card"].split("PLAYS")[1] and "Wake" not in out["card"].split("PLAYS")[1]


def test_a_started_game_never_reaches_the_card_and_a_rerun_adds_nothing(private):
    log, rows = private / "l", T.load_board("CBB", cbb()["board"])
    go = lambda now, **k: T.run(rows, sport="CBB", engine="demo", book="DK", log=log, n=500, now=now, **k)
    first = go(NOW)
    again = go(NOW + timedelta(minutes=5))
    assert again["receipt"]["log"]["forecasts_added"] == 0 and again["card"].split("GAMES")[1] == first["card"].split("GAMES")[1]
    other = go(NOW + timedelta(minutes=6), seed=8)            # other draws at the same quote cannot replace the first forecast
    assert other["receipt"]["log"]["refused"] == {"ALREADY_LOGGED_WITH_OTHER_CONTENT": 14} and "None: no logged" in other["card"]
    late = T.run(rows, sport="CBB", engine="demo", book="DK", log=private / "l2", n=500, now=NOW + timedelta(hours=5))
    assert late["receipt"]["log"]["forecasts_added"] == 0 and "None: no logged" in late["card"]


def test_registry_and_engine_failures(private, monkeypatch):
    with pytest.raises(ValueError, match="NOT_REGISTERED"):
        E.load("nope", "NFL")
    seen = []

    def sim(event, *, n, seed, inputs=None):
        seen.append(event)
        if event["event_id"] == "ev2":
            raise KeyError("ratings")
        if event["event_id"] == "ev3":
            raise NoModel("NO_MODEL:NO_RATINGS")
        d = JointDraws(sport="CBB", event_id=event["event_id"], n=n, seed=seed, model_version="x", asof_utc=CAP, inputs_sha256="0" * 64)
        return d.add("HOME", "POINTS", [71] * n).add("AWAY", "POINTS", [70] * n)
    rows = T.load_board("CBB", csv_board("CBB", "Duke", "UNC", [fg("SPREAD", -3.5)]))
    rows += [{**rows[0], "dk_event_id": k} for k in ("ev2", "ev3")]
    out = T.run(rows, sport="CBB", engine=E.Engine("x", ("CBB",), sim), book="DK", log=private / "l", n=100, now=NOW)
    assert {e["event"]: e["reason"] for e in out["receipt"]["events"]} == {"ev1": None, "ev2": "ENGINE_ERROR:KeyError", "ev3": "NO_MODEL:NO_RATINGS"}
    assert set(seen[0]) == {"sport", "event_id", "home", "away", "start_utc", "players", "now_utc"}      # no price, no line
    assert "MADE-UP" not in out["card"]


def test_command_line_writes_private_files_once(private, capsys):
    board = private / "b.csv"
    board.write_bytes(cbb()["board"].replace(b"2026-01-04", b"2999-01-04").replace(CAP.replace("2026", "2999").encode(), b"2026-01-04T13:30:00Z"))
    argv = ["--sport", "CBB", "--engine", "demo", "--board", str(board), "--book", "DraftKings", "--log", str(private / "log"),
            "--out", str(private / "run1"), "--n", "500"]
    assert T.main(argv) == 0
    for f in ("card.txt", "receipt.json"):
        assert stat.S_IMODE((private / "run1" / f).stat().st_mode) == 0o600
    assert T.main(argv) == 2 and "NOT_EMPTY" in capsys.readouterr().out
    inside = argv[:-3] + [str(T.Path(T.__file__).parent / "run1")] + argv[-2:]
    assert T.main(inside) == 2 and not (T.Path(T.__file__).parent / "run1").exists()
    assert L.main([str(private / "log")]) == 0 and R.main([str(private / "log")]) == 0
