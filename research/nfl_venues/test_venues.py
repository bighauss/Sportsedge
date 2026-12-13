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

if __name__ == "__main__":
    unittest.main()
