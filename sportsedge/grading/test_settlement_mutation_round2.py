"""Settlement lines that could be broken without a test noticing (mutation check, Dec 26 2026). Synthetic only."""
import pytest

from sportsedge.grading.settlement import (SettlementInputError, nflverse_players, settle)

NFL = {"sport": "NFL", "event_id": "g", "status": "final", "home_score": 24, "away_score": 17,
       "home_periods": [7, 10, 0, 7], "away_periods": [3, 7, 7, 0]}            # no overtime


def sel(market, side, price=-110, **kw):
    return {"sport": "NFL", "event_id": "g", "market": market, "side": side, "price": price, **kw}


def rec(**kw):
    return {"p1": {"participated": True, "team": "AAA", **kw}}


@pytest.mark.parametrize("period,home,away", [("H1", 17, 10), ("H2", 7, 7), ("Q1", 7, 3), ("Q3", 0, 7)])
def test_a_game_without_overtime_still_has_period_results(period, home, away):
    r = settle(sel("total", "over", line=0.5, period=period), NFL)
    assert (r.result, r.graded_value) == ("W", home + away)
    assert settle(sel("team_total", "over", line=0.5, period=period, team="home"), NFL).graded_value == home


def test_the_recorded_value_is_the_margin_or_the_sum():
    assert settle(sel("moneyline", "home"), NFL).graded_value == 7
    assert settle(sel("total", "over", line=40.5), NFL).graded_value == 41
    assert settle(sel("spread", "away", line=7.5), NFL).graded_value == -7


def test_a_price_just_over_100_and_the_zero_unit_labels():
    r = settle(sel("moneyline", "home", price=101), NFL)
    assert r.profit_units == pytest.approx(1.01) and (r.state, r.official_counted, r.approved_stake_u) == ("PAPER_0U_NON_COUNTED", 0, 0)


def test_period_scores_for_one_team_only_are_not_graded():
    for missing in ("home_periods", "away_periods"):
        ev = {k: v for k, v in NFL.items() if k != missing}
        for s in (sel("moneyline", "home", period="H1"), sel("total", "over", line=20.5, period="H1")):
            r = settle(s, ev)
            assert (r.result, r.reason) == ("UNGRADED", "PERIOD_SCORES_UNAVAILABLE")


def test_a_blank_quarter_is_missing_not_zero():
    r = settle(sel("total", "over", line=20.5, period="H1"), dict(NFL, home_periods=[7, 10, None, 7]))
    assert (r.result, r.reason) == ("UNGRADED", "PERIOD_SCORES_UNAVAILABLE")


def test_unreadable_scores_are_refused_by_name():
    for bad in ("abc", True, float("nan"), 3.5, -1):
        with pytest.raises(SettlementInputError, match="BAD_SCORE"):
            settle(sel("moneyline", "home"), dict(NFL, home_score=bad))


@pytest.mark.parametrize("market,line_field", [("total", 40.5), ("pass_yds", 0.5)])
def test_true_is_not_a_line(market, line_field):
    with pytest.raises(SettlementInputError, match="LINE_REQUIRED"):
        settle(sel(market, "over", line=True, player_id="p1"), NFL, rec(passing_yards=200))


def test_a_first_half_player_prop_is_not_graded_on_the_whole_game():
    r = settle(sel("pass_yds", "over", line=150.5, player_id="p1", period="H1"), NFL, rec(passing_yards=200))
    assert (r.result, r.reason) == ("UNGRADED", "PLAYER_PERIOD_PROPS_UNSUPPORTED")


@pytest.mark.parametrize("pid", [None, "", "  ", 12])
def test_a_player_prop_needs_a_text_player_id(pid):
    with pytest.raises(SettlementInputError, match="PLAYER_ID_REQUIRED"):
        settle(sel("pass_yds", "over", line=150.5, player_id=pid), NFL, {pid: {"participated": True, "passing_yards": 200}})


def test_a_blank_event_id_matches_nothing():
    with pytest.raises(SettlementInputError, match="SELECTION_EVENT_ID_REQUIRED"):
        settle(sel("moneyline", "home") | {"event_id": " "}, dict(NFL, event_id=" "))


@pytest.mark.parametrize("have", ["home_team", "away_team"])
def test_a_named_card_needs_both_event_teams(have):
    ev = dict(NFL, **{have: "AAA" if have == "home_team" else "BBB"})
    with pytest.raises(SettlementInputError, match="EVENT_TEAMS_REQUIRED"):
        settle(sel("moneyline", "home", home_team="AAA", away_team="BBB"), ev)
    with pytest.raises(SettlementInputError, match="SELECTION_TEAMS_INCOMPLETE"):
        settle(sel("moneyline", "home", **{have: "AAA"}), dict(NFL, home_team="AAA", away_team="BBB"))


def test_an_event_without_a_status_is_not_final():
    assert settle(sel("moneyline", "home"), dict(NFL, status=None)).reason == "EVENT_NOT_FINAL"


def test_three_touchdowns_settles_three_plus():
    td = dict(rushing_tds=2, receiving_tds=1, special_teams_tds=0, fumble_recovery_tds=0, def_tds=0)
    r = settle(sel("td_3plus", "yes", player_id="p1", price=2500), NFL, rec(**td))
    assert (r.result, r.graded_value) == ("W", 3)
    r = settle(sel("td_3plus", "yes", player_id="p1", price=2500), NFL, rec(**dict(td, rushing_tds=1)))
    assert (r.result, r.graded_value) == ("L", 2)


def test_a_double_credited_fumble_return_counts_once_in_the_recorded_value():
    td = dict(rushing_tds=0, receiving_tds=0, special_teams_tds=0, fumble_recovery_tds=1, def_tds=1)
    assert settle(sel("anytime_td", "yes", player_id="p1"), NFL, rec(**td)).graded_value == 1


def test_the_selection_hash_does_not_depend_on_key_order():
    s = sel("moneyline", "home")
    assert settle(s, NFL).selection_sha256 == settle(dict(reversed(s.items())), NFL).selection_sha256


def test_weekly_player_rows_are_picked_by_season_and_week_and_skip_blank_ids():
    def row(season, week, yds, pid="p1", team="AAA"):
        return {"season": season, "week": week, "player_id": pid, "recent_team": team, "passing_yards": yds}
    rows = [row(2025, 3, 111), row(2026, 4, 222), row(2026, 3, 333), row("2026", "3", 1, pid=None), row(2026, 3, 9, "p2", "BBB")]
    assert {k: v["passing_yards"] for k, v in nflverse_players(rows, 2026, 3).items()} == {"p1": 333, "p2": 9}
    assert list(nflverse_players(rows, 2026, 3, team="AAA")) == ["p1"]
    with pytest.raises(SettlementInputError, match="DUPLICATE_PLAYER_ROW"):
        nflverse_players(rows + [row(2026, 3, 334)], 2026, 3)
