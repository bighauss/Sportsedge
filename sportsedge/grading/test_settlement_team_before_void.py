"""A contradicting team identity must fail closed before any VOID/UNGRADED shortcut."""
import unittest

from sportsedge.grading.settlement import SettlementInputError, settle

EV = {"sport": "NFL", "event_id": "g1", "status": "final", "home_score": 24, "away_score": 17}


def sel(**kw):
    d = {"sport": "NFL", "event_id": "g1", "market": "rec_yds", "side": "over",
         "line": 49.5, "price": -110, "player_id": "P1", "team": "HOM"}
    d.update(kw)
    return d


class TeamCheckBeforeVoid(unittest.TestCase):
    def test_dnp_with_contradicting_team_raises_not_void(self):
        box = {"P1": {"participated": False, "team": "AWY"}}
        with self.assertRaises(SettlementInputError):
            settle(sel(), EV, box)

    def test_unknown_participation_with_contradicting_team_raises(self):
        box = {"P1": {"participated": None, "team": "AWY"}}
        with self.assertRaises(SettlementInputError):
            settle(sel(), EV, box)

    def test_matching_team_dnp_still_voids(self):
        box = {"P1": {"participated": False, "team": "HOM"}}
        r = settle(sel(), EV, box)
        self.assertEqual((r.result, r.reason, r.profit_units),
                         ("VOID", "PLAYER_DID_NOT_PARTICIPATE", 0.0))

    def test_missing_team_on_either_side_keeps_old_behaviour(self):
        self.assertEqual(settle(sel(team=None), EV, {"P1": {"participated": False, "team": "AWY"}}).result, "VOID")
        self.assertEqual(settle(sel(), EV, {"P1": {"participated": False}}).result, "VOID")


if __name__ == "__main__":
    unittest.main()
