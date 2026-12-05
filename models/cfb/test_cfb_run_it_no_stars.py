"""P1 (#57): the CFB runner card must not display unvalidated star/FIRE confidence tiers.

Dec 5 2026: each ranked row also shows its kickoff time (CT, Nov 23 ruling); the per-row
"unvalidated estimate" label stays on every row.
"""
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

def table_row(d):
    return [l for l in R.render(d).splitlines() if l.startswith("| 1 |")][0]

class NoUnvalidatedTiers(unittest.TestCase):
    def test_stars_and_fire_not_rendered(self):
        d = doc(3, True)
        out = R.render(d)
        table = table_row(d)
        self.assertNotIn("***", table)
        self.assertNotIn("\u2605", table)
        self.assertNotIn("FIRE", table)
        self.assertNotIn("\U0001F525", table)
        self.assertIn("unvalidated estimate", table)
        self.assertNotIn("| Stars |", out)
        self.assertIn("| Challenger EV blend | EV basis |", out)
        self.assertEqual(len(table.split("|")), 17)

    def test_kickoff_time_shown_in_central(self):
        self.assertIn("| 2:00 PM CT |", table_row(doc(1, False)))

    def test_missing_kickoff_shows_dash_and_keeps_label(self):
        row = table_row(doc(1, False, kickoff=None))
        self.assertIn("| - | unvalidated estimate |", row)

    def test_internal_fields_preserved(self):
        d = doc(2, True)
        R.render(d)
        self.assertEqual(d["card"]["rows"][0]["stars"], 2)
        self.assertTrue(d["card"]["rows"][0]["flames"])

if __name__ == "__main__":
    unittest.main()
