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
    assert rows[0]["status"] == "ANCHOR_ONLY" and "--model-rows" in rows[0]["reason"]


def test_cli_writes_board_and_summary(tmp_path):
    cap = _cap(tmp_path, ",,KC Chiefs @ LA Rams,Total,47.5,-110,-110,09:00 AM\n")
    B.main([cap, "--sport", "nfl", "--out", str(tmp_path / "o")])
    s = json.loads((tmp_path / "o" / "board_cbb_lines_20261205_morning.json").read_text())
    assert s["by_status"] == {"ANCHOR_ONLY": 1} and s["status"].startswith("RESEARCH_ONLY")
    assert len(list(csv.DictReader(open(tmp_path / "o" / "board_cbb_lines_20261205_morning.csv")))) == 1


# ---- --model-rows: frozen-model outputs joined read-only (L1 / N2 / CBB props). Synthetic, not evidence of skill.
import hashlib as _h
import pytest as _pt


def _nfl(tmp):
    return _cap(tmp, ",,KC Chiefs @ LA Rams,Spread,2.5,-113,-106,09:00 AM\n"
                     "Rashee Rice,KC,KC Chiefs @ LA Rams,Anytime TD,,+150,,09:00 AM\n"
                     "Rashee Rice,KC,KC Chiefs @ LA Rams,Receptions,5.5,-120,-110,09:00 AM\n")


def _sha(p):
    return _h.sha256(Path(p).read_bytes()).hexdigest()


def _l1(tmp, cap, rows):
    p = tmp / "l1.json"; p.write_text(json.dumps(dict(schema="nfl-leans-record-v1", capture_sha256=_sha(cap), rows=rows)))
    return str(p)


def test_l1_join_by_row_two_sided_and_one_sided(tmp_path):
    cap = _nfl(tmp_path)
    l1 = _l1(tmp_path, cap, [dict(row=2, market="Spread", player="", model_p_over=0.6, status="GAME"),
                             dict(row=3, market="Anytime TD", player="Rashee Rice", model_p_over=0.45, status="ATD"),
                             dict(row=4, market="Receptions", player="Rashee Rice", model_p_over=None,
                                  status="N2_MARKET_SEE_N2_RECORD")])
    ext, note = B.external_model([l1], _sha(cap))
    rows, _ = B.board(cap, "nfl", None, ext)
    s, atd, rec = rows
    assert s["status"] == "PRICED" and s["p_model"] == 0.6 and s["p_market"] is not None
    assert atd["status"] == "MODEL_ONE_SIDED" and atd["p_market"] is None and atd["p_market_raw"] == 0.4
    assert atd["edge_vs_raw"] == 0.05 and "not de-vigged" in atd["reason"]
    assert rec["status"] == "ANCHOR_ONLY" and rec["reason"] == "L1:N2_MARKET_SEE_N2_RECORD"


def test_model_rows_for_another_capture_stop_the_run(tmp_path):
    cap = _nfl(tmp_path)
    p = tmp_path / "l1.json"; p.write_text(json.dumps(dict(schema="nfl-leans-record-v1", capture_sha256="0" * 64, rows=[])))
    with _pt.raises(SystemExit, match="MODEL_ROWS_CAPTURE_MISMATCH"):
        B.external_model([str(p)], _sha(cap))
    q = tmp_path / "x.json"; q.write_text(json.dumps(dict(capture_sha256=_sha(cap), rows=[dict(a=1)])))
    with _pt.raises(SystemExit, match="MODEL_ROWS_UNKNOWN_SCHEMA"):
        B.external_model([str(q)], _sha(cap))


def test_l1_row_number_pointing_at_a_different_row_is_refused(tmp_path):
    cap = _nfl(tmp_path)
    l1 = _l1(tmp_path, cap, [dict(row=2, market="Total", player="", model_p_over=0.6, status="GAME")])
    rows, _ = B.board(cap, "nfl", None, B.external_model([l1], _sha(cap))[0])
    assert rows[0]["status"] == "ANCHOR_ONLY" and rows[0]["reason"] == "MODEL_ROW_MISMATCH"


def test_n2_join_wins_over_l1_pointer_and_two_priced_models_conflict(tmp_path):
    cap = _nfl(tmp_path)
    l1 = _l1(tmp_path, cap, [dict(row=4, market="Receptions", player="Rashee Rice", model_p_over=None,
                                  status="N2_MARKET_SEE_N2_RECORD")])
    n2row = dict(game="KC Chiefs @ LA Rams", player="Rashee Rice", market="Receptions", line="5.5", over_price="-120",
                 under_price="-110", p_n2=0.52, status="ENROLLED", reasons=[])
    n2 = tmp_path / "n2.json"; n2.write_text(json.dumps(dict(freeze_utc="x", input_sha256=dict(capture=_sha(cap)), rows=[n2row])))
    rows, _ = B.board(cap, "nfl", None, B.external_model([l1, str(n2)], _sha(cap))[0])
    assert rows[2]["status"] == "PRICED" and rows[2]["p_model"] == 0.52 and rows[2]["reason"] == ""
    l1b = _l1(tmp_path, cap, [dict(row=4, market="Receptions", player="Rashee Rice", model_p_over=0.7, status="X")])
    rows, _ = B.board(cap, "nfl", None, B.external_model([l1b, str(n2)], _sha(cap))[0])
    assert rows[2]["status"] == "ANCHOR_ONLY" and rows[2]["reason"] == "MODEL_ROWS_CONFLICT"


def test_cbb_props_join_needs_a_unique_key(tmp_path):
    cap = _cap(tmp_path, "Some Guy,Ohio State,Mount St. Mary's @ Ohio State,Points,10,-120,,09:00 CT\n"
                         "Some Guy,Ohio State,Mount St. Mary's @ Ohio State,Points,15,+150,,09:00 CT\n")
    base = dict(player="Some Guy", game="Mount St. Mary's @ Ohio State", market="Points", status="PRICED")
    pr = [dict(base, line="10", over_price="-120", p_model=0.6), dict(base, line="15", over_price="+150", p_model=0.3),
          dict(base, line="15", over_price="+150", p_model=0.31)]
    p = tmp_path / "props.json"; p.write_text(json.dumps(dict(slate_date_ct="2026-12-05", capture_sha256=_sha(cap), rows=pr)))
    rows, _ = B.board(cap, "cbb", None, B.external_model([str(p)], _sha(cap))[0])
    assert rows[0]["status"] == "MODEL_ONE_SIDED" and rows[0]["p_model"] == 0.6
    assert rows[1]["status"] == "NO_PRICE" and rows[1]["reason"].endswith("MODEL_ROW_AMBIGUOUS")
