"""nflverse 'NA' strings must stay absent (unknown), never reach settle() as values."""
from sportsedge.grading.settlement import nflverse_players, settle

EV = {"sport": "NFL", "event_id": "g1", "status": "final", "home_score": 20, "away_score": 17}


def _row(**kw):
    r = {"season": 2026, "week": 13, "player_id": "p1", "recent_team": "GB",
         "rushing_tds": "1", "receiving_tds": "0", "special_teams_tds": "0", "fumble_recovery_tds": "0", "def_tds": "0",
         "receptions": "3", "receiving_yards": "40"}
    r.update(kw)
    return r


def _sel(**kw):
    s = {"sport": "NFL", "event_id": "g1", "price": -110, "player_id": "p1"}
    s.update(kw)
    return s


def test_na_variants_are_dropped():
    for na in ("NA", "na", " NA ", "N/A"):
        box = nflverse_players([_row(special_teams_tds=na)], 2026, 13)
        assert "special_teams_tds" not in box["p1"], na


def test_td_market_with_na_field_is_ungraded_not_error():
    box = nflverse_players([_row(special_teams_tds="NA")], 2026, 13)
    g = settle(_sel(market="anytime_td", side="yes"), EV, box)
    assert (g.result, g.reason) == ("UNGRADED", "TD_FIELDS_INCOMPLETE")


def test_ou_market_with_na_stat_is_ungraded():
    box = nflverse_players([_row(receptions="NA")], 2026, 13)
    g = settle(_sel(market="receptions", side="over", line=2.5), EV, box)
    assert (g.result, g.reason) == ("UNGRADED", "PLAYER_STAT_MISSING")


def test_real_values_including_zero_kept():
    box = nflverse_players([_row()], 2026, 13)
    assert box["p1"]["receiving_tds"] == "0"
    g = settle(_sel(market="anytime_td", side="yes"), EV, box)
    assert g.result == "W"
