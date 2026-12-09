"""Hardening regressions ported from the #674 real-data check onto #673 (PAPER / 0u / NON_COUNTED).

1. settle() must reject a non-finite selection value (NaN/inf line) with SettlementInputError,
   never a bare ValueError (a batch grader catching SettlementInputError would otherwise abort).
2. espn_cbb_players() must reject non-ASCII digit strings with SettlementInputError: '\u00b2'
   passes str.isdigit() but int() raises a bare ValueError, and Arabic-Indic '\u0663' was silently read as 3.
Synthetic fixtures in ESPN summary shape; not real game data.
"""
import unittest

from sportsedge.grading.espn_cbb_box import espn_cbb_players
from sportsedge.grading.settlement import SettlementInputError, settle

KEYS = ["minutes", "fieldGoalsMade-fieldGoalsAttempted",
        "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "freeThrowsMade-freeThrowsAttempted",
        "offensiveRebounds", "defensiveRebounds", "rebounds", "assists", "steals", "blocks",
        "turnovers", "fouls", "points"]
STAR = ["32", "8-15", "3-7", "4-4", "2", "6", "8", "5", "1", "0", "2", "3", "23"]
EVENT = {"sport": "CBB", "event_id": "401", "status": "final", "home_score": 80, "away_score": 75}
PLAYERS = {"1": {"team": "2250", "participated": True, "points": 23, "rebounds": 8, "assists": 5, "threes": 3}}


def sel(**kw):
    d = {"sport": "CBB", "event_id": "401", "market": "pts", "player_id": "1",
         "side": "over", "line": 22.5, "price": -115}
    d.update(kw)
    return d


def summary(stats):
    return {"boxscore": {"players": [{"team": {"id": "2250"}, "statistics": [
        {"keys": KEYS, "athletes": [{"athlete": {"id": "1"}, "stats": stats, "didNotPlay": False}]}]}]}}


def with_stat(idx, val):
    s = list(STAR)
    s[idx] = val
    return s


class NonFiniteSelection(unittest.TestCase):
    def test_nan_line_raises_input_error_not_bare_valueerror(self):
        for side in ("over", "under"):
            with self.assertRaises(SettlementInputError) as cm:
                settle(sel(line=float("nan"), side=side), EVENT, PLAYERS)
            self.assertEqual(str(cm.exception), "NONFINITE_VALUE_IN_SELECTION")

    def test_inf_line_raises_input_error(self):
        for v in (float("inf"), float("-inf")):
            with self.assertRaises(SettlementInputError):
                settle(sel(line=v), EVENT, PLAYERS)

    def test_nan_price_raises_input_error(self):
        with self.assertRaises(SettlementInputError):
            settle(sel(price=float("nan")), EVENT, PLAYERS)

    def test_finite_line_still_grades(self):
        self.assertEqual(settle(sel(), EVENT, PLAYERS).result, "W")


class AsciiDigitsOnly(unittest.TestCase):
    def test_superscript_digit_is_input_error(self):
        with self.assertRaises(SettlementInputError):
            espn_cbb_players(summary(with_stat(12, "\u00b2")))      # points

    def test_arabic_indic_digit_not_read_as_number(self):
        with self.assertRaises(SettlementInputError):
            espn_cbb_players(summary(with_stat(12, "\u0663")))

    def test_made_attempted_non_ascii_rejected(self):
        for bad in ("\u0661-\u0662", "\u00b2-\u00b3"):
            with self.assertRaises(SettlementInputError):
                espn_cbb_players(summary(with_stat(2, bad)))        # threes made-attempted

    def test_ascii_still_parses(self):
        p = espn_cbb_players(summary(STAR))
        self.assertEqual((p["1"]["points"], p["1"]["threes"]), (23, 3))


if __name__ == "__main__":
    unittest.main()
