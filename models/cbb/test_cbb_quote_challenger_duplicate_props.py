"""Offline regressions for the standalone quote challenger, not frozen pricing."""
import csv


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
        "props":write("props", ["game_id","player","team","stat","line","player_id","over_price","under_price"], props),
    }


PROP = {"game_id":"g","player":"A","team":"Alpha","stat":"pts","line":"15.5",
        "over_price":"-110","under_price":"-110"}
def test_duplicate_valid_prop_rung_does_not_create_a_stack(tmp_path):
    alternate = {**PROP, "line": "16.5"}
    expected = M.run_card(fixture(tmp_path, props=[alternate]), tmp_path / "expected")
    # Resolve by subject, not raw quote fields: one row supplies a team hint.
    competing = {**PROP, "team": "", "over_price": "-105"}
    actual = M.run_card(fixture(tmp_path, props=[PROP, competing, alternate]), tmp_path / "actual")
    assert len(expected["rows"]) == 1
    assert actual["rows"] == expected["rows"]
    assert actual["stacks"] == {}
    assert sum(d.startswith("PROP_AMBIGUOUS_QUOTE:") for d in actual["dropped"]) == 2


def test_missing_price_cannot_make_same_prop_rung_unambiguous(tmp_path):
    broken = {**PROP, "under_price": ""}
    actual = M.run_card(fixture(tmp_path, props=[PROP, broken]), tmp_path / "actual")
    assert actual["rows"] == []
    assert sum(d.startswith("PROP_AMBIGUOUS_QUOTE:") for d in actual["dropped"]) == 2

def test_distinct_same_name_teammates_do_not_share_quote_identity(tmp_path):
    first, second = ({**PROP, "player_id": pid} for pid in ("001", "002"))
    inputs = fixture(tmp_path, props=[first, second, PROP])
    inputs["players"].write_text(
        "team,player,player_id,mpg,pts40\nAlpha,A,001,40,25\nAlpha,A,002,40,30\n"
    )
    actual = M.run_card(inputs, tmp_path / "actual")
    assert {r["player_id"] for r in actual["rows"]} == {"001", "002"}
    assert len({r["bet"] for r in actual["rows"]}) == 2
    assert actual["dropped"].count("AMBIGUOUS_PROP_PLAYER:g:A") == 1
    assert not any(d.startswith("PROP_AMBIGUOUS_QUOTE:") for d in actual["dropped"])


def test_bad_game_quotes_do_not_abort_a_valid_moneyline_pair(tmp_path):
    home = {"game_id": "g", "market": "ml", "side": "home", "price_american": "-110"}
    away = {**home, "side": "away"}
    pair = [home, away]
    expected = M.run_card(fixture(tmp_path, odds=pair), tmp_path / "expected")
    assert expected["rows"]
    for bad, reason in (({**home, "game_id": "unknown"}, "GAME_ODDS_EVENT_NOT_FOUND"),
                        ({**home, "side": "over"}, "UNKNOWN_MARKET_SIDE"),
                        ({**home, "side": ""}, "UNKNOWN_MARKET_SIDE")):
        actual = M.run_card(fixture(tmp_path, odds=[*pair, bad]), tmp_path / "actual")
        assert actual["rows"] == expected["rows"]
        assert len(actual["dropped"]) == len(expected["dropped"]) + 1
        assert reason in actual["dropped"][0]


def test_nonzero_moneyline_cannot_duplicate_a_valid_ranked_selection(tmp_path):
    home = {"game_id": "g", "market": "ml", "side": "home", "line": "", "price_american": "+105"}
    away = {**home, "side": "away", "line": "0", "price_american": "-115"}
    pair = [home, away]
    expected = M.run_card(fixture(tmp_path, odds=pair), tmp_path / "expected")
    assert expected["rows"]
    bad = [dict(row, line="2.5") for row in pair]
    actual = M.run_card(fixture(tmp_path, odds=[*pair, *bad]), tmp_path / "actual")
    assert actual["rows"] == expected["rows"]
    assert sum("INVALID_LINE:NONZERO_MONEYLINE_LINE" in r for r in actual["dropped"]) == 2
