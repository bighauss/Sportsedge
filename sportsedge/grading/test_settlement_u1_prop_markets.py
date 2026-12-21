"""Every two-sided NFL prop the bridge engine (U1) prices must settle in shared settlement.

Before: pass_cmp, pass_int, pass_rush_yds, rush_tds and rec_tds raised UNSUPPORTED_MARKET here,
though U1 prices them and models/nfl/runit_prop_grade.py grades them. Synthetic box scores only."""
import sys
from pathlib import Path

import pytest

from sportsedge.grading.settlement import PLAYER_OU, SettlementInputError, nflverse_players, settle

EV = {"sport": "NFL", "event_id": "g1", "status": "final", "home_score": 27, "away_score": 24}
ROW = {"season": 2026, "week": 15, "player_id": "p1", "recent_team": "BUF",
       "passing_yards": "251", "passing_tds": "2", "attempts": "34", "completions": "22",
       "passing_interceptions": "1", "rushing_yards": "38", "carries": "6", "rushing_tds": "1",
       "receiving_yards": "0", "receptions": "0", "receiving_tds": "0", "special_teams_tds": "0",
       "fumble_recovery_tds": "0", "def_tds": "0"}


def _g(market, side, line, **kw):
    box = nflverse_players([dict(ROW, **kw)], 2026, 15)
    return settle({"sport": "NFL", "event_id": "g1", "price": -110, "player_id": "p1",
                   "market": market, "side": side, "line": line}, EV, box)


@pytest.mark.parametrize("market,line,value", [
    ("pass_cmp", 21.5, 22), ("pass_int", 0.5, 1), ("pass_rush_yds", 285.5, 289),
    ("rush_tds", 0.5, 1), ("rec_tds", 0.5, 0)])
def test_each_new_market_grades_on_its_box_score_value(market, line, value):
    g = _g(market, "over", line)
    assert g.graded_value == value
    assert g.result == ("W" if value > line else "L")


def test_pass_cmp_is_the_same_stat_as_completions():
    assert _g("pass_cmp", "under", 22).result == _g("completions", "under", 22).result == "P"


def test_interceptions_fall_back_to_the_older_column_name():
    row = dict(ROW); del row["passing_interceptions"]; row["interceptions"] = "2"
    box = nflverse_players([row], 2026, 15)
    g = settle({"sport": "NFL", "event_id": "g1", "price": -110, "player_id": "p1",
                "market": "pass_int", "side": "over", "line": 1.5}, EV, box)
    assert (g.result, g.graded_value) == ("W", 2)


def test_missing_interception_column_is_ungraded_not_zero():
    row = dict(ROW); del row["passing_interceptions"]
    box = nflverse_players([row], 2026, 15)
    g = settle({"sport": "NFL", "event_id": "g1", "price": -110, "player_id": "p1",
                "market": "pass_int", "side": "under", "line": 0.5}, EV, box)
    assert (g.result, g.reason) == ("UNGRADED", "PLAYER_STAT_MISSING")


def test_na_rushing_tds_is_ungraded():
    assert _g("rush_tds", "over", 0.5, rushing_tds="NA").result == "UNGRADED"


def test_negative_interceptions_refused():
    with pytest.raises(SettlementInputError):
        _g("pass_int", "over", 0.5, passing_interceptions="-1")


def test_every_u1_over_under_market_settles():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research" / "nfl_usage_props"))
    import usage_props as U
    yes_no = {"anytime_td", "td_2plus"}   # scorer markets, settled through TD_MARKETS
    missing = sorted(m for m in U.MARKETS if m not in yes_no and m not in PLAYER_OU)
    assert missing == []
