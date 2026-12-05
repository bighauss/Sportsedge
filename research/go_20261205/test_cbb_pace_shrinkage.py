"""Synthetic unit tests for the CBB pace shrinkage backtest. Not evidence of skill."""
import math
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cbb_pace_shrinkage as P  # noqa: E402


def g(day, h, a, pace=70.0, hppp=1.0, appp=1.0, gid=None):
    tip = datetime(2026, 11, day, 20, tzinfo=timezone.utc)
    return dict(id=gid or day * 100 + h, tip=tip, day=tip.date(), periods=2, neutral=False, home=h, away=a,
                hpts=hppp * pace, apts=appp * pace, pace=pace, hppp=hppp, appp=appp,
                hname=f"T{h}", aname=f"T{a}", hdisp=f"T{h}", adisp=f"T{a}")


class Math(unittest.TestCase):
    def test_possessions_and_overtime_scaling(self):
        self.assertAlmostEqual(P.possessions(60, 10, 12, 20), 71.5)
        self.assertAlmostEqual(P.per40(90, 2), 90)
        self.assertAlmostEqual(P.per40(90, 3), 80)

    def test_shrink_boundaries(self):
        self.assertEqual(P.shrink(80, 0, 68, 3), 68)          # unseen team -> league
        self.assertEqual(P.shrink(80, 4, 68, 0), 80)          # k = 0 is the current model
        self.assertAlmostEqual(P.shrink(80, 3, 68, 3), 74)    # equal weight at n = k

    def test_project_total_league_average_teams(self):
        t = dict(n=5, pace=68.0, ortg=1.05, drtg=1.05)
        self.assertAlmostEqual(P.project_total(t, t, 68.0, 1.05, 3), 68 * 2.10)

    def test_p_over_symmetry(self):
        self.assertAlmostEqual(P.p_over(140, 140), 0.5)
        self.assertGreater(P.p_over(150, 140), 0.5)

    def test_bootstrap_refuses_few_clusters(self):
        with self.assertRaisesRegex(ValueError, "FEWER_THAN_5_CLUSTERS"):
            P.cluster_bootstrap({str(i): [1.0] for i in range(4)})
        r = P.cluster_bootstrap({str(i): [-1.0, -2.0] for i in range(6)}, reps=50)
        self.assertAlmostEqual(r["mean"], -1.5)
        self.assertLessEqual(r["lo"], r["hi"])


class Chronology(unittest.TestCase):
    def test_same_day_games_never_see_each_other(self):
        games = [g(1, 1, 2, pace=60), g(1, 3, 1, pace=90, gid=999), g(2, 1, 3, pace=70)]
        out = P.walk(games, (68.0, 1.0), ks=(0,))
        self.assertEqual([(r["nh"], r["na"]) for r in out], [(0, 0), (0, 0), (2, 1)])
        # team 1 prior pace on day 2 = mean(60, 90) = 75, team 3 = 90, league prior (<100 games) = 68
        self.assertAlmostEqual(out[2]["proj"][0], (75 + 90 - 68) * 2.0)


class MarketJoin(unittest.TestCase):
    def test_saint_and_state_and_alias(self):
        self.assertEqual(P.norm("St. Bonaventure"), P.norm("Saint Bonaventure"))
        self.assertEqual(P.norm("Ohio St."), P.norm("Ohio State"))
        self.assertEqual(P.norm("Miami FL"), "miami")

    def test_unique_join_swaps_side_but_never_guesses(self):
        row = dict(g(2, 1, 2), proj={0: 140.0}, actual=140.0, nh=1, na=1)
        q = dict(date=row["day"].isoformat(), home="T2", away="T1", line=139.5, over=-110, under=-110)
        joined, unmatched, swapped = P.join_market([q], [row])
        self.assertEqual((len(joined), swapped), (1, 1))
        q2 = dict(q, home="T9")
        joined, unmatched, swapped = P.join_market([q2], [row])
        self.assertEqual((len(joined), len(unmatched)), (0, 1))

    def test_illinois_college_excluded_from_roi_but_pros_not_matched(self):
        self.assertTrue(P.EXCLUDED_COLLEGE.search("Illinois Fighting Illini"))
        self.assertTrue(P.EXCLUDED_COLLEGE.search("Tennessee Volunteers"))
        self.assertFalse(P.EXCLUDED_COLLEGE.search("Tennessee Tech Golden Eagles"))
        self.assertTrue(P.EXCLUDED_COLLEGE.search("UIC Flames"))


if __name__ == "__main__":
    unittest.main()
