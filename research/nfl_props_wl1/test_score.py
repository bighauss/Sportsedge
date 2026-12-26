"""WL1 scorer unit tests (synthetic; no real prices)."""
import unittest

from research.nfl_props_wl1 import score as S


class T(unittest.TestCase):
    def test_name_match(self):
        self.assertTrue(S.name_match("Bijan Robinson", "B.Robinson"))
        self.assertTrue(S.name_match("Jaydon Blue", "Jaydon Blue"))
        self.assertTrue(S.name_match("Marvin Harrison Jr.", "M.Harrison"))
        self.assertFalse(S.name_match("Bijan Robinson", "B.Roberts"))
        self.assertFalse(S.name_match("Brian Robinson", "Bijan Robinson"))

    def test_poisson_over_is_strict(self):
        self.assertAlmostEqual(S.pois_over(4.0, 4.5), 1 - sum(S.math.exp(-4) * 4 ** k / S.math.factorial(k)
                                                             for k in range(5)))
        self.assertEqual(S.pois_over(0.0, 0.5), 0.0)

    def test_p_over_markets(self):
        opp = dict(tgt=8.0, car=2.0, att=0.0)
        rt = dict(catch=.6, ypt=8.0, ypc=4.0, comp=.6, ypa=7.0, tdr=.05)
        p, mu = S.p_over("Receiving Yards", opp, rt, 64.0)
        self.assertAlmostEqual(mu, 64.0)
        self.assertAlmostEqual(p, 0.5)
        p, mu = S.p_over("Rush + Rec Yards", opp, rt, 1.0)
        self.assertAlmostEqual(mu, 72.0)
        self.assertEqual(S.p_over("Passing Yards", opp, rt, 200.5)[0], 0.0)

    def test_logloss_clamped(self):
        self.assertTrue(S.ll(0.0, 1.0) < 40)
        self.assertAlmostEqual(S.ll(.5, 1.0), S.math.log(2))

    def test_summary_shapes_and_verdict(self):
        out = [dict(game=f"G{i % 3}", market="Receptions", over="-110", under="-110", p_model=.6,
                    p_market=.5, p_blend=.525, y=float(i % 2)) for i in range(12)]
        s = S.summarize(out)
        self.assertEqual(s["n_games"], 3)
        self.assertIn(s["primary"]["verdict"], ("PASS", "FAIL"))
        self.assertEqual(s["secondary"]["edge_rule"]["n"], 12)


if __name__ == "__main__":
    unittest.main()
