"""Synthetic tests only."""
import os, sys, unittest
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
import opportunity_error as O


def build(weeks):
    """weeks: list of (targets, yards, team_targets, snaps); one WR on team T."""
    stats, snaps, team_t = {}, {}, defaultdict(float)
    for wk, (t, y, tt, sn) in enumerate(weeks, 1):
        stats[("p1", wk)] = dict(targets=str(t), receiving_yards=str(y), position="WR", team="T")
        snaps[("p1", wk)] = (sn, sn / 60, "T")
        team_t[("T", wk)] = tt
    return stats, snaps, team_t


class Rows(unittest.TestCase):
    def test_point_in_time_and_min_prior(self):
        rs = O.rows(*build([(5, 50, 30, 40)] * 3 + [(10, 200, 30, 40)]))
        self.assertEqual([r["week"] for r in rs], [4])        # needs 3 prior games
        r = rs[0]
        self.assertAlmostEqual(r["share"], 5 / 30)              # week 4's own 10 targets not used
        self.assertAlmostEqual(r["ypt"], 10.0)

    def test_inactive_weeks_excluded(self):
        st, sn, tt = build([(5, 50, 30, 40)] * 4)
        sn[("p1", 4)] = (0, 0, "T")
        self.assertEqual(O.rows(st, sn, tt), [])

    def test_perfect_opportunity_removes_all_error_when_efficiency_constant(self):
        st, sn, tt = build([(5, 50, 30, 40), (5, 50, 30, 40), (5, 50, 30, 40), (8, 80, 32, 50), (3, 30, 30, 30)])
        res = O.evaluate(O.rows(st, sn, tt))["all"]
        self.assertAlmostEqual(res["ORACLE_OPP"]["share_of_base_mse_removed"], 1.0)
        self.assertLess(res["ORACLE_YPT_ONLY"]["share_of_base_mse_removed"], 1.0)


if __name__ == "__main__":
    unittest.main()
