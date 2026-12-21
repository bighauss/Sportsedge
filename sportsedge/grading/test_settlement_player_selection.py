"""A malformed player-prop selection (bad side / missing line) must be refused before
box-score availability or participation is consulted. On main ccb3c4d it was kept as
UNGRADED (re-gradable) when the box score was missing, or settled VOID on a DNP."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

EV = {"sport": "NFL", "status": "final", "event_id": "nfl:2026:W13:KC@BUF",
      "home_score": 27, "away_score": 24}
DNP = {"P1": {"participated": False}}
OK = {"P1": {"participated": True, "rushing_yards": 40, "rushing_tds": 0,
             "receiving_tds": 0, "special_teams_tds": 0, "fumble_recovery_tds": 0, "def_tds": 0}}


def sel(**kw):
    return dict({"sport": "NFL", "event_id": EV["event_id"], "price": -110,
                 "period": "FG", "player_id": "P1"}, **kw)


BAD = [("ou_yes_side", sel(market="rush_yds", side="yes", line=39.5), "SIDE_MUST_BE_OVER_OR_UNDER"),
       ("ou_no_line", sel(market="rush_yds", side="over"), "LINE_REQUIRED"),
       ("td_over_side", sel(market="anytime_td", side="over"), "SIDE_MUST_BE_YES_OR_NO")]


class MalformedPlayerSelection(unittest.TestCase):
    def test_refused_without_box_score(self):
        for name, s, code in BAD:
            with self.subTest(name), self.assertRaisesRegex(SettlementInputError, code):
                settle(s, EV, None)

    def test_refused_when_player_missing(self):
        for name, s, code in BAD:
            with self.subTest(name), self.assertRaisesRegex(SettlementInputError, code):
                settle(s, EV, {})

    def test_refused_on_dnp_not_void(self):
        for name, s, code in BAD:
            with self.subTest(name), self.assertRaisesRegex(SettlementInputError, code):
                settle(s, EV, DNP)

    def test_well_formed_unchanged(self):
        self.assertEqual(settle(sel(market="rush_yds", side="over", line=39.5), EV, OK).result, "W")
        self.assertEqual(settle(sel(market="anytime_td", side="no"), EV, OK).result, "W")
        self.assertEqual(settle(sel(market="rush_yds", side="over", line=39.5), EV, DNP).result, "VOID")
        self.assertEqual(settle(sel(market="rush_yds", side="over", line=39.5), EV, None).result, "UNGRADED")


if __name__ == "__main__":
    unittest.main()
