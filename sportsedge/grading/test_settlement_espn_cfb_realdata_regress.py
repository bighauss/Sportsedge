"""Regression tests found by the real-data check of PR #674 (PAPER / 0u / NON_COUNTED).

1. settle() must reject a non-finite selection value (NaN/inf line) with SettlementInputError,
   never a bare ValueError (a batch grader catching SettlementInputError would otherwise abort).
2. espn_cfb_players() must reject non-ASCII digit strings with SettlementInputError: '\u00b2'
   passes str.isdigit() but int() raises a bare ValueError, and Arabic-Indic '\u0663' was silently read as 3.
"""
import copy
import unittest

from sportsedge.grading.espn_cfb_box import espn_cfb_players
from sportsedge.grading.settlement import SettlementInputError, settle

EV = {"sport": "CFB", "event_id": "E1", "status": "final", "home_score": 21, "away_score": 14}
PLAYERS = {"p1": {"team": "1", "participated": True, "passing_yards": 250}}


def _sel(**kw):
    d = {"sport": "CFB", "event_id": "E1", "market": "pass_yds", "player_id": "p1",
         "line": 200.5, "side": "over", "price": -110}
    d.update(kw)
    return d


def _summary(pass_yds):
    return {"boxscore": {"players": [{"team": {"id": "1"}, "statistics": [
        {"name": "passing", "keys": ["completions/passingAttempts", "passingYards"],
         "athletes": [{"athlete": {"id": "p1"}, "stats": ["10/20", pass_yds]}]}]}]}}


class NonFiniteSelection(unittest.TestCase):
    def test_nan_line_raises_input_error_not_bare_valueerror(self):
        for side in ("over", "under"):
            with self.assertRaises(SettlementInputError):
                settle(_sel(line=float("nan"), side=side), EV, PLAYERS)

    def test_inf_line_raises_input_error(self):
        with self.assertRaises(SettlementInputError):
            settle(_sel(line=float("inf")), EV, PLAYERS)

    def test_finite_line_still_grades(self):
        self.assertEqual(settle(_sel(), EV, PLAYERS).result, "W")


class AsciiDigitsOnly(unittest.TestCase):
    def test_superscript_digit_is_input_error(self):
        with self.assertRaises(SettlementInputError):
            espn_cfb_players(_summary("\u00b2"))

    def test_arabic_indic_digit_not_read_as_number(self):
        with self.assertRaises(SettlementInputError):
            espn_cfb_players(_summary("\u0663"))

    def test_ascii_still_parses(self):
        self.assertEqual(espn_cfb_players(_summary("250"))["p1"]["passing_yards"], 250)
        self.assertEqual(espn_cfb_players(_summary("-7"))["p1"]["passing_yards"], -7)

    def test_made_attempted_non_ascii_rejected(self):
        s = _summary("250")
        s["boxscore"]["players"][0]["statistics"][0]["athletes"][0]["stats"][0] = "\u0661/\u0662"
        with self.assertRaises(SettlementInputError):
            espn_cfb_players(s)


if __name__ == "__main__":
    unittest.main()
