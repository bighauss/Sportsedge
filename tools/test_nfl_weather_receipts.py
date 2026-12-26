import unittest
import nfl_weather_receipts as W


class Requests(unittest.TestCase):
    def test_outdoor_only_and_reasons(self):
        games = [{"away": "BUF", "home": "NE", "kickoff_utc": "2026-12-27T18:00:00Z"},
                 {"away": "KC", "home": "LV", "kickoff_utc": "2026-12-27T21:00:00Z"},
                 {"away": "MIA", "home": "NYJ"},
                 {"away": "X", "home": "ZZZ", "kickoff_utc": "2026-12-27T18:00:00Z"},
                 {"away": "LA", "home": "SEA", "neutral": True, "kickoff_utc": "2026-12-27T18:00:00Z"}]
        todo, skipped = W.requests_for(games)
        self.assertEqual([k for k, _ in todo], ["BUF@NE"])
        req = todo[0][1]
        self.assertEqual((req["roof_status"], req["purpose"]), ("OPEN", "PERSONAL_NONCOMMERCIAL_RESEARCH"))
        self.assertNotIn("@", req["event_id"])
        reasons = dict(skipped)
        self.assertIn("roof", reasons["KC@LV"])
        self.assertEqual(reasons["MIA@NYJ"], "no kickoff_utc")
        self.assertIn("UNKNOWN_TEAM", reasons["X@ZZZ"])
        self.assertEqual(reasons["LA@SEA"], "neutral site unmapped")


if __name__ == "__main__":
    unittest.main()
