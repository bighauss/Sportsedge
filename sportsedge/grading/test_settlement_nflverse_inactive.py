"""Synthetic tests: nflverse weekly-roster INA -> VOID; other absences stay UNGRADED."""
import unittest

from sportsedge.grading.nflverse_inactive import nflverse_inactive_void
from sportsedge.grading.settlement import (SettlementInputError,
                                           nflverse_players, settle)

EV = {"sport": "NFL", "event_id": "g1", "status": "final", "home_score": 24, "away_score": 17}
STATS = [{"season": 2026, "week": 13, "player_id": "00-A", "recent_team": "KC",
          "receiving_yards": 55}]


def sel(pid):
    return {"sport": "NFL", "event_id": "g1", "market": "rec_yds", "side": "over",
            "line": 40.5, "price": -110, "player_id": pid}


def roster(pid, status, week=13):
    return {"season": 2026, "week": week, "gsis_id": pid, "status": status, "team": "KC"}


class InactiveVoid(unittest.TestCase):
    def setUp(self):
        self.box = nflverse_players(STATS, 2026, 13)

    def test_inactive_player_voids(self):
        box = nflverse_inactive_void(self.box, [roster("00-B", "INA")], 2026, 13)
        r = settle(sel("00-B"), EV, box)
        self.assertEqual((r.result, r.reason, r.profit_units),
                         ("VOID", "PLAYER_DID_NOT_PARTICIPATE", 0.0))

    def test_without_roster_absent_player_is_ungraded(self):
        self.assertEqual(settle(sel("00-B"), EV, self.box).result, "UNGRADED")

    def test_active_or_reserve_absent_stays_ungraded(self):
        for st in ("ACT", "RES", "DEV", ""):
            box = nflverse_inactive_void(self.box, [roster("00-B", st)], 2026, 13)
            self.assertEqual(settle(sel("00-B"), EV, box).result, "UNGRADED", st)

    def test_other_week_ignored(self):
        box = nflverse_inactive_void(self.box, [roster("00-B", "INA", week=12)], 2026, 13)
        self.assertEqual(settle(sel("00-B"), EV, box).result, "UNGRADED")

    def test_inactive_with_stats_conflict_raises(self):
        with self.assertRaises(SettlementInputError):
            nflverse_inactive_void(self.box, [roster("00-A", "INA")], 2026, 13)

    def test_duplicate_roster_row_raises(self):
        with self.assertRaises(SettlementInputError):
            nflverse_inactive_void(self.box, [roster("00-B", "INA"), roster("00-B", "ACT")],
                                   2026, 13)

    def test_does_not_mutate_and_keeps_graded_player(self):
        before = {k: dict(v) for k, v in self.box.items()}
        box = nflverse_inactive_void(self.box, [roster("00-B", "ina")], 2026, 13)
        self.assertEqual(self.box, before)
        self.assertEqual(settle(sel("00-A"), EV, box).result, "W")


if __name__ == "__main__":
    unittest.main()
