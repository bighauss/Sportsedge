"""CBB travel/rest features: pure, point-in-time (only games strictly before the one featurized)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import travel_features as T  # noqa: E402

PLACES = {"A": (40.0, -75.0, 10.0, -5), "B": (40.0, -105.0, 1600.0, -7), "N": (36.0, -115.0, 600.0, -8)}
HOME = {"t1": "A", "t2": "B"}


class Haversine(unittest.TestCase):
    def test_known_distance(self):
        self.assertAlmostEqual(T.miles((40.7128, -74.0060), (34.0522, -118.2437)), 2445.6, delta=3)
        self.assertEqual(T.miles((1, 2), (1, 2)), 0.0)


class Features(unittest.TestCase):
    def sched(self):
        return [  # (game_id, date, home, away, venue_place, neutral)
            ("g1", "2026-01-01", "t1", "t2", "A", False),
            ("g2", "2026-01-04", "t2", "t1", "B", False),
            ("g3", "2026-01-05", "t1", "t2", "N", True),
        ]

    def test_first_game_rest_unknown_and_trip_from_home(self):
        f = T.features(self.sched(), HOME, PLACES)["g1"]
        self.assertIsNone(f["home_rest_days"]); self.assertIsNone(f["away_rest_days"])
        self.assertAlmostEqual(f["away_trip_miles"], T.miles((40, -105), (40, -75)), places=6)
        self.assertEqual(f["home_trip_miles"], 0.0)
        self.assertEqual((f["away_tz_shift"], f["home_tz_shift"]), (2, 0))      # B (-7) to A (-5): two hours east

    def test_rest_and_trip_from_previous_venue(self):
        fs = T.features(self.sched(), HOME, PLACES)
        f = fs["g3"]                                                           # both teams last played at B
        self.assertEqual((f["home_rest_days"], f["away_rest_days"]), (1, 1))
        self.assertAlmostEqual(f["home_trip_miles"], T.miles((40, -105), (36, -115)), places=6)
        self.assertEqual(f["home_tz_shift"], -1)
        self.assertEqual(fs["g2"]["away_rest_days"], 3)

    def test_altitude_is_visitor_climb_only(self):
        fs = T.features(self.sched(), HOME, PLACES)
        self.assertEqual(fs["g2"]["away_altitude_gain_m"], 1590.0)              # t1 home A (10 m) at B (1600 m)
        self.assertEqual(fs["g1"]["away_altitude_gain_m"], 0.0)                 # descending is not a penalty
        self.assertEqual(fs["g2"]["home_altitude_gain_m"], 0.0)                 # at its own arena
        self.assertEqual(fs["g3"]["home_altitude_gain_m"], 590.0)               # neutral N: t1 from A (10 m) to 600 m
        self.assertEqual(fs["g3"]["away_altitude_gain_m"], 0.0)                 # t2 from B (1600 m) descends

    def test_unknown_place_is_none_not_guessed(self):
        s = self.sched() + [("g4", "2026-01-09", "t1", "t9", "A", False)]
        f = T.features(s, HOME, PLACES)["g4"]
        self.assertIsNone(f["away_trip_miles"]); self.assertIsNone(f["away_tz_shift"])
        self.assertEqual(f["missing"], ["t9:home_place"])

    def test_order_and_future_games_do_not_leak(self):
        a = T.features(self.sched(), HOME, PLACES)
        b = T.features(list(reversed(self.sched())) + [("g9", "2026-02-01", "t1", "t2", "B", False)], HOME, PLACES)
        for g in ("g1", "g2", "g3"):
            self.assertEqual(a[g], b[g])

    def test_same_day_duplicate_team_refused(self):
        s = self.sched() + [("g5", "2026-01-05", "t1", "t2", "A", False)]
        with self.assertRaisesRegex(ValueError, "TEAM_TWICE_SAME_DATE"):
            T.features(s, HOME, PLACES)


if __name__ == "__main__":
    unittest.main()
