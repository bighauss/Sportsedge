"""Capture -> board contract tests (synthetic + real-format). Not evidence of skill."""
import csv, json
from pathlib import Path
from sportsedge.odds import capture_board as B

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"
TORVIK = "rank,team,conf,record,adjoe,adjde,adjt\n1,Ohio St.,B10,5-1,115,95,70\n2,Mount St. Mary's,MAAC,2-4,100,105,64\n"


def _cap(tmp, body):
    p = tmp / "cbb_lines_20261205_morning.csv"; p.write_text(HDR + body); return str(p)


def test_every_row_gets_exactly_one_status(tmp_path):
    cap = _cap(tmp_path, ",,Mount St. Mary's @ Ohio State,Spread,-12.5,-110,-110,09:00 CT\n"
                         ",,Mount St. Mary's @ Ohio State,Total,140.5,-110,\n"
                         "Some Guy,Ohio State,Mount St. Mary's @ Ohio State,Points,10.5,-120,-105,09:00 CT\n"
                         ",,Illinois @ Ohio State,Total,140.5,-110,-110,09:00 CT\n")
    t = tmp_path / "t.csv"; t.write_text(TORVIK)
    price, _ = B.cbb_model(str(t))
    rows, _ = B.board(cap, "cbb", price)
    st = {(r["family"], r["game"].split(" @ ")[0]): r["status"] for r in rows}
    assert st[("SPREAD", "Mount St. Mary's")] == "PRICED"
    assert st[("UNPARSEABLE", "")] == "NO_PRICE" and len(rows) == 4
    assert st[("PLAYER_POINTS", "Mount St. Mary's")] == "ANCHOR_ONLY"
    assert st[("TOTAL", "Illinois")] == "EXCLUDED"
    assert all(r["status"] in ("PRICED", "ANCHOR_ONLY", "NO_PRICE", "QUARANTINED", "EXCLUDED") for r in rows)


def test_priced_row_reports_market_beside_model(tmp_path):
    cap = _cap(tmp_path, ",,Mount St. Mary's @ Ohio State,Spread,-12.5,-110,-110,09:00 CT\n")
    t = tmp_path / "t.csv"; t.write_text(TORVIK)
    rows, _ = B.board(cap, "cbb", B.cbb_model(str(t))[0])
    r = rows[0]
    assert abs(r["p_market"] - 0.5) < 1e-9 and 0 < r["p_model"] < 1 and abs(r["edge"] - (r["p_model"] - 0.5)) < 1e-3


def test_no_model_sport_is_anchor_only_with_reason(tmp_path):
    cap = _cap(tmp_path, ",,KC Chiefs @ LA Rams,Spread,2.5,-113,-106,09:00 AM\n")
    rows, _ = B.board(cap, "nfl", None)
    assert rows[0]["status"] == "ANCHOR_ONLY" and "research-only" in rows[0]["reason"]


def test_cli_writes_board_and_summary(tmp_path):
    cap = _cap(tmp_path, ",,KC Chiefs @ LA Rams,Total,47.5,-110,-110,09:00 AM\n")
    B.main([cap, "--sport", "nfl", "--out", str(tmp_path / "o")])
    s = json.loads((tmp_path / "o" / "board_cbb_lines_20261205_morning.json").read_text())
    assert s["by_status"] == {"ANCHOR_ONLY": 1} and s["status"].startswith("RESEARCH_ONLY")
    assert len(list(csv.DictReader(open(tmp_path / "o" / "board_cbb_lines_20261205_morning.csv")))) == 1
