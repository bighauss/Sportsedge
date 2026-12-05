"""Synthetic contract tests (not evidence of skill)."""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import forward as F

CSV = "rank,team,conf,record,adjoe,adjde,adjt\n1,Ohio St.,B10,5-1,115,95,70\n2,Mount St. Mary's,MAAC,2-4,100,105,64\n3,Cal St. Fullerton,BW,3-3,99,104,68\n"


def test_norm_rules():
    assert F.norm("13 Duke") == "duke"
    assert F.norm("Mount St. Mary's") == F.norm("Mount Saint Mary's") == "mount saint marys"
    assert F.norm("Ohio St.") == "ohio state"
    assert F.norm("Cal St. Fullerton") == "cal state fullerton"
    assert F.norm("Connecticut") == F.norm("UConn")


def test_shrink_only_touches_tempo_and_follows_prereg():
    t = {"team": "x", "games": 3.0, "adjoe": 110.0, "adjde": 100.0, "adj_t": 73.5}
    s = F.shrunk(t)
    assert s["adj_t"] == (3 * 73.5 + 3 * 67.5) / 6 and t["adj_t"] == 73.5
    assert {k: v for k, v in s.items() if k != "adj_t"} == {k: v for k, v in t.items() if k != "adj_t"}


def _fixture(tmp, pre_tip=True, final=True):
    snap = tmp / "t.csv"; snap.write_text(CSV)
    rec = dict(sha256=hashlib.sha256(snap.read_bytes()).hexdigest(), pre_tip=pre_tip, slate_date_ct="2026-12-05")
    (tmp / "r.json").write_text(json.dumps(rec))
    (tmp / "m.csv").write_text("player,team,game,market,line,over_price,under_price,capture_time_ct\n"
                               ",,Mount St. Mary's @ Ohio State,Total,140.5,-110,-110,09:00 CT\n")
    comp = lambda loc, ha, sc: {"homeAway": ha, "score": sc, "team": {"location": loc, "displayName": loc}}
    ev = {"events": [{"id": "1", "date": "2026-12-05T18:00Z", "competitions": [{"neutralSite": False,
          "status": {"type": {"state": "post" if final else "pre", "completed": final}},
          "competitors": [comp("Ohio State", "home", "80"), comp("Mount St. Mary's", "away", "70")]}]}]}
    (tmp / "e.json").write_text(json.dumps(ev))
    return [str(tmp / x) for x in ("t.csv", "r.json", "m.csv", "e.json")]


def test_grade_joins_and_prices_both_arms(tmp_path):
    r = F.grade(*_fixture(tmp_path))
    assert r["n_graded"] == 1
    row = r["rows"][0]
    assert row["y"] == 1.0 and 0 < row["p_A"] < 1 and 0 < row["p_B"] < 1 and abs(row["p_M"] - 0.5) < 1e-9
    assert row["proj_A"] != row["proj_B"]


def test_after_tip_snapshot_voids_slate(tmp_path):
    r = F.grade(*_fixture(tmp_path, pre_tip=False))
    assert r["n_graded"] == 0 and r["excluded"] == {"SNAPSHOT_AFTER_TIP": 1}


def test_not_final_is_counted_not_graded(tmp_path):
    r = F.grade(*_fixture(tmp_path, final=False))
    assert r["excluded"] == {"NOT_FINAL": 1}


def test_tampered_snapshot_refused(tmp_path):
    a = _fixture(tmp_path); Path(a[0]).write_text(CSV + "4,X,Y,1-1,1,1,1\n")
    try:
        F.grade(*a); assert False
    except SystemExit as e:
        assert "SNAPSHOT_HASH_MISMATCH" in str(e)


def test_summary_withholds_inference_under_5_dates(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"slate_date_ct": "d1", "rows": [dict(p_A=.6, p_B=.55, p_M=.5, y=1.0, proj_A=150, proj_B=149, actual=151)]}))
    s = F.summary([str(p)])
    assert s["inference"] == "WITHHELD_FEWER_THAN_5_DATES" and s["checkpoint_1_reached"] is False
