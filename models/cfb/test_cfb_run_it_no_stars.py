"""P1 (#57): the CFB runner card must not display unvalidated star/FIRE confidence tiers."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R

def doc(stars, flames):
    row = dict(rank=1, stars=stars, flames=flames, game="A @ B", market="Total", pick="Over 50.5",
               odds=-110, proj=52.0, p_model=0.55, p_market=0.5, p_blend=0.515, ev_raw=0.05, ev_blend=-0.01)
    card = dict(run_utc="2026-11-28T15:00:00+00:00", eligibility=dict(state="PAPER", reasons=["x"]),
                lines_captured=1, rows=[row], withheld=[], receipts=[])
    return dict(card=card, model_projections=dict(model_file_sha256="0" * 64, games=[]))

class NoUnvalidatedTiers(unittest.TestCase):
    def test_stars_and_fire_not_rendered(self):
        out = R.render(doc(3, True))
        table = [l for l in out.splitlines() if l.startswith("| 1 |")][0]
        self.assertNotIn("***", table)
        self.assertNotIn("FIRE", table)
        self.assertIn("unvalidated", table)
        self.assertNotIn("| Stars |", out)
        self.assertIn("| Challenger EV blend | EV basis |", out)
        self.assertEqual(len(table.split("|")), 16)

    def test_internal_fields_preserved(self):
        d = doc(2, True)
        R.render(d)
        self.assertEqual(d["card"]["rows"][0]["stars"], 2)
        self.assertTrue(d["card"]["rows"][0]["flames"])

if __name__ == "__main__":
    unittest.main()
