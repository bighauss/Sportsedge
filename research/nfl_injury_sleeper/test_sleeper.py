import tempfile, unittest
from pathlib import Path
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

    def test_empty_payload_rejected(self):
        with self.assertRaises(sleeper.Reject) as cm:
            sleeper.take(b"{}", "2026-12-13T12:00:00Z", 2026, 14, {"A@B": "2026-12-13T18:00:00Z"}, "/tmp")
        self.assertIn("EMPTY_PAYLOAD", str(cm.exception))

    def test_no_games_rejected(self):
        with self.assertRaises(sleeper.Reject) as cm:
            sleeper.take(b'{"p":1}', "2026-12-13T12:00:00Z", 2026, 14, {}, "/tmp")
        self.assertIn("NO_GAMES", str(cm.exception))

    def test_blank_gametime_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            g = Path(d) / "games.csv"
            g.write_text("season,week,gameday,gametime,away_team,home_team\n"
                         "2026,14,2026-12-13,13:00,BUF,MIA\n"
                         "2026,14,2026-12-13,,KC,LV\n")
            with self.assertRaises(sleeper.Reject) as cm:
                sleeper.kickoffs(str(g), 2026, 14)
            self.assertIn("NO_KICKOFF:KC@LV", str(cm.exception))

if __name__ == "__main__":
    unittest.main()
