"""Regressions: nflverse NA tokens are unknown (never a value / crash) and the team filter
is exact-match, never substring (#57 P0 grading, PAPER / 0u). Synthetic rows only."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import nflverse_players, settle

NFL = {"sport": "NFL", "status": "final", "event_id": "E1", "home_score": 27, "away_score": 24}


def row(pid, team, **kw):
    base = {"season": "2026", "week": "13", "player_id": pid, "recent_team": team}
    base.update(kw)
    return base


ROWS = [
    row("RAM1", "LA", receiving_yards="80", receptions="6"),
    row("LAC1", "LAC", receiving_yards="40", receptions="3"),
    row("WR1", "KC", receiving_yards="55", receptions="5", rushing_tds="0",
        receiving_tds="1", special_teams_tds="NA"),
    row("RB1", "KC", rushing_yards="NA", carries="NA", receiving_yards="12"),
]


def sel(**kw):
    return dict({"sport": "NFL", "event_id": "E1", "price": -110, "period": "FG"}, **kw)


class TeamFilterExact(unittest.TestCase):
    def test_string_filter_is_not_substring(self):
        box = nflverse_players(ROWS, 2026, 13, team="LAC")
        self.assertEqual(set(box), {"LAC1"})          # Rams "LA" must not leak in

    def test_collection_filter(self):
        self.assertEqual(set(nflverse_players(ROWS, 2026, 13, team=["LA", "KC"])),
                         {"RAM1", "WR1", "RB1"})


class NATokensAreUnknown(unittest.TestCase):
    def test_na_fields_absent_from_record(self):
        box = nflverse_players(ROWS, 2026, 13)
        self.assertNotIn("special_teams_tds", box["WR1"])
        self.assertNotIn("rushing_yards", box["RB1"])

    def test_td_market_with_na_category_ungraded_not_crash(self):
        rec = {"WR1": {"participated": True, "team": "KC", "rushing_tds": "0",
                       "receiving_tds": "1", "special_teams_tds": "NA"}}
        r = settle(sel(market="anytime_td", player_id="WR1", side="yes"), NFL, rec)
        self.assertEqual((r.result, r.reason), ("UNGRADED", "TD_FIELDS_INCOMPLETE"))

    def test_ou_with_na_stat_ungraded(self):
        box = nflverse_players(ROWS, 2026, 13)
        r = settle(sel(market="rush_yds", player_id="RB1", side="under", line=0.5), NFL, box)
        self.assertEqual((r.result, r.reason), ("UNGRADED", "PLAYER_STAT_MISSING"))
        r = settle(sel(market="rec_yds", player_id="RB1", side="over", line=11.5), NFL, box)
        self.assertEqual(r.result, "W")


if __name__ == "__main__":
    unittest.main()
