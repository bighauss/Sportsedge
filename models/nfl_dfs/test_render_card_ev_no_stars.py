"""P1 (#57): the NFL PNG card must not show unvalidated stars, flames or Kelly units."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = sys.argv[:1]  # the legacy script read argv at import time
import render_card_ev as R

ROW = dict(play="X Over 50.5 rec_yds", kind="Prop", price=-110, p_model=0.56, p_market_nv=0.5,
           raw_ev=0.069, blended_ev=0.0145, stars=4, conf="Medium", size_u=1.25)
EV = {"proj": {"PIT": 21.0, "CIN": 24.0, "total": 45.0}, "plays": [dict(ROW), dict(ROW)],
      "model_market_disagree": [], "captured": "2026-11-15 12:00 CT, DK"}


class NoUnvalidatedTiers(unittest.TestCase):
    def test_tile_text_has_no_stars_or_units(self):
        text = " | ".join(R.prop_tile_lines(dict(ROW)))
        self.assertNotIn("★", text)
        self.assertNotIn("1.25u", text)
        self.assertIn("UNRATED", text)
        self.assertIn("PAPER 0u", text)

    def test_no_star_or_flame_helpers(self):
        self.assertFalse(hasattr(R, "stars"))
        self.assertFalse(hasattr(R, "flame"))

    def test_render_does_not_mutate_and_draws(self):
        ev = {**EV, "plays": [dict(ROW)]}
        with tempfile.TemporaryDirectory() as t:
            size = R.render(ev, os.path.join(t, "c.png"))
            self.assertTrue(os.path.getsize(os.path.join(t, "c.png")) > 0)
        self.assertEqual(size[0], R.W)
        self.assertEqual((ev["plays"][0]["stars"], ev["plays"][0]["size_u"]), (4, 1.25))


if __name__ == "__main__":
    unittest.main()
