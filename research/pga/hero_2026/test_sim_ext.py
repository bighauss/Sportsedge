"""Synthetic contract tests for the research extension; not evidence of predictive skill."""
import unittest
import numpy as np
from research.pga.hero_2026.sim_ext import simulate_scores, settle, summarize, matchup


def g(pid, sg=0.0, sd=2.8):
    return dict(player_id=pid, sg_ott=sg, sg_app=0.0, sg_arg=0.0, sg_putt=0.0, round_sd=sd)


class DeadHeatAndPlayoff(unittest.TestCase):
    def test_dead_heat_top1_of_three_tied(self):
        tot = np.array([[270, 270, 270, 280]])
        s = settle(tot, np.random.default_rng(0), tops=(1, 2))
        self.assertAlmostEqual(s["top1"][0, 0], 1 / 3)
        self.assertAlmostEqual(s["top2"][0, :3].sum(), 2.0)
        self.assertEqual(s["top2"][0, 3], 0.0)
        self.assertEqual(s["win"][0].sum(), 1.0)          # playoff: exactly one winner
        self.assertTrue(s["lead_tie"][0, :3].all())

    def test_no_dead_heat_when_inside(self):
        tot = np.array([[268, 270, 270, 275, 276, 280]])
        s = settle(tot, np.random.default_rng(0), tops=(5,))
        self.assertEqual(list(s["top5"][0]), [1, 1, 1, 1, 1, 0])

    def test_dead_heat_straddling_last_slot(self):
        tot = np.array([[268, 269, 270, 271, 272, 272, 272, 280]])
        s = settle(tot, np.random.default_rng(0), tops=(5,))
        self.assertAlmostEqual(s["top5"][0, 4], 1 / 3)
        self.assertAlmostEqual(s["top5"][0].sum(), 5.0)

    def test_win_and_topn_sum_to_slots_every_sim(self):
        players = [g(str(i), sg=0.1 * i) for i in range(20)]
        tot, rng = simulate_scores(players, 4000, 3)
        s = settle(tot, rng)
        self.assertTrue(np.allclose(s["win"].sum(1), 1))
        self.assertTrue(np.allclose(s["top5"].sum(1), 5))
        self.assertTrue(np.allclose(s["top10"].sum(1), 10))

    def test_integer_scores_create_ties(self):
        tot, rng = simulate_scores([g("a"), g("b")], 20000, 1)
        self.assertGreater((tot[:, 0] == tot[:, 1]).mean(), 0.03)

    def test_matchup_partitions_and_symmetry(self):
        tot, _ = simulate_scores([g("a"), g("b")], 50000, 5)
        m = matchup(tot, 0, 1)
        self.assertAlmostEqual(m["i"]["p"] + m["tie"]["p"] + m["j"]["p"], 1.0)
        self.assertLess(abs(m["i"]["p"] - m["j"]["p"]), 0.02)

    def test_stronger_player_more_likely(self):
        players = [g("a", 1.5), g("b", -1.5)]
        tot, rng = simulate_scores(players, 5000, 2)
        r = summarize(players, tot, settle(tot, rng, tops=(1,)) | {"top5": np.zeros((5000, 2)), "top10": np.zeros((5000, 2))})
        self.assertGreater(r["a"]["win"]["p"], r["b"]["win"]["p"])

    def test_repeatable_with_seed(self):
        p = [g("a"), g("b", 0.5)]
        self.assertTrue((simulate_scores(p, 100, 9)[0] == simulate_scores(p, 100, 9)[0]).all())

    def test_missing_skill_rejected(self):
        x = g("a"); x["sg_app"] = None
        with self.assertRaisesRegex(ValueError, "MISSING_OR_INVALID_SG_APP"):
            simulate_scores([x, g("b")], 10, 1)

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_PLAYER"):
            simulate_scores([g("a"), g("a")], 10, 1)


if __name__ == "__main__":
    unittest.main()
