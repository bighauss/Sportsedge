import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import venues

class TestVenues(unittest.TestCase):
    def test_all_32(self):
        v = venues.load()
        self.assertEqual(len(v), 32)
        for team, d in v.items():
            self.assertIn(d["roof"], ("open", "fixed", "retractable"))
            self.assertTrue(-90 <= d["lat"] <= 90)
            self.assertTrue(-180 <= d["lon"] <= 180)

    def test_la_alias(self):
        self.assertEqual(venues.get("LAR")["stadium_id"], "sofi")
        self.assertEqual(venues.get("LA")["stadium_id"], "sofi")

    def test_unknown_raises(self):
        with self.assertRaises(KeyError):
            venues.get("XXX")

    def test_shared_stadiums(self):
        self.assertEqual(venues.get("LAC")["stadium_id"], venues.get("LA")["stadium_id"])
        self.assertEqual(venues.get("NYG")["stadium_id"], venues.get("NYJ")["stadium_id"])

    def test_csv_matches(self):
        import csv
        from pathlib import Path
        rows = list(csv.DictReader(open(Path(__file__).parent / "venues.csv")))
        self.assertEqual(len(rows), 32)
        for r in rows:
            v = venues.get(r["team"])
            self.assertEqual(v["stadium_id"], r["stadium_id"])
            self.assertEqual(v["roof"], r["roof"])
            self.assertAlmostEqual(v["lat"], float(r["lat"]), places=6)
            self.assertAlmostEqual(v["lon"], float(r["lon"]), places=6)
        self.assertEqual({r["team"] for r in rows}, set(venues.load()))
        with self.assertRaises(KeyError) as cm:
            venues.get_for_game("GB", neutral_site=True)
        self.assertIn("NEUTRAL_SITE_UNMAPPED", str(cm.exception))

if __name__ == "__main__":
    unittest.main()
