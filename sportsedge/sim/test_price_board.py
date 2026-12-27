import numpy as np
import pytest

from sportsedge.sim import JointDraws
from sportsedge.sim.price_board import (price_board, rows_from_cbb, rows_from_cfb, rows_from_nfl, top_n_share)

ASOF, CAP, TIP = "2026-01-01T12:00:00Z", "2026-01-01T13:00:00Z", "2026-01-01T18:00:00Z"


def mk(sport="CBB", n=4, **cols):
    return JointDraws(sport=sport, event_id="1", n=n, seed=1, model_version="t", asof_utc=ASOF, inputs_sha256="0" * 64)


def game(sport="CBB"):
    d = mk(sport)
    d.add("HOME", "POINTS", [80, 69, 75, 60]).add("AWAY", "POINTS", [70, 71, 70, 70])
    d.add("p", "POINTS", [20, 10, 12, 9]).add("p", "REBOUNDS", [10, 9, 10, 2]).add("p", "ASSISTS", [1, 10, 3, 2])
    return d.add("p", "STEALS", [0] * 4).add("p", "BLOCKS", [0] * 4)


def row(market, line="", a="-110", b="-110", **kw):
    return {"sport": "CBB", "away": "A", "home": "B", "market": market, "line": line, "price_a": a, "price_b": b,
            "period": "FG", "player": "", "dk_event_id": "1", "tip_utc": TIP, "captured_utc": CAP, **kw}


def one(r, d=None, **kw):
    return price_board({"1": d or game(r["sport"])}, [r], **kw)["rows"][0]


def test_spread_ev_is_push_aware_and_official_weight_is_zero():
    r = one(row("SPREAD", "-5"))                      # margins 10, -2, 5, -10 -> win, loss, push, loss
    home, away = r["sides"]
    assert (home["p_win"], home["p_push"], home["p_loss"]) == (.25, .25, .5)
    assert home["ev_model"] == pytest.approx(.25 * 100 / 110 - .5)
    assert away["p_win"] == .5 and home["p_market"] == pytest.approx(.5)
    assert home["edge"] == pytest.approx(1 / 3 - .5)
    # weight 0: the official number is the market's, whose EV at the posted price is only the vig
    assert home["p_official"] == pytest.approx(.375) and home["ev_official"] < 0
    assert r["stake_u"] == 0 and r["exposure_group"] == "1:side"


def test_one_sided_price_has_no_novig_and_no_edge():
    r = one(row("PLAYER_POINTS_AT_LEAST", "10", "+100", "", player="P", player_id="p"))
    assert r["reason"] == "ONE_SIDED_PRICE_NO_NOVIG_NO_EDGE" and len(r["sides"]) == 1
    s = r["sides"][0]
    assert s["p_win"] == .75 and s["p_market"] is s["edge"] is s["p_official"] is None and s["input_gap"]


def test_every_row_comes_back_with_a_named_reason():
    rows = [row("TOTAL", "139.5"), row("TOTAL", "nan"), row("TOTAL", "140", b="abc"), row("ML", a="-300", b="+240"),
            row("ML", away="Bradley"), row("points", "9.5", player="Q"), row("SPREAD", "-5", period="H1"),
            row("TOTAL", "140", captured_utc=TIP), row("coin_toss"), row("TOTAL", "140", dk_event_id="9")]
    out = price_board({"1": game()}, rows)
    assert out["denominator"] == 10 == len(out["rows"]) == sum(out["counts"].values())
    assert [r["state"] for r in out["rows"]] == ["PRICED", "NO_PRICE", "NO_PRICE", "WITHHELD", "WITHHELD", "NO_MODEL",
                                                 "NO_MODEL", "NO_PRICE", "NO_PRICE", "NO_MODEL"]
    assert all(r["reason"] for r in out["rows"][1:])
    assert price_board({"1": game()}, [rows[3]], owner_scope=False)["counts"]["PRICED"] == 1


def test_ladder_check_and_whole_line_push():
    rows = [row("TOTAL", "140"), row("ALT_TOTAL", "145", "+150", "-180"), row("ALT_TOTAL", "150", "-200", "+170"),
            row("ALT_TOTAL", "140", "-110", "-110")]
    out = price_board({"1": game()}, rows)["rows"]
    assert out[0]["sides"][0]["p_push"] == .25
    assert out[2]["reason"].startswith("ALT_LADDER_NOT_MONOTONE") and out[3]["reason"].startswith("ALT_DUPLICATES_MAIN")


def test_combos_doubles_and_name_resolution():
    find = lambda r: {"P": "p"}.get(r["player"])
    assert one(row("Pts + Reb + Ast", "28.5", player="P"), resolve_player=find)["sides"][0]["p_win"] == .5
    r = one(row("double-double", player="P"), resolve_player=find)
    assert r["sides"][0]["p_win"] == .75 and r["exposure_group"] == "1:p"
    assert one(row("triple-double", player="P"), resolve_player=find)["sides"][0]["p_win"] == 0


def test_regulation_tie_is_not_a_full_game():
    d = mk().add("HOME", "POINTS", [70, 71, 72, 73]).add("AWAY", "POINTS", [70, 70, 70, 70])
    assert one(row("TOTAL", "140.5"), d)["reason"] == "NO_MODEL:OVERTIME_NOT_RESOLVED"


def test_bare_team_total_needs_its_team():
    assert one(row("Alt Team Total", "72", team="B"))["market"] == "ALT_TT_HOME"
    assert one(row("Team Total", "72"))["reason"] == "TEAM_OF_TEAM_TOTAL_UNKNOWN"
    assert one(row("Moneyline"))["market"] == "ML"


def test_every_board_name_leads_to_a_priced_family():
    from sportsedge.sim import price_board as B
    known = {*B.STATS, *B.SIDE_MARKETS, *B.TOTAL_MARKETS, *B.AT_LEAST_TDS, *B.DOUBLES, *B.FLAG_STATS}
    assert set(B.NAMES.values()) <= known


def test_model_asof_after_start_is_refused():
    d = JointDraws(sport="CBB", event_id="1", n=1, seed=1, model_version="t", asof_utc=TIP, inputs_sha256="0" * 64)
    d.add("HOME", "POINTS", [1]).add("AWAY", "POINTS", [0])
    assert one(row("TOTAL", "10"), d)["reason"] == "NO_MODEL:MODEL_ASOF_AFTER_START"


def golf():
    d = mk("PGA", 2)
    for p, f, r1 in (("a", [1, 1], [66, 70]), ("b", [2, 5], [66, 71]), ("c", [2, 2], [70, 69]), ("d", [2, 3], [71, 72]),
                     ("e", [5, 3], [72, 73])):
        d.add(p, "FINISH", f).add(p, "STROKES", r1, "R1")
    return d


def test_golf_dead_heat_share_and_first_round_leader():
    d = golf()
    assert list(top_n_share(d, "b", 3)) == [2 / 3, 0]          # three tied 2nd for two places
    assert list(top_n_share(d, "d", 3)) == [2 / 3, .5]
    g = dict(sport="PGA", b="")
    r = one(row("outright", a="+900", player_id="a", **g), d)
    assert r["sides"][0]["p_win"] == 1 and r["owner_price_scope"] == "NO_RULING_FOR_SPORT"
    assert one(row("first_round_leader", player_id="a", **g), d)["sides"][0]["p_win"] == .25
    m = one(row("matchup", player_id="a", opponents="b", sport="PGA", period="R1"), d)["sides"]
    assert (m[0]["p_win"], m[0]["p_push"]) == (.5, .5)
    d2 = mk("PGA", 1).add("a", "FINISH", [3]).add("b", "FINISH", [1])
    assert "FIELD_RANKS_INCOMPLETE" in one(row("top_5", player_id="a", **g), d2)["reason"]
    d3 = mk("PGA", 1).add("a", "FINISH", [1]).add("b", "FINISH", [1])
    assert "PLAYOFF_NOT_RESOLVED" in one(row("outright", player_id="a", **g), d3)["reason"]


def test_void_draws_unfinished_rounds_and_a_sport_settler():
    d = mk().add("p", "POINTS", [20, 5, 0, 0]).add("p", "PLAYED", [1, 1, 0, 0])
    r = one(row("points", "10.5", player_id="p"), d)["sides"]
    assert [(s["p_win"], s["p_push"]) for s in r] == [(.25, .5), (.25, .5)]
    g = mk("PGA", 2).add("a", "STROKES", [70, 0], "R1").add("b", "STROKES", [71, 71], "R1")
    m = row("matchup", player_id="a", opponents="b", sport="PGA", period="R1")
    assert one(m, g)["reason"] == "NO_MODEL:UNFINISHED_ROUNDS_NEED_A_GOLF_SETTLER"
    half = (np.array([1., 0.]), np.array([False, True])), (np.array([0., 0.]), np.array([False, True]))
    out = one(m, g, settlers={"PGA": lambda *a: half})
    assert out["state"] == "PRICED" and out["sides"][0]["p_push"] == .5


def test_nfl_and_cfb_formats_become_the_same_row():
    rows = rows_from_nfl("home,away,market,period,side,line,price_a,price_b\nKC,DEN,spread,FG,away,3.5,-105,-115\n"
                         "KC,DEN,team_total,1H,away,10.5,-110,-110\n",
                         "player,team,market,line,price_over,price_under\nX,KC,rec yds,50.5,-110,-110\nY,NE,rec yds,1.5,-110,\n")
    assert (rows[0]["line"], rows[0]["price_a"], rows[0]["price_b"]) == ("-3.5", "-115", "-105")
    assert rows[1]["market"] == "TT_AWAY" and rows[2]["home"] == "KC" and rows[3]["home"] == ""
    d = mk("NFL").add("HOME", "POINTS", [30, 20, 21, 10]).add("AWAY", "POINTS", [20, 20, 17, 20])
    out = price_board({"DEN@KC": d}, rows)
    assert out["rows"][0]["sides"][0]["p_win"] == .5 and out["counts"]["NO_MODEL"] == 3
    cfb = rows_from_cfb({"captured": CAP, "lines": [{"homeTeam": "H", "awayTeam": "W", "kickoff_utc": TIP, "h1Total": 24.5,
                         "h1Over": -110, "h1Under": -110, "homeMoneyline": -150}],
                         "props": [{"away": "W", "home": "H", "player": "Z", "teamAbbr": "HH", "market": "rush_yds",
                                    "line": 50.5, "overOdds": -110}]})
    assert {(r["market"], r["period"]) for r in cfb} == {("TOTAL", "H1"), ("ML", "FG"), ("rush_yds", "FG")}
    cbb = rows_from_cbb("sport,away,home,market,line,price_a,price_b\nCBB,A,B,TOTAL,140,-110,-110\n")
    assert cbb[0]["market"] == "TOTAL"


def test_ev_matches_the_shared_normal_pricer():
    """Large-sample check: draws from a rounded normal reproduce alt_line_pricing's closed form."""
    from models.common.alt_line_pricing import price_rung
    n = 400_000
    d = mk("NFL", n)
    away = np.full(n, 40)
    d.add("AWAY", "POINTS", away).add("HOME", "POINTS", away + np.rint(np.random.default_rng(3).normal(3.2, 14, n)).astype(int))
    s = one(row("SPREAD", "-3", "-108", "-112", sport="NFL"), d)["sides"]
    want = price_rung("spread", -3, -108, -112, 3.2, 14, 0.0)
    for got, k in zip(s, "ab"):
        assert got["ev_model"] == pytest.approx(want[k]["ev_raw"], abs=4 * got["ev_mc_se"])
        assert got["ev_official"] == pytest.approx(want[k]["ev_blend"], abs=.01)


@pytest.mark.parametrize("line", ["0.25", "0.75"])
def test_quarter_lines_are_ordinary_lines_on_sacks_and_refused_elsewhere(line):
    """DraftKings posts 0.25 and 0.75 sacks. On the one captured board that has both, over 0.75 cost the
    same as "at least 1 sack", so it is a plain line that cannot push, not a split of two bets."""
    d = JointDraws(sport="NFL", event_id="A@B", n=4, seed=1, model_version="t", asof_utc="2026-12-01T00:00:00Z", inputs_sha256="0" * 64)
    d.add("p", "SACKS", [0, 0, 1, 2]).add("p", "RECEPTIONS", [0, 0, 1, 2])
    r = {"sport": "NFL", "home": "B", "away": "A", "player": "p", "player_id": "p", "price_a": "110", "price_b": "-130", "line": line}
    out = price_board({"A@B": d}, [{**r, "market": "Sacks"}, {**r, "market": "Receptions"}, {**r, "market": "Total"}, {**r, "market": "Sacks", "line": "0.3"}],
                      owner_scope=False)["rows"]
    assert out[0]["state"] == "PRICED"
    assert [(s["p_win"], s["p_push"]) for s in out[0]["sides"]] == [(.5, 0), (.5, 0)]
    assert [x["reason"] for x in out[1:]] == ["LINE_INVALID"] * 3
