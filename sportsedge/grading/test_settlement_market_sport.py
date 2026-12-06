"""A player-prop market must belong to the event's sport. A basketball market on a
football event (or vice versa) is a mis-keyed selection and must fail closed instead of
grading from whatever box columns happen to share a name."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

NFL = {"sport": "NFL", "status": "final", "event_id": "nfl:e1", "home_score": 20, "away_score": 17}
CBB = {"sport": "CBB", "status": "final", "event_id": "cbb:e1", "home_score": 70, "away_score": 65}


def sel(ev, **kw):
    return dict({"sport": ev["sport"], "event_id": ev["event_id"], "price": -110,
                 "period": "FG", "player_id": "P1"}, **kw)


class MarketSportScope(unittest.TestCase):
    def test_basketball_points_on_football_event_raises(self):
        players = {"P1": {"participated": True, "points": 12}}
        with self.assertRaisesRegex(SettlementInputError, "MARKET_NOT_VALID_FOR_SPORT"):
            settle(sel(NFL, market="pts", side="over", line=10.5), NFL, players)

    def test_football_yards_on_basketball_event_raises(self):
        players = {"P1": {"participated": True, "rushing_yards": 40}}
        with self.assertRaisesRegex(SettlementInputError, "MARKET_NOT_VALID_FOR_SPORT"):
            settle(sel(CBB, market="rush_yds", side="over", line=30.5), CBB, players)

    def test_td_market_on_basketball_event_raises(self):
        players = {"P1": {"participated": True, "rushing_tds": 0, "receiving_tds": 0,
                          "special_teams_tds": 0}}
        with self.assertRaisesRegex(SettlementInputError, "MARKET_NOT_VALID_FOR_SPORT"):
            settle(sel(CBB, market="anytime_td", side="yes"), CBB, players)

    def test_mismatch_raises_even_when_player_dnp(self):
        # Identity/market validity is checked before any VOID.
        with self.assertRaisesRegex(SettlementInputError, "MARKET_NOT_VALID_FOR_SPORT"):
            settle(sel(NFL, market="reb", side="over", line=5.5), NFL,
                   {"P1": {"participated": False}})

    def test_valid_markets_still_grade(self):
        g = settle(sel(CBB, market="pts", side="over", line=10.5), CBB,
                   {"P1": {"participated": True, "points": 12}})
        self.assertEqual(g.result, "W")
        g = settle(sel(NFL, market="rush_yds", side="under", line=30.5), NFL,
                   {"P1": {"participated": True, "rushing_yards": 40}})
        self.assertEqual(g.result, "L")
        for sp in ("NFL", "CFB"):
            ev = dict(NFL, sport=sp)
            g = settle(sel(ev, market="anytime_td", side="yes"), ev,
                       {"P1": {"participated": True, "rushing_tds": 1, "receiving_tds": 0,
                               "special_teams_tds": 0}})
            self.assertEqual(g.result, "W")


if __name__ == "__main__":
    unittest.main()
