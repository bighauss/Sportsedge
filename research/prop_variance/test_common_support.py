"""Methods must be compared on the SAME holdout rows (selection-bias control).

Before: bin-based methods silently dropped (f, line) pairs whose forecast bin had < 200 train
rows, while normal-based methods scored every pair, so ECE/log loss were not like-for-like.
"""
import os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_nfl_prop_variance as V


def synth():
    random.seed(3)
    # train: dense 25-50 bin only; holdout also has forecasts in the sparse 100-200 bin
    train = [(f, random.gammavariate(2.0, f / 2.0)) for f in [random.uniform(26, 49) for _ in range(3000)]]
    test = [(f, random.gammavariate(2.0, f / 2.0)) for f in
            [random.uniform(26, 49) for _ in range(300)] + [random.uniform(110, 190) for _ in range(100)]]
    return train, test


class CommonSupport(unittest.TestCase):
    def test_bin_methods_drop_rows_normal_does_not(self):
        train, test = synth()
        bins = V.ratio_bins(train)
        self.assertNotEqual(V.evaluate(test, sd_fn=lambda f: 0.5 * f)["n"], V.evaluate(test, bins=bins)["n"])

    def test_common_support_scores_all_methods_on_identical_rows(self):
        train, test = synth()
        bins, gb = V.ratio_bins(train), V.gamma_bins(train)
        sup = V.make_support(lambda f, l: V.p_over_ratio(bins, f, l), lambda f, l: V.p_over_gamma(gb, f, l))
        blk = V.common_support_block(test, {"fixed_frac": {"sd_fn": lambda f: 0.5 * f},
                                            "empirical_ratio": {"bins": bins}, "gamma_ratio": {"gbins": gb}}, sup)
        self.assertEqual({m["n"] for m in blk["methods"].values()}, {blk["n"]})
        self.assertEqual(blk["n"], 300 * len(V.DELTAS))
        self.assertEqual(blk["rows_outside_support"], 100 * len(V.DELTAS))
        self.assertEqual(blk["rows_total"], blk["n"] + blk["rows_outside_support"])

    def test_support_restricted_fixed_frac_equals_manual_subset(self):
        train, test = synth()
        bins = V.ratio_bins(train)
        sup = V.make_support(lambda f, l: V.p_over_ratio(bins, f, l))
        inside = [(f, y) for f, y in test if f < 50]
        self.assertEqual(V.evaluate(test, sd_fn=lambda f: 0.5 * f, support=sup),
                         V.evaluate(inside, sd_fn=lambda f: 0.5 * f))

    def test_mismatched_support_fails_closed(self):
        train, test = synth()
        bins = V.ratio_bins(train)
        with self.assertRaises(RuntimeError):
            # a support that admits rows the ratio method cannot price must not pass silently
            V.common_support_block(test, {"fixed_frac": {"sd_fn": lambda f: 0.5 * f},
                                          "empirical_ratio": {"bins": bins}}, lambda f, l: True)


if __name__ == "__main__":
    unittest.main()
