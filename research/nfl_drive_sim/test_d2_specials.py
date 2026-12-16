import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drive_sim as D  # noqa: E402


def o(h, a, path=None):
    return {"pts": [h + [0], a + [0]], "path": path or [], "first": None, "ot": False}


# home 14-3 / 3-7 -> 17-10 (1H home, 2H away); home 0-7 / 14-0 -> 14-7 (1H away, 2H home)
S = [o([7, 7, 0, 3], [3, 0, 7, 0]), o([0, 0, 7, 7], [7, 0, 0, 0])]


def test_odd_even():
    assert D.price(S, "odd_even") == {"odd": 1.0, "even": 0.0}   # 27 and 21


def test_reach_x():
    assert D.price(S, "reach_x", points=10, mode="both")["yes"] == 0.5
    assert D.price(S, "reach_x", points=15, mode="either")["yes"] == 0.5


def test_halftime_fulltime_and_both_halves():
    p = D.price(S, "halftime_fulltime")
    assert p["home/home"] == 0.5 and p["away/home"] == 0.5
    assert D.price(S, "both_halves", side="home", mode="win")["yes"] == 0.0
    assert D.price(S, "both_halves", side="home", mode="cover", h1_line=3.5, h2_line=7.5)["yes"] == 0.5
    assert D.price(S, "both_halves", side="away", mode="cover", h1_line=7.5, h2_line=7.5)["yes"] == 0.0


def test_exact_score():
    assert D.price(S, "exact_score", home=17, away=10)["yes"] == 0.5


def test_touchdown_counts_ou():
    s = [{**o([7, 0, 0, 0], [0, 0, 0, 0]), "tds": [1, 0], "opp_tds": [0, 0]},
         {**o([14, 0, 0, 0], [7, 0, 0, 0]), "tds": [2, 1], "opp_tds": [0, 1]}]
    assert D.price(s, "team_touchdowns", side="home", line=1.5) == {"over": 0.5, "under": 0.5, "push": 0.0}
    assert D.price(s, "team_touchdowns", side="game", line=1.5)["over"] == 0.5
    assert D.price(s, "defensive_touchdowns", side="game", line=0.5)["over"] == 0.5


def test_sim_counts_touchdowns():
    o2 = D.blank_outcome()
    assert o2["tds"] == [0, 0] and o2["opp_tds"] == [0, 0]


def test_first_td_team():
    s = [{**o([7, 0, 0, 0], [0, 0, 0, 0]), "first_td": 0}, {**o([0, 0, 0, 3], [7, 0, 0, 0]), "first_td": 1},
         {**o([3, 0, 0, 0], [0, 0, 0, 0]), "first_td": None}, {**o([7, 0, 0, 0], [0, 0, 0, 0]), "first_td": 0}]
    assert D.price(s, "first_td_team") == {"home": 0.5, "away": 0.25, "none": 0.25}
    assert D.blank_outcome()["first_td"] is None
