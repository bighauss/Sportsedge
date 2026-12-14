"""Offline regressions for the standalone quote challenger, not frozen pricing."""
import csv

import pytest

import sportsedge_cbb_quote_challenger as M


def fixture(root, *, odds=(), props=()):
    def write(name, fields, rows):
        path = root / (name + ".csv")
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)
        return path
    return {
        "teams":write("teams", ["team", "games"], [{"team":"Alpha","games":10},{"team":"Beta","games":10}]),
        "games":write("games", ["game_id","home","away"], [{"game_id":"g","home":"Alpha","away":"Beta"}]),
        "players":write("players", ["team","player","mpg","pts40"], [
            {"team":"Alpha","player":"A","mpg":40,"pts40":25}]),
        "odds":write("odds", ["game_id","market","side","line","price_american","opp_price_american"], odds),
        "props":write("props", ["game_id","player","team","stat","line","over_price","under_price"], props),
    }


PROP = {"game_id":"g","player":"A","team":"Alpha","stat":"pts","line":"15.5",
        "over_price":"-110","under_price":"-110"}
H1 = [{"game_id":"g","market":"h1_spread","side":"home","line":"-2.5","price_american":"-110"},
      {"game_id":"g","market":"h1_spread","side":"away","line":"2.5","price_american":"-110"}]


@pytest.mark.parametrize("patch, reason", [
    ({"line":""}, "PROP_INVALID_LINE"),
    ({"line":"nan"}, "PROP_INVALID_LINE"),
    ({"over_price":""}, "PROP_NO_PRICE_PAIR"),
    ({"under_price":"0"}, "PROP_NO_PRICE_PAIR"),
    ({"under_price":"-110.5"}, "PROP_NO_PRICE_PAIR"),
    ({"stat":"unknown"}, "PROP_UNKNOWN_STAT"),
    ({"team":"Beta"}, "PROP_TEAM_ROSTER_MISSING"),
    ({"team":"Outside"}, "PROP_TEAM_NOT_IN_EVENT"),
    ({"player":"No one"}, "PROP_PLAYER_NOT_ON_EVENT_ROSTER"),
])
def test_bad_prop_stays_isolated(tmp_path, patch, reason):
    expected = M.run_card(fixture(tmp_path, odds=H1, props=[PROP]), tmp_path / "expected")
    actual = M.run_card(fixture(tmp_path, odds=H1, props=[{**PROP, **patch}, PROP]), tmp_path / "actual")
    assert any(r["type"] == "prop" for r in expected["rows"])
    assert actual["rows"] == expected["rows"]
    assert any(d.startswith(reason + ":") for d in actual["dropped"])


def test_unknown_game_and_bad_side_leave_other_quotes_intact(tmp_path):
    bad_odds = [{**H1[0],"game_id":"unknown"}, {**H1[0],"side":""}]
    expected = M.run_card(fixture(tmp_path, odds=H1, props=[PROP]), tmp_path / "expected")
    actual = M.run_card(fixture(tmp_path, odds=bad_odds+H1, props=[PROP]), tmp_path / "actual")
    assert actual["rows"] == expected["rows"]
    assert any(d.startswith("ODDS_EVENT_NOT_FOUND:") for d in actual["dropped"])
    assert any(d.startswith("ODDS_MARKET_SIDE_INVALID:") for d in actual["dropped"])


def test_half_spread_pair_keeps_reciprocal_and_rejects_ambiguity():
    home, away = H1
    assert M.captured_opposite(home, H1) == "-110"
    with pytest.raises(ValueError, match="MISSING_OR_AMBIGUOUS"):
        M.captured_opposite(home, H1 + [dict(away)])
    with pytest.raises(ValueError, match="DECLARED_OPPOSING_PRICE_MISMATCH"):
        wrong = {**home,"opp_price_american":"-109"}
        M.captured_opposite(wrong, [wrong, away])
    ml = [{**r, "market":"ml", "line":""} for r in H1]
    assert M.captured_opposite(ml[0], ml) == "-110"


@pytest.mark.parametrize("bad_h1, reason", [
    ([H1[0], {**H1[0], "price_american": "bad"}, H1[1]], "AMBIGUOUS_SAME_SIDE_QUOTE"),
    ([H1[0], {**H1[1], "opp_price_american": "-109"}], "DECLARED_OPPOSING_PRICE_MISMATCH"),
])
def test_bad_pair_holds_both_sides_without_holding_distinct_rung(tmp_path, bad_h1, reason):
    bad_h1 = [{**row, "line": "7.5" if row["side"] == "home" else "-7.5"} for row in bad_h1]
    other = [{**H1[0], "line": "-7.5"}, {**H1[1], "line": "7.5"}]
    actual = M.run_card(fixture(tmp_path, odds=bad_h1 + other, props=[PROP]), tmp_path / "actual")
    expected = M.run_card(fixture(tmp_path, odds=other, props=[PROP]), tmp_path / "expected")
    assert any(row["type"] == "game" for row in expected["rows"])
    assert actual["rows"] == expected["rows"]
    pair_drops = [row for row in actual["dropped"] if "NO_PRICE_PAIR:" in row]
    assert len(pair_drops) == len(bad_h1)
    assert any(reason in row for row in pair_drops)
