"""Synthetic mechanics tests ONLY. Passing proves code behavior, not any NFL edge."""
import unittest
import numpy as np
import pandas as pd
from dvp_r1 import baseline, dvp_table, apply_dvp, split_predict, evaluate


def sim(effect, seed, seasons=3, teams=16, per=4):
    r = np.random.default_rng(seed)
    de = r.normal(0, effect, teams)
    skill = r.lognormal(3.4, 0.35, (teams, per))
    rows = []
    for s in range(seasons):
        for w in range(1, 18):
            perm = r.permutation(teams)
            for t in range(teams):
                o = perm[t]
                for p in range(per):
                    mu = skill[t, p] * max(0.2, 1 + de[o])
                    rows.append((s, w, t * 10 + p, "WR", o, max(0.0, r.normal(mu, 0.5 * mu))))
    return pd.DataFrame(rows, columns=["season", "week", "player_id", "pos", "defteam", "yds"])


def one(weeks, vals, col="yds"):
    return pd.DataFrame({"player_id": 1, "season": 1, "week": weeks, col: vals, "pos": "WR", "defteam": 0})


class T(unittest.TestCase):
    def test_no_future_leak(self):
        d = baseline(sim(0.1, 1), "yds")
        t1 = dvp_table(d, "yds", 1, 5)
        d2 = d.copy()
        m = (d2.season > 1) | ((d2.season == 1) & (d2.week >= 5))
        d2.loc[m, "yds"] = 1e6
        pd.testing.assert_series_equal(t1, dvp_table(d2, "yds", 1, 5))

    def test_multiplier_bounds(self):
        a = apply_dvp(baseline(sim(0.5, 2), "yds"), "yds", k=1.0, lam=5.0)
        self.assertTrue(a.mult_yds.between(0.75, 1.25).all())

    def test_signal_helps_null_costs_little(self):
        def rm(eff):
            a = apply_dvp(baseline(sim(eff, 3), "yds"), "yds")
            a = a[(a.season >= 2) & a.base_yds.notna()]
            return (np.sqrt(np.mean((a.yds - a.base_yds) ** 2)), np.sqrt(np.mean((a.yds - a.pred_yds) ** 2)))
        b, p = rm(0.15)
        self.assertLess(p, b)
        b0, p0 = rm(0.0)
        self.assertLess(p0 - b0, 0.25)

    def test_duplicate_keys_rejected(self):
        with self.assertRaises(ValueError):
            baseline(one([1, 2, 3, 4, 4], [10, 10, 10, 1000, 20]), "yds")

    def test_same_week_never_used(self):
        d = baseline(one([1, 2, 3, 4], [10, 10, 10, 1000]), "yds")
        self.assertAlmostEqual(d.base_yds.iloc[3], 10.0)

    def test_sort_order_independent(self):
        a = one([1, 2, 3, 4, 5], [10, 12, 9, 40, 11])
        b = a.sample(frac=1, random_state=0)
        x = baseline(a, "yds").set_index("week").base_yds
        y = baseline(b, "yds").set_index("week").base_yds
        pd.testing.assert_series_equal(x.sort_index(), y.sort_index())

    def test_zero_opportunity_does_not_poison(self):
        d = one([1, 2, 3, 4, 5, 6, 7], [3, 0, 4, 5, 4, 6, 5], col="tgt")
        d["yds"] = d.tgt * 10.0
        o = split_predict(d, "tgt", "yds").sort_values("week")
        self.assertTrue(np.isfinite(o.pred_split.iloc[4:]).all())
        self.assertTrue(np.isfinite(o.base_tgt.iloc[3:]).all())

    def test_nan_history_skipped(self):
        d = baseline(one([1, 2, 3, 4, 5], [10, np.nan, 10, 10, 10]), "yds")
        self.assertTrue(np.isfinite(d.base_yds.iloc[4]))

    def test_common_support_identical_rows(self):
        r = np.random.default_rng(0)
        df = sim(0.1, 4)
        df["tgt"] = r.poisson(6, len(df))
        df["yds"] = df.tgt * r.normal(9, 3, len(df)).clip(0)
        o = evaluate(split_predict(df, "tgt", "yds"), "yds", reps=200)
        self.assertGreater(o["n_rows"], 100)
        self.assertEqual(set(["pred_plain", "pred_usage_only", "pred_dvp_single", "pred_split"]) <= set(o), True)


if __name__ == "__main__":
    unittest.main()
