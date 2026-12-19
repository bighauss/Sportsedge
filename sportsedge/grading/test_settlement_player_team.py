"""Player identity: a prop's stated team must be verified against the box score
BEFORE any participation outcome (VOID) or grade is issued."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

NFL = {"sport": "NFL", "status": "final", "event_id": "E1", "home_score": 27, "away_score": 24}


def sel(**kw):
    return dict({"sport": "NFL", "event_id": "E1", "price": -110, "period": "FG",
                 "market": "rec_yds", "side": "over", "line": 49.5, "player_id": "P1"}, **kw)


PLAYED = {"participated": True, "team": "HOM", "receiving_yards": 55}
DNP = {"participated": False, "team": "HOM"}


class PlayerTeamIdentity(unittest.TestCase):
    def test_dnp_with_wrong_team_is_refused_not_void(self):
        with self.assertRaisesRegex(SettlementInputError, "PLAYER_TEAM_MISMATCH"):
            settle(sel(team="AWY"), NFL, {"P1": DNP})

    def test_unknown_participation_with_wrong_team_is_refused(self):
        with self.assertRaisesRegex(SettlementInputError, "PLAYER_TEAM_MISMATCH"):
            settle(sel(team="AWY"), NFL, {"P1": {"team": "HOM"}})

    def test_box_without_team_cannot_verify_stated_team(self):
        for rec in (dict(PLAYED, team=None), {k: v for k, v in PLAYED.items() if k != "team"},
                    dict(DNP, team=None)):
            with self.subTest(rec=rec):
                r = settle(sel(team="HOM"), NFL, {"P1": rec})
                self.assertEqual((r.result, r.reason), ("UNGRADED", "PLAYER_TEAM_UNVERIFIED"))

    def test_controls_unchanged(self):
        self.assertEqual(settle(sel(team="HOM"), NFL, {"P1": PLAYED}).result, "W")
        self.assertEqual(settle(sel(), NFL, {"P1": PLAYED}).result, "W")
        self.assertEqual(settle(sel(), NFL, {"P1": dict(PLAYED, team=None)}).result, "W")
        self.assertEqual(settle(sel(team="HOM"), NFL, {"P1": DNP}).result, "VOID")
        with self.assertRaisesRegex(SettlementInputError, "PLAYER_TEAM_MISMATCH"):
            settle(sel(team="AWY"), NFL, {"P1": PLAYED})


if __name__ == "__main__":
    unittest.main()
