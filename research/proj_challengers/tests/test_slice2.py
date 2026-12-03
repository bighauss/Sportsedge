"""Unit tests for HB1/O1, NP1 and TT1 pure functions (PAPER)."""
import math
import unittest

from research.proj_challengers.mlb_batter_outs import hb1
from research.proj_challengers.nfl_props import np1
from research.proj_challengers.cbb_team_totals import tt1

LG = {"1B": 0.14, "2B": 0.045, "3B": 0.004, "HR": 0.03}
LG["O"] = 1 - sum(LG.values())


def close(a, b, tol=1e-9):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(close(x, y, tol) for x, y in zip(a, b))
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=tol)


class Slice2(unittest.TestCase):


    def test_shrink_rates_sums_to_one_and_moves_to_prior(self):
        r = hb1.shrink_rates({"HR": 10, "O": 10}, 20, LG, 200)
        self.assertTrue(math.isclose(sum(r.values()), 1.0))
        self.assertTrue(LG["HR"] < r["HR"] < 0.5)
        self.assertTrue(close(hb1.shrink_rates({}, 0, LG, 200), LG))
        with self.assertRaises(ValueError):
            hb1.shrink_rates({}, 0, LG, 0)


    def test_adjust_for_pitcher_neutral_and_direction(self):
        self.assertTrue(close(hb1.adjust_for_pitcher(LG, 0.219, 0.219), LG))
        worse = hb1.adjust_for_pitcher(LG, 0.30, 0.219)
        self.assertTrue(hb1.hit_rate(worse) > hb1.hit_rate(LG))
        self.assertTrue(close(worse["2B"] / worse["1B"], LG["2B"] / LG["1B"]))
        self.assertTrue(math.isclose(sum(worse.values()), 1.0))


    def test_hits_pmf_matches_binomial_for_fixed_pa(self):
        h = hb1.hit_rate(LG)
        pmf = hb1.hits_pmf({4: 1.0}, LG)
        self.assertTrue(close(pmf, [math.comb(4, k) * h ** k * (1 - h) ** (4 - k) for k in range(5)]))


    def test_tb_pmf_mean_and_mixture_weights(self):
        pmf = hb1.tb_pmf({3: 0.5, 5: 0.5}, LG)
        per_mean = LG["1B"] + 2 * LG["2B"] + 3 * LG["3B"] + 4 * LG["HR"]
        self.assertTrue(math.isclose(sum(pmf), 1.0))
        self.assertTrue(close(sum(k * p for k, p in enumerate(pmf)), 4 * per_mean))
        with self.assertRaises(ValueError):
            hb1.mixture({}, [1.0])


    def test_outs_pmf_capped_at_27(self):
        pmf = hb1.outs_pmf(26.0, 0.68)
        self.assertTrue(len(pmf) == 28 and math.isclose(sum(pmf), 1.0))


    def test_outs_on_event(self):
        self.assertTrue(hb1.outs_on_event("grounded_into_double_play") == 2)
        self.assertTrue(hb1.outs_on_event("triple_play") == 3)
        self.assertTrue(hb1.outs_on_event("single") == 0 and hb1.outs_on_event("field_error") == 0)


    def test_normal_pmf(self):
        p = hb1.normal_pmf(16.0, 3.5)
        self.assertTrue(math.isclose(sum(p), 1.0) and max(range(28), key=p.__getitem__) == 16)


    def test_np1_ewma_and_shrink(self):
        m, n = np1.ewma([10, 10, 10])
        self.assertTrue(m == 10 and 0 < n <= 3)
        self.assertTrue(np1.ewma([]) == (None, 0.0))
        m2, _ = np1.ewma([0, 10])
        self.assertTrue(m2 > 5)  # recent weighted more
        self.assertTrue(np1.ewma(list(range(20)))[1] < 16)  # only the last 16 games count
        self.assertTrue(np1.shrink_mean(None, 0, 7.0, 2) == 7.0)
        self.assertTrue(np1.shrink_mean(10.0, 2.0, 0.0, 2.0) == 5.0)


    def test_np1_efficiency_and_opp_factor_floor(self):
        self.assertTrue(np1.efficiency(0, 0, 8.0, 40) == 8.0)
        with self.assertRaises(ValueError):
            np1.efficiency(1, -1, 8.0, 40)
        self.assertTrue(np1.opp_factor(0, 0, 100.0) == 1.0)
        f = np1.opp_factor(-500.0, 3, 10.0)  # negative allowed: stays real, floored
        self.assertIsInstance(f, float)
        self.assertTrue(close(f, math.sqrt(0.05)))
        self.assertTrue(np1.opp_factor(10, 10, 0) == 1.0)


    def test_np1_p_over(self):
        r = np1.ratio_quantiles([0.5, 1.0, 1.5, float("nan")])
        self.assertTrue(r == [0.5, 1.0, 1.5])
        self.assertTrue(close(np1.p_over(10.0, 9.5, r), 2 / 3))
        self.assertTrue(close(np1.p_over(10.0, 10.0, r), 1 / 3))
        self.assertTrue(np1.p_over(0.0, 0.5, r) == 0.0)
        with self.assertRaises(ValueError):
            np1.ratio_quantiles([float("nan")])


    def test_tt1(self):
        self.assertTrue(tt1.implied_team_totals(140.0, -6.0) == (73.0, 67.0))
        with self.assertRaises(ValueError):
            tt1.implied_team_totals(float("nan"), -3)
        with self.assertRaises(ValueError):
            tt1.implied_team_totals(140, None)
        self.assertTrue(tt1.skew_correction(0.0, 0) == 0.0)
        self.assertTrue(tt1.skew_correction(300.0, 300) == 0.5)


if __name__ == "__main__":
    unittest.main()
