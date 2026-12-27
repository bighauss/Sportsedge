"""Synthetic box scores only."""
import pytest

from sportsedge.grading import extra_markets as X
from sportsedge.grading import settlement as S


def sel(sport, market, side, line=None, price=100, **kw):
    s = {"sport": sport, "event_id": "g", "market": market, "side": side, "price": price, **kw}
    return s if line is None else {**s, "line": line}


def ev(sport, status="final", **kw):
    return {"sport": sport, "event_id": "g", "status": status, "home_score": 24, "away_score": 17, **kw}


P = {"participated": True}


def go(s, e, p=None):
    r = X.settle_any(s, e, p)
    assert r.official_counted == 0 and r.approved_stake_u == 0
    return r.result, r.reason


def test_existing_markets_go_to_settlement_unchanged():
    s, e = sel("NFL", "spread", "home", -7), ev("NFL")
    assert X.settle_any(s, e) == S.settle(s, e) and X.settle_any(s, e).result == "P"


def test_quarter_lines_grade_as_plain_lines_on_sacks_only():
    """price_board takes 0.25 and 0.75 sacks as lines that cannot push; settlement must read them the same way."""
    e = ev("NFL")
    for made, line, side in ((0, .25, "under"), (.5, .25, "over"), (.5, .75, "under"), (1, .75, "over"), (1.5, 1.25, "over")):
        box = {"d": {**P, "def_sacks": made, "tackles_combined": 7}}
        assert go(sel("NFL", "sacks", side, line, player_id="d"), e, box) == ("W", None)
        assert go(sel("NFL", "sacks", {"over": "under", "under": "over"}[side], line, player_id="d"), e, box) == ("L", None)
    for bad in (sel("NFL", "tackles_assists", "over", 7.25, player_id="d"), sel("NFL", "sacks", "over", .3, player_id="d"),
                sel("NFL", "sacks", "over", -.25, player_id="d"), sel("NFL", "total", "over", 44.25)):
        with pytest.raises(S.SettlementInputError):
            X.settle_any(bad, e, box)


def test_football_extras_and_missing_evidence():
    box = {"k": {**P, "fg_made": 3, "xp_made": 2}, "d": {**P, "def_sacks": .5, "tackles_combined": 7}, "out": {"participated": False}}
    e = ev("NFL")
    assert go(sel("NFL", "kicking_points", "over", 10.5, player_id="k"), e, box) == ("W", None)
    assert go(sel("NFL", "kicking_points", "over", 11, player_id="k"), e, box) == ("P", None)
    assert go(sel("NFL", "sacks", "over", .5, player_id="d"), e, box) == ("P", None)
    assert go(sel("NFL", "sacks", "under", .5, player_id="k"), e, box) == ("UNGRADED", "PLAYER_STAT_MISSING")
    assert go(sel("NFL", "tackles_assists", "under", 7.5, player_id="d"), e, box)[0] == "W"
    assert go(sel("NFL", "sacks", "over", .5, player_id="out"), e, box)[0] == "VOID"
    assert go(sel("NFL", "sacks", "over", .5, player_id="nobody"), e, box)[0] == "UNGRADED"
    assert go(sel("NFL", "sacks", "over", .5, player_id="d"), ev("NFL", "in_progress"), box) == ("UNGRADED", "EVENT_NOT_FINAL")
    for bad in (sel("NFL", "sacks", "yes", .5, player_id="d"), sel("NFL", "sacks", "over", player_id="d"),
                sel("NFL", "sacks", "over", .5), sel("NFL", "double_double", "yes", player_id="d")):
        with pytest.raises(S.SettlementInputError):
            X.settle_any(bad, ev("NFL", "cancelled"), box)
    with pytest.raises(S.SettlementInputError, match="BAD_PLAYER_STAT"):
        X.settle_any(sel("NFL", "sacks", "over", .5, player_id="z"), e, {"z": {**P, "def_sacks": .3}})


def test_first_td_needs_a_complete_order_that_agrees_with_the_box():
    box = {"a": {**P, "rushing_tds": 1}, "b": {**P, "receiving_tds": 1}, "c": {**P, "rushing_tds": 0}}
    s = lambda p, side="yes": sel("NFL", "first_td", side, player_id=p)
    e = ev("NFL", td_order=["a", "b"], td_order_complete=True)
    assert [go(s(p), e, box)[0] for p in "abc"] == ["W", "L", "L"] and go(s("b", "no"), e, box)[0] == "W"
    assert go(s("a"), ev("NFL", td_order=["a", "b"]), box) == ("UNGRADED", "TD_ORDER_MISSING")
    assert go(s("a"), ev("NFL", td_order=["a"], td_order_complete=True), box) == ("UNGRADED", "TD_ORDER_DISAGREES_WITH_BOX")
    assert go(s("a"), ev("NFL", td_order=[None, "a", "b"], td_order_complete=True), box) == ("UNGRADED", "FIRST_TD_SCORER_UNKNOWN")
    assert go(s("c"), ev("NFL", td_order=[], td_order_complete=True), {"c": P}) == ("L", "NO_TOUCHDOWN_SCORED")


def test_cbb_doubles():
    box = {"p": {**P, "points": 12, "rebounds": 10, "assists": 9, "steals": 0, "blocks": 1}, "q": {**P, "points": 30}}
    assert go(sel("CBB", "double_double", "yes", player_id="p"), ev("CBB"), box)[0] == "W"
    assert go(sel("CBB", "triple_double", "no", player_id="p"), ev("CBB"), box)[0] == "W"
    assert go(sel("CBB", "double_double", "yes", player_id="q"), ev("CBB"), box) == ("UNGRADED", "PLAYER_STAT_MISSING")
    assert go(sel("CBB", "pa", "over", 21, player_id="p"), ev("CBB"), box)[0] == "P"


INN = [[0, 0], [1, 0], [0, 2], [0, 0], [1, 0], [0, 0], [0, 1], [0, 0], [0, None]]   # away 2, home 3; F5 2-2


def mlb(inn=INN, a=2, h=3, **kw):
    return {"sport": "MLB", "event_id": "g", "status": "final", "innings": inn, "away_score": a, "home_score": h, **kw}


def test_mlb_periods():
    m = lambda *a, **k: go(sel("MLB", *a, **k), mlb())
    assert m("moneyline", "home")[0] == "W" and m("spread", "home", -1.5)[0] == "L" and m("total", "over", 5)[0] == "P"
    assert m("moneyline", "home", period="F5") == ("P", "F5_TIE") and m("spread", "away", .5, period="F5")[0] == "W"
    assert m("team_total", "under", 2.5, team="home", period="F5")[0] == "W"
    assert m("nrfi", "yes")[0] == "W" and m("yrfi", "yes")[0] == "L"
    short = mlb(INN[:5], 2, 2, )
    assert go(sel("MLB", "total", "over", 3.5), {**short, "status": "shortened"}) == ("UNGRADED", "REGULATION_NOT_COMPLETE")
    assert go(sel("MLB", "total", "over", 3.5, period="F5"), {**short, "status": "shortened"})[0] == "W"
    assert go(sel("MLB", "total", "over", 3.5), mlb(None)) == ("UNGRADED", "INNINGS_MISSING")
    with pytest.raises(S.SettlementInputError, match="INNINGS_DO_NOT_SUM"):
        X.settle_any(sel("MLB", "total", "over", 3.5), mlb(h=4))
    with pytest.raises(S.SettlementInputError):
        X.settle_any(sel("MLB", "total", "over", 3.5, period="1H"), mlb())


def test_mlb_players():
    box = {"sp": {**P, "started": True, "pitcher_k": 7, "pitcher_er": 2}, "rp": {**P, "started": False, "pitcher_k": 1},
           "b": {**P, "hits": 2, "runs": 1, "rbi": 0}}
    m = lambda *a, **k: go(sel("MLB", *a, **k), mlb(), box)
    assert m("pitcher_k", "over", 6.5, player_id="sp")[0] == "W" and m("pitcher_k", "over", .5, player_id="rp")[0] == "VOID"
    assert m("hits_runs_rbi", "over", 3, player_id="b")[0] == "P"
    assert m("total_bases", "over", 1.5, player_id="b") == ("UNGRADED", "PLAYER_STAT_MISSING")


def g(finish, r1, **kw):
    return {"started": True, "made_cut": True, "finish": finish, "completed_rounds": 4, "total_strokes": 270 + finish,
            "rounds": {"R1": r1}, **kw}


def pga(**kw):
    f = {"w": g(1, 68), "a": g(2, 66), "b": g(2, 66), "c": g(2, 70), "d": g(5, 71), "cut": g(9, 75, made_cut=False, withdrawn=False),
         "wd": g(9, 74, withdrawn=True), "dns": {"started": False}}
    for k in ("cut", "wd"):
        f[k].update(finish=None, completed_rounds=2)
    f["wd"]["made_cut"] = None
    return {"sport": "PGA", "event_id": "g", "status": "final", "holes_completed": 72, "official_result": True,
            "field_complete": True, "playoff_held": False, "field": f, **kw}


def test_golf_dead_heat_pays_part_of_the_stake():
    s = sel("PGA", "top_5", "yes", price=300, player_id="a")
    assert go(s, pga())[0] == "W"
    X.TOP_N["top_3"] = 3
    X.GOLF_YES.add("top_3")
    try:
        r = X.settle_any(sel("PGA", "top_3", "yes", price=300, player_id="a"), pga())
        assert r.result == "DEAD_HEAT" and r.profit_units == pytest.approx(2 / 3 * 4 - 1)
        assert go(sel("PGA", "top_3", "yes", player_id="d"), pga())[0] == "L"
    finally:
        del X.TOP_N["top_3"]
        X.GOLF_YES.discard("top_3")
    r = X.settle_any(sel("PGA", "first_round_leader", "yes", price=400, player_id="a"), pga())
    assert r.result == "DEAD_HEAT" and r.profit_units == pytest.approx(1.5)


def test_golf_outright_cut_withdrawal_and_matchups():
    m = lambda *a, e=None, **k: go(sel("PGA", *a, **k), e or pga())
    assert m("outright", "yes", player_id="w")[0] == "W" and m("outright", "yes", player_id="a")[0] == "L"
    assert m("make_cut", "no", player_id="cut")[0] == "W" and m("make_cut", "yes", player_id="wd")[0] == "UNGRADED"
    # Withdrew before the cut: the YES side loses, but the rules module does not decide the "misses the cut" side.
    e = pga()
    e["field"]["wd"]["made_cut"] = False
    assert m("make_cut", "yes", e=e, player_id="wd")[0] == "L"
    assert m("make_cut", "no", e=e, player_id="wd") == ("UNGRADED", "WITHDREW_BEFORE_THE_CUT_NO_SIDE_NOT_DECIDED_BY_RULES")
    del e["field"]["cut"]["withdrawn"]                                      # unknown is not "did not withdraw"
    assert m("make_cut", "no", e=e, player_id="cut") == ("UNGRADED", "WITHDRAWAL_STATUS_UNKNOWN")
    e["field"]["wd"]["made_cut"] = True                                     # withdrew after making it
    assert m("make_cut", "no", e=e, player_id="wd")[0] == "L"
    assert m("top_20", "yes", player_id="cut") == ("L", "MISSED_CUT") and m("top_20", "yes", player_id="wd")[0] == "L"
    assert m("top_20", "yes", player_id="dns")[0] == "VOID" and m("top_20", "yes", player_id="ghost")[0] == "UNGRADED"
    assert m("matchup", "yes", player_id="a", opponents=["d"])[0] == "W" and m("matchup", "yes", player_id="a", opponents=["b"])[0] == "P"
    assert m("matchup", "yes", player_id="a", opponents=["dns"])[0] == "VOID"
    assert m("matchup", "yes", player_id="a", opponents=["b"], period="R1")[0] == "P"
    assert m("three_ball", "yes", player_id="a", opponents=["b", "c"], period="R1")[0] == "DEAD_HEAT"
    assert m("round_strokes", "under", 68.5, player_id="w", period="R1")[0] == "W"
    assert m("round_strokes", "under", 68.5, player_id="w", period="R2")[0] == "UNGRADED"
    assert m("top_5", "yes", player_id="a", e=pga(field_complete=False)) == ("UNGRADED", "FIELD_NOT_COMPLETE")
    assert m("outright", "yes", player_id="w", e=pga(holes_completed=18))[0] == "VOID"
    assert m("outright", "yes", player_id="w", e=pga(playoff_held=None)) == ("UNGRADED", "PLAYOFF_STATUS_UNKNOWN")
    broken = pga()
    broken["field"]["b"]["finish"] = 7
    assert m("top_5", "yes", player_id="d", e=broken) == ("UNGRADED", "FINISH_RANKS_DO_NOT_ADD_UP")


def test_nflverse_evidence():
    row = {"season": 2026, "week": 1, "player_id": "a", "team": "KC", "fg_made": 2, "pat_made": float("nan"), "def_sacks": 1.5,
           "def_tackles_solo": 3, "def_tackles_with_assist": 1, "def_tackle_assists": 2}
    r = X.nflverse_extras([row], 2026, 1)["a"]
    assert r["tackles_combined"] == 6 and "xp_made" not in r
    play = lambda i, h, a, **k: {"game_id": "g", "play_id": i, "total_home_score": h, "total_away_score": a, "home_score": 7, "away_score": 0, **k}
    c = dict(complete_pass=1, receiver_player_id="r", passer_player_id="q")
    rows = [play(1, 0, 0, yards_gained=12, **c), play(2, 6, 0, yards_gained=30, touchdown=1, td_player_id="r", **c), play(3, 7, 0)]
    e, longest = X.nflverse_pbp_evidence(rows)
    assert e == {"td_order": ["r"], "td_order_complete": True} and longest["q"]["longest_completion"] == 30
    assert X.nflverse_pbp_evidence(rows[:2])[0]["td_order_complete"] is False
    rows[1]["lateral_reception"] = 1
    assert "longest_reception" not in X.nflverse_pbp_evidence(rows)[1]["r"]


def test_a_line_that_arrives_as_text_settles_like_the_number():
    # settlement.py reads "-1.5" for football; baseball and golf crashed on it.
    inn = [[0, 0], [1, 0], [0, 2], [0, 0], [1, 0], [0, 0], [0, 1], [0, 0], [0, None]]
    e = ev("MLB", home_score=3, away_score=2, innings=inn)
    box = {"p": {**P, "hits": 2, "started": True}}
    for kw in (dict(market="spread", side="home", line=-1.5), dict(market="total", side="over", line=8.5), dict(market="team_total", side="over", line=2.5, team="home"),
               dict(market="total", side="over", line=3.5, period="F5"), dict(market="spread", side="away", line=.5, period="F5"),
               dict(market="hits", side="over", line=1.5, player_id="p")):
        s = {"sport": "MLB", "event_id": "g", "price": 100, **kw}
        a, b = X.settle_any(s, e, box), X.settle_any({**s, "line": str(kw["line"])}, e, box)
        assert (a.result, a.graded_value) == (b.result, b.graded_value) and a.result in "WL", kw
    g = {"sport": "PGA", "event_id": "g", "status": "final", "holes_completed": 72, "official_result": True, "field": {"a": {"started": True, "rounds": {"R1": 70}}}}
    assert go(sel("PGA", "round_strokes", "over", "69.5", player_id="a", period="R1"), g)[0] == "W"
