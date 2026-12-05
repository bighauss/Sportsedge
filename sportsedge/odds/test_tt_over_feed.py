"""#669 support feed contract tests. Synthetic; not evidence of skill."""
from sportsedge.odds import tt_over_feed as T

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"
TORVIK = "rank,team,conf,record,adjoe,adjde,adjt\n1,Ohio St.,B10,5-1,115,95,70\n2,Mount St. Mary's,MAAC,2-4,100,105,64\n"


def _run(tmp, spread_line, tt_away=55.5, tt_home=80.5):
    cap = tmp / "c.csv"
    cap.write_text(HDR + f",,Mount St. Mary's @ Ohio State,Spread,{spread_line},-110,-110,17:30 CT\n"
                   f",,Mount St. Mary's @ Ohio State,Total,{tt_away + tt_home},-110,-110,17:30 CT\n"
                   f",Mount St. Mary's,Mount St. Mary's @ Ohio State,Team Total,{tt_away},-110,-110,17:30 CT\n"
                   f",Ohio State,Mount St. Mary's @ Ohio State,Team Total,{tt_home},-110,-110,17:30 CT\n")
    t = tmp / "t.csv"; t.write_text(TORVIK)
    return T.feed(str(cap), str(t))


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
