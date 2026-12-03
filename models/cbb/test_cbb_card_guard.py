import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_card_guard as G


def row(gid, market, side, price, m, k, line=None, push=0.0):
    return dict(game_id=gid, market=market, side=side, price=price, model_p=m, market_p=k, line=line, push_p=push)


class Guard(unittest.TestCase):
    def test_tonight_headline_row_is_held_and_blend_ev_is_small(self):
        r = row("cpe", "h1_total", "under", -110, .718, .489, 82.5)
        x = G.apply_guard([r])["held"][0]
        self.assertAlmostEqual(x["raw_ev"], .718 * (1 + 100 / 110) - 1, places=9)
        self.assertLess(x["blend_ev"], .06)
        self.assertIn("DISAGREE_GAP", x["hold"])

    def test_modest_disagreement_is_ranked_by_blend_not_raw(self):
        a = row("g1", "total", "over", -110, .63, .52, 140.5)
        b = row("g2", "spread", "home", -110, .64, .53, -3.5)
        res = G.apply_guard([a, b])
        self.assertEqual([x["game_id"] for x in res["ranked"]], ["g2", "g1"])
        self.assertEqual(res["ranked"][0]["rank"], 1)

    def test_blowout_spread_held_even_with_small_gap(self):
        r = row("g", "spread", "away", -110, .54, .50, 30.5)
        self.assertEqual(G.apply_guard([r])["held"][0]["hold"], ["BLOWOUT_SPREAD"])

    def test_ratio_guard_low_side(self):
        r = row("g", "ml", "away", 400, .06, .20)
        self.assertIn("DISAGREE_RATIO", G.apply_guard([r])["held"][0]["hold"])

    def test_same_game_same_direction_is_one_exposure(self):
        a = row("g", "total", "under", -110, .63, .52, 150.5)
        b = row("g", "team_total_home", "under", -110, .62, .52, 75.5)
        res = G.apply_guard([a, b])
        self.assertEqual(len(res["ranked"]), 1)
        self.assertEqual(len(res["correlated"]), 1)

    def test_over_and_under_in_same_game_do_not_merge(self):
        a = row("g", "total", "over", -110, .63, .52, 150.5)
        b = row("g", "h1_total", "under", -110, .63, .52, 70.5)
        self.assertEqual(len(G.apply_guard([a, b])["ranked"]), 2)

    def test_w_zero_leaves_only_vig(self):
        r = row("g", "total", "over", -110, .63, .52, 150.5)
        res = G.apply_guard([r], blend_weight_model=0.0)
        self.assertEqual(res["ranked"], [])
        self.assertEqual(len(res["no_edge"]), 1)

    def test_push_is_unconditional_for_ev(self):
        r = row("g", "spread", "home", -110, .63, .52, -3.0, push=.05)
        x = G.apply_guard([r])["ranked"][0]
        pb = .25 * .63 + .75 * .52
        self.assertAlmostEqual(x["blend_ev"], .95 * (pb * (1 + 100 / 110) - 1), places=12)

    def test_bad_inputs_fail_closed(self):
        with self.assertRaises(ValueError):
            G.apply_guard([row("g", "total", "over", -50, .5, .5)])
        with self.assertRaises(ValueError):
            G.apply_guard([], blend_weight_model=1.5)


if __name__ == "__main__":
    unittest.main()
