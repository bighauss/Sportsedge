"""Dec 2 2026 owner ruling (supersedes the Nov 28 / #57 P1 hide): the CFB runner card shows a star
rating out of 5 and a flame on the best plays, plus each play's kickoff time (Nov 23 ruling)."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R

def doc(stars, flames, kickoff="2026-12-05T20:00:00+00:00"):
    row = dict(rank=1, stars=stars, flames=flames, game="A @ B", market="Total", pick="Over 50.5",
               odds=-110, proj=52.0, p_model=0.55, p_market=0.5, p_blend=0.515, ev_raw=0.05, ev_blend=-0.01,
               kickoff_utc=kickoff)
    card = dict(run_utc="2026-11-28T15:00:00+00:00", eligibility=dict(state="PAPER", reasons=["x"]),
                lines_captured=1, rows=[row], withheld=[], receipts=[])
    return dict(card=card, model_projections=dict(model_file_sha256="0" * 64, games=[]))

class RatingsAndKickoff(unittest.TestCase):
    def table_row(self, d):
        return [l for l in R.render(d).splitlines() if l.startswith("| 1 |")][0]

    def test_stars_and_fire_rendered(self):
        row = self.table_row(doc(3, "FIRE"))
        self.assertIn("\u2605\u2605\u2605", row)
        self.assertNotIn("\u2605\u2605\u2605\u2605", row)
        self.assertIn("\U0001F525", row)
        self.assertIn("| Rating |", R.render(doc(3, "FIRE")))

    def test_no_flame_when_not_flagged(self):
        row = self.table_row(doc(2, ""))
        self.assertIn("\u2605\u2605", row)
        self.assertNotIn("\U0001F525", row)

    def test_kickoff_time_shown_in_central(self):
        row = self.table_row(doc(1, ""))
        self.assertIn("2:00 PM CT", row)
        self.assertEqual(len(row.split("|")), 17)

    def test_missing_kickoff_does_not_crash(self):
        row = self.table_row(doc(1, "", kickoff=None))
        self.assertIn("| - |", row)

    def test_internal_fields_preserved(self):
        d = doc(2, True)
        R.render(d)
        self.assertEqual(d["card"]["rows"][0]["stars"], 2)
        self.assertTrue(d["card"]["rows"][0]["flames"])

if __name__ == "__main__":
    unittest.main()
