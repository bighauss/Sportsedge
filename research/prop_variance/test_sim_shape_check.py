import os, random, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sim_shape_check as S
from nfl_prop_dist import DistError, build


def _params():
    rng = random.Random(1)
    tr = [(f, rng.gammavariate(2.0, f / 2.0)) for f in (rng.uniform(15, 90) for _ in range(4000))]
    return build({"rec_yds": tr}, [2018])


class SimShapeCheck(unittest.TestCase):
    def setUp(self):
        self.p = _params()

    def test_symmetric_sim_overstates_over_at_mean_vs_skewed_table(self):
        rng = random.Random(2)
        vals = [max(0.0, rng.gauss(50, 15)) for _ in range(20000)]
        rows = {d: (ps, pt) for d, _, ps, pt in S.compare(self.p, "rec_yds", vals)}
        ps, pt = rows[0.0]
        self.assertGreater(ps - pt, 0.04)

    def test_matching_shape_has_small_gap(self):
        rng = random.Random(3)
        vals = [rng.gammavariate(2.0, 25.0) for _ in range(40000)]
        for _, _, ps, pt in S.compare(self.p, "rec_yds", vals):
            self.assertLess(abs(ps - pt), 0.03)

    def test_fail_closed_and_ineligible(self):
        with self.assertRaises(DistError):
            S.compare(self.p, "pass_tds", [1, 2])
        with self.assertRaises(DistError):
            S.compare(self.p, "rec_yds", [])
        self.assertEqual(S.compare(self.p, "rec_yds", [1.0] * 100), [])
        with self.assertRaises(DistError):  # stat absent from params
            S.compare(self.p, "rush_yds", [40.0, 60.0])

    def test_summary(self):
        rows = [dict(stat="rec_yds", delta=0.0, p_sim=0.5, p_table=0.4),
                dict(stat="rec_yds", delta=0.1, p_sim=0.3, p_table=0.35)]
        s = S.summarize(rows)["rec_yds"]
        self.assertEqual(s["pairs"], 2); self.assertAlmostEqual(s["mean_gap"], 0.025)
        self.assertAlmostEqual(s["max_abs_gap"], 0.1); self.assertAlmostEqual(s["mean_gap_at_mean_line"], 0.1)

    def test_player_values_sums_keys_and_missing_is_zero(self):
        raw = [{"A": ({"x": {"rcy": 30}}, 0)}, {"A": ({}, 0)}]
        self.assertEqual(S.player_values(raw, "A", "x", "rec_yds"), [30, 0])


if __name__ == "__main__":
    unittest.main()
