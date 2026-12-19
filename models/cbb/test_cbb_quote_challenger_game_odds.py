"""Offline regressions for the standalone quote challenger's game-odds path.

The duplicate-prop suite never executes a game-odds row (its fixture passes
odds=() by default). These tests pin the two headline behaviours of the quote
repair: reciprocal first-half spread pairing with explicit missing/nonfinite
line refusal, and the per-row drop contract -- a malformed game-odds row is
dropped with a named reason, never allowed to abort the whole card.
"""
import csv

import pytest

import sportsedge_cbb_quote_challenger as M

TEAM_FIELDS = ["team", "games", "adjoe", "adjde", "adj_t"]
TEAMS = [
    {"team": "Alpha", "games": 10, "adjoe": 118, "adjde": 92, "adj_t": 68},
    {"team": "Beta", "games": 10, "adjoe": 92, "adjde": 118, "adj_t": 68},
]
ODDS_FIELDS = ["game_id", "market", "side", "line", "price_american", "opp_price_american"]


def fixture(root, *, odds=(), odds_fields=ODDS_FIELDS):
    root.mkdir(parents=True, exist_ok=True)

    def write(name, fields, rows):
        path = root / (name + ".csv")
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)
        return path
    return {
        "teams": write("teams", TEAM_FIELDS, TEAMS),
        "games": write("games", ["game_id", "home", "away"],
                       [{"game_id": "g", "home": "Alpha", "away": "Beta"}]),
        "players": write("players", ["team", "player", "mpg", "pts40"],
                         [{"team": "Alpha", "player": "A", "mpg": 40, "pts40": 25}]),
        "odds": write("odds", odds_fields, odds),
        "props": write("props", ["game_id", "player", "team", "stat", "line",
                                 "player_id", "over_price", "under_price"], []),
    }


def game_rows(res):
    return [r for r in res["rows"] if r["type"] == "game"]


H1_HOME = {"game_id": "g", "market": "h1_spread", "side": "home", "line": "-2.5",
           "price_american": "-110", "opp_price_american": ""}
H1_AWAY = {"game_id": "g", "market": "h1_spread", "side": "away", "line": "2.5",
           "price_american": "-105", "opp_price_american": ""}


def test_h1_spread_pairs_reciprocally_and_prices_off_own_quote(tmp_path):
    res = M.run_card(fixture(tmp_path, odds=[H1_HOME, H1_AWAY]), tmp_path / "out")
    rows = game_rows(res)
    assert len(rows) == 1
    row = rows[0]
    assert row["side"] == "home" and row["line"] == -2.5
    # EV is priced off the row's own captured price (-110); the opposite
    # price (-105) is used only for vig removal, in that order.
    assert row["price"] == "-110"
    assert row["market_p"] == pytest.approx(M.novig(-110, -105), abs=1e-9)
    assert not any("h1_spread" in d for d in res["dropped"])


def test_h1_spread_nonreciprocal_line_is_dropped(tmp_path):
    away = {**H1_AWAY, "line": "3.5"}
    res = M.run_card(fixture(tmp_path, odds=[H1_HOME, away]), tmp_path / "out")
    assert game_rows(res) == []
    assert any("MISSING_OR_AMBIGUOUS_OPPOSITE_QUOTE" in d for d in res["dropped"])


def test_blank_spread_line_is_refused_not_priced_at_zero(tmp_path):
    home = {"game_id": "g", "market": "spread", "side": "home", "line": "",
            "price_american": "-110", "opp_price_american": ""}
    away = {"game_id": "g", "market": "spread", "side": "away", "line": "0",
            "price_american": "-110", "opp_price_american": ""}
    res = M.run_card(fixture(tmp_path, odds=[home, away]), tmp_path / "out")
    assert game_rows(res) == []
    assert any("INVALID_LINE:MISSING_LINE" in d for d in res["dropped"])


def test_nonfinite_line_is_refused(tmp_path):
    home = {**H1_HOME, "market": "spread", "line": "nan"}
    away = {**H1_AWAY, "market": "spread", "line": "2.5", "price_american": "-110"}
    res = M.run_card(fixture(tmp_path, odds=[home, away]), tmp_path / "out")
    assert game_rows(res) == []
    assert any("NONFINITE_LINE" in d for d in res["dropped"])


def test_declared_opposing_price_mismatch_is_dropped(tmp_path):
    home = {**H1_HOME, "opp_price_american": "-105"}
    away = {**H1_AWAY, "price_american": "-110"}
    res = M.run_card(fixture(tmp_path, odds=[home, away]), tmp_path / "out")
    assert game_rows(res) == []
    assert any("DECLARED_OPPOSING_PRICE_MISMATCH" in d for d in res["dropped"])


def test_unknown_game_odds_row_is_dropped_not_a_crash(tmp_path):
    ghost = {"game_id": "ghost", "market": "spread", "side": "home", "line": "-3",
             "price_american": "-110", "opp_price_american": ""}
    res = M.run_card(fixture(tmp_path, odds=[H1_HOME, H1_AWAY, ghost]), tmp_path / "out")
    assert any(d.startswith("ODDS_EVENT_NOT_FOUND:ghost") for d in res["dropped"])
    assert len(game_rows(res)) == 1


def test_missing_price_column_drops_rows_not_a_crash(tmp_path):
    fields = ["game_id", "market", "side", "line"]
    home = {"game_id": "g", "market": "spread", "side": "home", "line": "-2.5"}
    away = {"game_id": "g", "market": "spread", "side": "away", "line": "2.5"}
    res = M.run_card(fixture(tmp_path, odds=[home, away], odds_fields=fields),
                     tmp_path / "out")
    assert game_rows(res) == []
    assert any("NO_PRICE_PAIR" in d for d in res["dropped"])


def test_mixed_case_market_and_side_price_like_lowercase(tmp_path):
    loud = [{**H1_HOME, "market": "H1_Spread", "side": "Home"},
            {**H1_AWAY, "market": "H1_Spread", "side": "Away"}]
    lower = M.run_card(fixture(tmp_path / "a", odds=[H1_HOME, H1_AWAY]), tmp_path / "oa")
    mixed = M.run_card(fixture(tmp_path / "b", odds=loud), tmp_path / "ob")
    assert len(game_rows(mixed)) == 1
    assert game_rows(mixed)[0]["price"] == game_rows(lower)[0]["price"]
    assert game_rows(mixed)[0]["market_p"] == pytest.approx(
        game_rows(lower)[0]["market_p"], abs=1e-9)
    assert game_rows(mixed)[0]["model_p"] == pytest.approx(
        game_rows(lower)[0]["model_p"], abs=1e-9)


def test_bogus_moneyline_side_is_dropped_not_a_crash(tmp_path):
    bad = {"game_id": "g", "market": "ml", "side": "bogus", "line": "",
           "price_american": "-110", "opp_price_american": ""}
    res = M.run_card(fixture(tmp_path, odds=[bad, H1_HOME, H1_AWAY]), tmp_path / "out")
    assert "g ml bogus NO_PRICE_PAIR:UNKNOWN_MARKET_SIDE" in res["dropped"]
    assert len(game_rows(res)) == 1

