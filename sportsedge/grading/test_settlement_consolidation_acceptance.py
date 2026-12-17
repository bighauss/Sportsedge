"""Owner acceptance cases for the consolidated grading-settlement candidate
(#677-#685 on one branch). These are the Dec 7 acceptance requirements stated
independently of the individual PR test files:

  1. Malformed selections must never settle as VOID (#679-#681 defect class).
  2. Invalid team identities must never bypass verification (#683 class).
  3. Oversized/extreme lines must never CRASH grading (#684 class).
  4. Negative-line validation must not be bypassable (#685 class).
"""
import unittest

from sportsedge.grading.settlement import SettlementInputError, settle

FINAL = {"sport": "NFL", "event_id": "e1", "status": "final",
         "home_score": 24, "away_score": 17}
CANCELLED = {"sport": "NFL", "event_id": "e1", "status": "cancelled",
             "home_score": 24, "away_score": 17}
BOX = {"p1": {"participated": True, "team": "KC", "passing_yards": 250,
              "passing_tds": 2, "attempts": 30, "completions": 20,
              "rushing_yards": 10, "carries": 3, "receiving_yards": 0,
              "receptions": 0, "rushing_tds": 0, "receiving_tds": 0,
              "special_teams_tds": 0, "fumble_recovery_tds": 0, "def_tds": 0}}


def game(**kw):
    sel = {"sport": "NFL", "event_id": "e1", "market": "total",
           "side": "over", "line": 41.5, "price": -110}
    sel.update(kw)
    return sel


def prop(**kw):
    sel = {"sport": "NFL", "event_id": "e1", "market": "pass_yds",
           "player_id": "p1", "team": "KC", "side": "over",
           "line": 225.5, "price": -110}
    sel.update(kw)
    return sel


class MalformedNeverVoid(unittest.TestCase):
    """Case 1: shape/period refusals fire before event status is consulted, so a
    malformed selection can never fall through to an irreversible VOID."""

    def test_game_shape_refused_on_cancelled_event(self):
        with self.assertRaises(SettlementInputError):
            settle(game(side="home"), CANCELLED)  # total with a moneyline side

    def test_three_way_moneyline_refused_on_cancelled_event(self):
        with self.assertRaises(SettlementInputError):
            settle(game(market="moneyline", side="home", ways=3), CANCELLED)

    def test_football_period_on_cbb_refused_on_cancelled_event(self):
        ev = dict(CANCELLED, sport="CBB")
        sel = game(sport="CBB", period="Q1")
        with self.assertRaises(SettlementInputError) as cm:
            settle(sel, ev)
        self.assertEqual(str(cm.exception), "PERIOD_NOT_PLAYED_IN_SPORT")

    def test_unknown_period_refused_on_cancelled_event(self):
        with self.assertRaises(SettlementInputError):
            settle(game(period="Q5"), CANCELLED)

    def test_player_shape_refused_on_cancelled_event(self):
        with self.assertRaises(SettlementInputError):
            settle(prop(side="yes"), CANCELLED, BOX)  # O/U prop with a TD side

    def test_td_shape_refused_on_cancelled_event(self):
        with self.assertRaises(SettlementInputError):
            settle(prop(market="anytime_td", side="over"), CANCELLED, BOX)

    def test_player_line_required_on_cancelled_event(self):
        sel = prop()
        del sel["line"]
        with self.assertRaises(SettlementInputError):
            settle(sel, CANCELLED, BOX)

    def test_wellformed_selection_still_voids_on_cancelled_event(self):
        self.assertEqual(settle(game(), CANCELLED).result, "VOID")
        self.assertEqual(settle(prop(), CANCELLED, BOX).result, "VOID")


class TeamIdentityNeverBypassed(unittest.TestCase):
    """Case 2 (#683): orientation/identity refusals precede status and scores."""

    def _named(self, ev, **kw):
        sel = game(home_team="Kansas City Chiefs", away_team="Buffalo Bills")
        sel.update(kw)
        return sel, ev

    def test_reversed_orientation_refused(self):
        sel, ev = self._named(dict(FINAL, home_team="Buffalo Bills",
                                   away_team="Kansas City Chiefs"))
        with self.assertRaises(SettlementInputError) as cm:
            settle(sel, ev)
        self.assertEqual(str(cm.exception), "HOME_AWAY_ORIENTATION_REVERSED")

    def test_identity_mismatch_refused_even_when_event_cancelled(self):
        sel, ev = self._named(dict(CANCELLED, home_team="Denver Broncos",
                                   away_team="Buffalo Bills"))
        with self.assertRaises(SettlementInputError) as cm:
            settle(sel, ev)
        self.assertEqual(str(cm.exception), "TEAM_IDENTITY_MISMATCH")

    def test_incomplete_selection_teams_refused(self):
        sel = game(home_team="Kansas City Chiefs")
        with self.assertRaises(SettlementInputError) as cm:
            settle(sel, FINAL)
        self.assertEqual(str(cm.exception), "SELECTION_TEAMS_INCOMPLETE")

    def test_event_teams_required_when_selection_names_them(self):
        sel, _ = self._named(FINAL)
        with self.assertRaises(SettlementInputError) as cm:
            settle(sel, FINAL)
        self.assertEqual(str(cm.exception), "EVENT_TEAMS_REQUIRED")

    def test_case_and_whitespace_variants_pass_orientation(self):
        sel, ev = self._named(dict(FINAL, home_team="  kansas city   chiefs ",
                                   away_team="BUFFALO BILLS"))
        self.assertIn(settle(sel, ev).result, ("W", "L", "P"))


class ExtremeLinesNeverCrash(unittest.TestCase):
    """Case 3 (#684): settle() may grade or refuse, but the only exception it may
    ever raise is SettlementInputError -- never an OverflowError/TypeError crash."""

    EXTREME = (1e6, 1e15, 1e100, 1e307, 9e307, 1.7e308, -9e307, "9e307", 10 ** 400)

    def _no_crash(self, sel, players=None):
        try:
            settle(sel, FINAL, players)
        except SettlementInputError:
            pass  # a fail-closed refusal is a correct outcome

    def test_extreme_total_lines(self):
        for line in self.EXTREME:
            with self.subTest(line=repr(line)):
                self._no_crash(game(line=line))

    def test_extreme_spread_lines(self):
        for line in self.EXTREME:
            with self.subTest(line=repr(line)):
                self._no_crash(game(market="spread", side="home", line=line))

    def test_extreme_team_total_lines(self):
        for line in self.EXTREME:
            with self.subTest(line=repr(line)):
                self._no_crash(game(market="team_total", team="home", line=line))

    def test_extreme_prop_lines(self):
        for line in self.EXTREME:
            with self.subTest(line=repr(line)):
                self._no_crash(prop(line=line), BOX)

    def test_overflow_band_refused_as_line_step(self):
        # |line| > ~8.99e307 doubles to infinity; that must refuse, not crash.
        with self.assertRaises(SettlementInputError) as cm:
            settle(game(line=9e307), FINAL)
        self.assertEqual(str(cm.exception), "LINE_NOT_HALF_POINT_STEP")

    def test_large_valid_half_line_still_grades(self):
        rec = settle(game(line=100000.5), FINAL)  # total 41 vs a huge line
        self.assertEqual(rec.result, "L")


class NegativeLineNotBypassable(unittest.TestCase):
    """Case 4 (#685): the negative O/U refusal holds on every path that reaches
    _ou -- game total, team total, and player props -- in numeric or string form."""

    def test_negative_total(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle(game(line=-0.5), FINAL)
        self.assertEqual(str(cm.exception), "NEGATIVE_OU_LINE")

    def test_negative_team_total(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle(game(market="team_total", team="home", line=-3.5), FINAL)
        self.assertEqual(str(cm.exception), "NEGATIVE_OU_LINE")

    def test_negative_prop_line(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle(prop(line=-1.5), FINAL, BOX)
        self.assertEqual(str(cm.exception), "NEGATIVE_OU_LINE")

    def test_negative_line_as_string(self):
        with self.assertRaises(SettlementInputError) as cm:
            settle(game(line="-2.5"), FINAL)
        self.assertEqual(str(cm.exception), "NEGATIVE_OU_LINE")

    def test_negative_spread_is_legal_and_grades(self):
        rec = settle(game(market="spread", side="home", line=-7.5), FINAL)
        self.assertEqual(rec.result, "L")  # 24-17 margin 7, +(-7.5) < 0


if __name__ == "__main__":
    unittest.main()
