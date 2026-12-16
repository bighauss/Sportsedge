"""#456 / SE-D067: a tied FULL-GAME final is impossible in CBB (overtime until decided) and
CFB (overtime since 1996). The shared settlement core used to refund such a full-game
moneyline as a push ("TIED") and grade spreads/totals/props off the corrupt record, while
the CBB research paths (reconcile_outcomes, public_factorial_backtest) already refuse it.
A tied FG final in these sports is a data error: every selection on that event must stay
UNGRADED (re-gradable) -- never a push, never a W/L. NFL ties remain legal pushes.
"""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import settle

CBB_TIE = {"sport": "CBB", "status": "final", "event_id": "C9", "home_score": 70, "away_score": 70,
           "home_periods": [35, 35], "away_periods": [30, 40]}
CFB_TIE = {"sport": "CFB", "status": "final", "event_id": "F9", "home_score": 21, "away_score": 21,
           "home_periods": [7, 7, 0, 7], "away_periods": [0, 7, 7, 7]}
NFL_TIE = {"sport": "NFL", "status": "final", "event_id": "N9", "home_score": 20, "away_score": 20,
           "home_periods": [7, 3, 7, 3, 0], "away_periods": [3, 7, 3, 7, 0]}


def sel(ev, **kw):
    return dict({"sport": ev["sport"], "event_id": ev["event_id"], "price": -110,
                 "period": "FG"}, **kw)


class NoTieFinals(unittest.TestCase):
    def test_cbb_fg_moneyline_tied_final_is_ungraded_not_push(self):
        for side in ("home", "away"):
            g = settle(sel(CBB_TIE, market="moneyline", side=side), CBB_TIE)
            self.assertEqual((g.result, g.reason, g.profit_units),
                             ("UNGRADED", "TIED_FINAL_IMPOSSIBLE_CBB", 0.0))

    def test_cfb_fg_moneyline_tied_final_is_ungraded_not_push(self):
        g = settle(sel(CFB_TIE, market="moneyline", side="home"), CFB_TIE)
        self.assertEqual((g.result, g.reason), ("UNGRADED", "TIED_FINAL_IMPOSSIBLE_CFB"))

    def test_corrupt_event_blocks_every_game_market_and_period(self):
        for kw in ({"market": "spread", "side": "home", "line": -1.5},
                   {"market": "total", "side": "over", "line": 139.5},
                   {"market": "team_total", "team": "away", "side": "under", "line": 70.5},
                   {"market": "moneyline", "side": "away", "period": "H1"}):
            g = settle(sel(CBB_TIE, **kw), CBB_TIE)
            self.assertEqual((g.result, g.reason), ("UNGRADED", "TIED_FINAL_IMPOSSIBLE_CBB"), kw)

    def test_nfl_tie_still_pushes(self):
        g = settle(sel(NFL_TIE, market="moneyline", side="home"), NFL_TIE)
        self.assertEqual((g.result, g.reason), ("P", "TIED"))

    def test_cbb_tied_half_still_pushes_when_final_decided(self):
        ev = {"sport": "CBB", "status": "final", "event_id": "C8", "home_score": 72,
              "away_score": 70, "home_periods": [35, 37], "away_periods": [35, 35]}
        g = settle(sel(ev, market="moneyline", side="home", period="H1"), ev)
        self.assertEqual((g.result, g.reason), ("P", "TIED"))
        self.assertEqual(settle(sel(ev, market="moneyline", side="home"), ev).result, "W")

    def test_not_final_tie_unchanged(self):
        ev = dict(CBB_TIE, status="in_progress")
        self.assertEqual(settle(sel(ev, market="moneyline", side="home"), ev).reason,
                         "EVENT_NOT_FINAL")


if __name__ == "__main__":
    unittest.main()
