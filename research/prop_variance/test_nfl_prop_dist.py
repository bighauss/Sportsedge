import json, os, random, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_nfl_prop_variance as F
import nfl_prop_dist as D


def _synthetic(seed=3, n=4000):
    rng = random.Random(seed)
    return [(f, rng.gammavariate(2.0, f / 2.0)) for f in (rng.uniform(30, 90) for _ in range(n))]


class PropDist(unittest.TestCase):
    def setUp(self):
        self.train = _synthetic()
        self.p = D.build({"rec_yds": self.train}, range(2018, 2023))
        fd, self.path = tempfile.mkstemp(suffix=".json"); os.close(fd)
        json.dump(self.p, open(self.path, "w"))

    def tearDown(self):
        os.remove(self.path)

    def test_matches_full_empirical_and_is_skewed(self):
        params = D.load(self.path); bins = F.ratio_bins(self.train)
        for f in (35.0, 60.0, 80.0):
            for line in (0.75 * f, f, 1.25 * f):
                self.assertAlmostEqual(D.p_over(params, "rec_yds", f, line), F.p_over_ratio(bins, f, line), delta=0.01)
        self.assertLess(D.p_over(params, "rec_yds", 60.0, 60.0), 0.45)  # right skew: P(over mean) < .5

    def test_monotone_and_bounded(self):
        params = D.load(self.path)
        ps = [D.p_over(params, "rec_yds", 60.0, x / 2) for x in range(0, 600)]
        self.assertTrue(all(a >= b for a, b in zip(ps, ps[1:])))
        self.assertLess(ps[-1], 0.005); self.assertEqual(D.p_over(params, "rec_yds", 60.0, 1e4), 0.0); self.assertTrue(0.99 <= ps[0] <= 1.0)

    def test_fails_closed(self):
        params = D.load(self.path)
        with self.assertRaises(D.DistError): D.p_over(params, "pass_tds", 60.0, 50.5)
        with self.assertRaises(D.DistError): D.p_over(params, "rec_yds", 500.0, 50.5)
        with self.assertRaises(D.DistError): D.p_over(params, "rec_yds", 0.0, 50.5)

    def test_tamper_and_sport_guard(self):
        bad = json.load(open(self.path)); bad["stats"]["rec_yds"][0]["q"][100] += 0.1
        json.dump(bad, open(self.path, "w"))
        with self.assertRaises(D.DistError): D.load(self.path)
        cfb = dict(self.p); cfb.pop("sha256"); cfb["sport"] = "CFB"
        json.dump(dict(cfb, sha256=D._digest(cfb)), open(self.path, "w"))
        with self.assertRaises(D.DistError): D.load(self.path)

    def test_no_market_inputs_and_deterministic(self):
        self.assertEqual(self.p["market_inputs"], "NONE")
        self.assertEqual(D.build({"rec_yds": self.train}, range(2018, 2023))["sha256"], self.p["sha256"])


if __name__ == "__main__":
    unittest.main()
