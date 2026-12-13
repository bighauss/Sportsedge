import json, tempfile, unittest
from pathlib import Path
from datetime import datetime, timezone
import sys
sys.path.insert(0, str(Path(__file__).parent))
import sleeper

class TestSleeper(unittest.TestCase):
    def test_take_roundtrip(self):
        raw = b'{"player1": {"status": "Active"}}'
        obs = "2026-12-13T12:00:00Z"
        kick = {"BUF@MIA": "2026-12-13T18:00:00Z"}
        with tempfile.TemporaryDirectory() as d:
            r = sleeper.take(raw, obs, 2026, 14, kick, d)
            self.assertEqual(r["label"], "PAPER_0U_SLEEPER_FALLBACK")
            self.assertTrue((Path(d) / r["file"]).exists())
            self.assertEqual(r["player_count"], 1)
            self.assertEqual(r["games"]["BUF@MIA"], "PRE_KICKOFF")

if __name__ == "__main__":
    unittest.main()
