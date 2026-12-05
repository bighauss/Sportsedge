"""#669 support feed contract tests. Synthetic; not evidence of skill."""
from sportsedge.odds import tt_over_feed as T

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"
TORVIK = "rank,team,conf,record,adjoe,adjde,adjt\n1,Ohio St.,B10,5-1,115,95,70\n2,Mount St. Mary's,MAAC,2-4,100,105,64\n"


import json

ESPN = {"events": [{"id": "1", "date": "2099-01-01T00:00Z", "competitions": [{"neutralSite": False, "status": {"type": {"state": "pre"}},
        "competitors": [{"homeAway": "home", "score": "0", "team": {"location": "Ohio State", "displayName": "Ohio State Buckeyes"}},
                        {"homeAway": "away", "score": "0", "team": {"location": "Mount St. Mary's", "displayName": "Mount St. Mary's Mountaineers"}}]}]}]}


def _run(tmp, spread_line, tt_away=55.5, tt_home=80.5, tip="2099-01-01T00:00Z", receipt=None):
    cap = tmp / "c.csv"
    cap.write_text(HDR + f",,Mount St. Mary's @ Ohio State,Spread,{spread_line},-110,-110,17:30 CT\n"
                   f",,Mount St. Mary's @ Ohio State,Total,{tt_away + tt_home},-110,-110,17:30 CT\n"
                   f",Mount St. Mary's,Mount St. Mary's @ Ohio State,Team Total,{tt_away},-110,-110,17:30 CT\n"
                   f",Ohio State,Mount St. Mary's @ Ohio State,Team Total,{tt_home},-110,-110,17:30 CT\n")
    t = tmp / "t.csv"; t.write_text(TORVIK)
    e = tmp / "e.json"
    if tip is not None:
        ev = json.loads(json.dumps(ESPN)); ev["events"][0]["date"] = tip; e.write_text(json.dumps(ev))
    return T.feed(str(cap), str(t), str(e) if tip is not None else None, **({"receipt": receipt} if receipt else {}))


def test_roles_from_closing_home_spread(tmp_path):
    r = _run(tmp_path, -20.5, tt_away=40.5, tt_home=60.5)  # low lines -> both Overs +EV
    roles = {c["team"]: c["role"] for c in r["candidates"]}
    assert roles == {"Mount St. Mary's": "away_underdog", "Ohio State": "home_favourite"}
    assert [c["h1_cell"] for c in r["candidates"] if c["team"] == "Mount St. Mary's"] == [True]
    assert r["selection_identity_certified"] is False


def test_pickem_gets_no_role(tmp_path):
    r = _run(tmp_path, 0, tt_away=40.5, tt_home=40.5)
    assert not r["candidates"] and {c["reason"] for c in r["census"]} == {"PICKEM_NO_ROLE"}


def test_negative_ev_is_censused_not_dropped(tmp_path):
    r = _run(tmp_path, -20.5, tt_away=90.5, tt_home=120.5)
    assert not r["candidates"] and len(r["census"]) == 2


def test_platt_sidecar_uses_frozen_constants():
    assert abs(T.platt(0.5) - 1 / (1 + 2.718281828459045 ** 0.0066)) < 1e-9


def test_no_tip_time_or_already_tipped_never_enrolled(tmp_path):
    r = _run(tmp_path, -20.5, tt_away=40.5, tt_home=60.5, tip=None)
    assert not r["candidates"] and {c["reason"] for c in r["census"]} == {"TIP_TIME_UNKNOWN"}
    r = _run(tmp_path, -20.5, tt_away=40.5, tt_home=60.5, tip="2020-01-01T00:00Z")
    assert not r["candidates"] and {c["reason"] for c in r["census"]} == {"TIPPED_BEFORE_PREDICTION"}


def test_committed_receipt_keeps_669_blocked_and_counts_nothing(tmp_path):
    r = _run(tmp_path, -20.5, tt_away=40.5, tt_home=60.5)
    assert r["counted_rows"] == 0 and r["enrollment"]["state"] == "BLOCKED_PRE_ENROLLMENT"
    assert {"platt_fit_dataset_sha256", "platt_fit_row_mapping_sha256", "designated_close_operator_receipt"} <= set(r["enrollment"]["missing"])
    assert all(c["tip_utc"] for c in r["candidates"])


def test_receipt_with_other_platt_constants_is_refused(tmp_path):
    full = {k: "x" for k in T.RECEIPT_REQUIRED} | {"platt_a": -0.0066, "platt_b": 0.4914}
    p = tmp_path / "r.json"; p.write_text(json.dumps(full))
    assert T.enrollment_gate(p) == {"state": "RECEIPT_COMPLETE", "missing": []}
    p.write_text(json.dumps(full | {"platt_b": 0.5}))
    assert T.enrollment_gate(p)["missing"] == ["platt_constants_match_frozen"]
