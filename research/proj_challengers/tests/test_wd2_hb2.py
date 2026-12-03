import unittest
import numpy as np
from research.proj_challengers.wd2 import hb2
from research.proj_challengers.mlb_batter_outs import hb1


class HB2Tests(unittest.TestCase):
    R = {"1B": .15, "2B": .045, "3B": .004, "HR": .03, "O": .771}

    def test_matches_hb1_when_no_split(self):
        pa = {3: 1, 4: 5, 5: 3}
        w = np.zeros((1, hb2.NPA + 1)); [w.__setitem__((0, n), v / 9) for n, v in pa.items()]
        v = hb2.vec(self.R)[None]
        H, T = hb2.ladder_pmfs(w, np.ones((1, hb2.NPA), bool), v, v)
        h1, t1 = hb1.hits_pmf(pa, self.R), hb1.tb_pmf(pa, self.R)
        for x in (0.5, 1.5):
            self.assertAlmostEqual(float(hb2.p_over(H, x)[0]), sum(p for k, p in enumerate(h1) if k > x), 12)
        for x in (0.5, 1.5, 2.5, 3.5):
            self.assertAlmostEqual(float(hb2.p_over(T, x)[0]), sum(p for k, p in enumerate(t1) if k > x), 12)

    def test_split_uses_bullpen_late(self):
        m = hb2.faces_starter(np.array([1, 9]), np.array([24.0, 24.0]))
        self.assertEqual(m[0].tolist(), [True, True, True, False, False, False, False])
        self.assertEqual(m[1].tolist(), [True, True, False, False, False, False, False])

    def test_platoon_and_park_shrink(self):
        self.assertAlmostEqual(hb2.platoon_mult(0, 0, 0, 0, 0.95), 0.95)
        self.assertAlmostEqual(hb2.platoon_mult(0, 0, 50, 200, 1.05), 1.05)
        L = self.R
        f = hb2.park_factors({}, 0, L)
        self.assertTrue(np.allclose(f, 1))

    def test_fatigue_clip(self):
        self.assertEqual(float(hb2.fatigue_mult(0.04, 10)), 1.15)
        self.assertEqual(float(hb2.fatigue_mult(0.0, 3)), 1.0)


if __name__ == "__main__":
    unittest.main()
