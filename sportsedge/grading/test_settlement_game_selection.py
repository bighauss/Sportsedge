"""Game-market selection shape must be validated before score availability / event status.

Before the fix, a malformed game selection (unknown market, bad side, missing line,
bad team) was kept UNGRADED (re-gradable) when period scores were unavailable or the
event was not final, and was settled VOID on a cancelled event. Synthetic data only.
"""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

FINAL_NO_PERIODS = {"sport": "NFL", "status": "final", "event_id": "E1",
                    "home_score": 27, "away_score": 24}
EVENTS = {"no_period_scores": FINAL_NO_PERIODS,
          "not_final": dict(FINAL_NO_PERIODS, status="in_progress"),
          "cancelled": dict(FINAL_NO_PERIODS, status="cancelled"),
          "postponed": dict(FINAL_NO_PERIODS, status="postponed")}
BAD = {"UNSUPPORTED_MARKET": dict(market="corners", side="over", line=9.5),
       "SIDE_MUST_BE_HOME_OR_AWAY": dict(market="spread", side="over", line=-3),
       "ML_SIDE": dict(market="moneyline", side="draw"),
       "ONLY_TWO_WAY_MONEYLINE_SUPPORTED": dict(market="moneyline", side="home", ways=3),
       "LINE_REQUIRED": dict(market="total", side="over"),
       "SIDE_MUST_BE_OVER_OR_UNDER": dict(market="total", side="home", line=44.5),
       "TEAM_MUST_BE_HOME_OR_AWAY": dict(market="team_total", side="over", line=20.5,
                                         team="NE")}


def sel(period, **kw):
    return dict({"sport": "NFL", "event_id": "E1", "price": -110, "period": period}, **kw)


class GameSelectionShape(unittest.TestCase):
    def test_malformed_refused_regardless_of_score_or_status(self):
        for ev_name, ev in EVENTS.items():
            for bad_name, kw in BAD.items():
                period = "FG" if ev_name != "no_period_scores" else "H1"
                with self.subTest(event=ev_name, bad=bad_name):
                    with self.assertRaises(SettlementInputError):
                        settle(sel(period, **kw), ev)

    def test_wellformed_unchanged(self):
        ok = sel("H1", market="spread", side="home", line=-3)
        self.assertEqual(settle(ok, FINAL_NO_PERIODS).reason, "PERIOD_SCORES_UNAVAILABLE")
        self.assertEqual(settle(ok, EVENTS["cancelled"]).result, "VOID")
        self.assertEqual(settle(ok, EVENTS["not_final"]).result, "UNGRADED")
        self.assertEqual(settle(sel("FG", market="moneyline", side="away"),
                                dict(FINAL_NO_PERIODS)).result, "L")


if __name__ == "__main__":
    unittest.main()
