"""Shared alternate-line pricing (models/common/alt_line_pricing.py). Synthetic odds only."""
import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "cfb"))
sys.path.insert(0, os.path.join(HERE, "..", "cbb"))
import alt_line_pricing as ALP  # noqa: E402
import sportsedge_cfb_model as M  # noqa: E402  frozen CFB pricer, for consistency checks

MUS = (-31.0, -14.2, -3.0, 0.0, 2.7, 6.5, 17.3, 44.0)


class Probabilities(unittest.TestCase):
    def test_half_point_lines_match_the_frozen_pricer_exactly(self):
        for mu in MUS:
            for line in (-20.5, -3.5, -0.5, 0.5, 6.5, 41.5, 55.5):
                win, push, loss = ALP.line_probs(mu, M.SD_TOTAL, line)
                self.assertEqual(push, 0.0)
                self.assertAlmostEqual(win, M.pgt(mu, line, M.SD_TOTAL), places=12)
                self.assertAlmostEqual(win + loss, 1.0, places=12)
                # spread: the home line L covers when margin > -L, the frozen main spread formula
                a, _, _ = ALP._side_a_prob("spread", line, mu, M.SD_MARGIN)
                self.assertAlmostEqual(a, M.pgt(mu, -line, M.SD_MARGIN), places=12)

    def test_whole_point_lines_split_out_a_push_that_sums_to_one(self):
        for mu in MUS:
            for line in (-7.0, -3.0, 0.0, 3.0, 7.0, 49.0):
                win, push, loss = ALP.line_probs(mu, M.SD_MARGIN, line)
                self.assertGreater(push, 0.0)
                self.assertAlmostEqual(win + push + loss, 1.0, places=12)
                # a win at the whole number needs the next whole point: same as the next half point up
                self.assertAlmostEqual(win, ALP.line_probs(mu, M.SD_MARGIN, line + 0.5)[0], places=12)
                self.assertAlmostEqual(loss, ALP.line_probs(mu, M.SD_MARGIN, line - 0.5)[2], places=12)
                # the frozen continuous price sits inside the win .. win+push band
                p = M.pgt(mu, line, M.SD_MARGIN)
                self.assertLessEqual(win - 1e-12, p)
                self.assertLessEqual(p, win + push + 1e-12)

    def test_same_math_as_the_cbb_native_score_model(self):
        try:
            import cbbd_native_score_model as NM
        except Exception as e:  # pragma: no cover - CBB lane module unavailable
            self.skipTest(f"CBB native score model not importable: {e}")
        for mu in MUS:
            for line in (-10.0, -9.5, 0.0, 0.5, 140.0, 140.5):
                ours = ALP.line_probs(mu, 11.0, line)
                theirs = NM._line_probs(mu, 11.0, line)
                for x, y in zip(ours, theirs):
                    self.assertAlmostEqual(x, y, places=12)
            self.assertAlmostEqual(ALP.ev_per_unit(0.47, 0.06, -110), NM.ev_per_unit(0.47, 0.06, -110), places=12)

    def test_alt_spreads_bracket_the_frozen_moneyline(self):
        for mu in MUS:
            p_ml = M.pgt(mu, 0, M.SD_MARGIN)
            minus = ALP._side_a_prob("spread", -0.5, mu, M.SD_MARGIN)[0]
            plus = ALP._side_a_prob("spread", 0.5, mu, M.SD_MARGIN)[0]
            self.assertLessEqual(minus, p_ml)
            self.assertLessEqual(p_ml, plus)

    def test_model_ladders_are_monotone(self):
        lines = [x / 2 for x in range(-120, 121)]
        for mu in MUS:
            sp = ALP.ladder_side_probs("spread", lines, mu, M.SD_MARGIN)
            self.assertTrue(all(b >= a - 1e-12 for a, b in zip(sp, sp[1:])))
            tl = ALP.ladder_side_probs("total", [x + 60 for x in lines], mu + 50, M.SD_TOTAL)
            self.assertTrue(all(b <= a + 1e-12 for a, b in zip(tl, tl[1:])))

    def test_extreme_lines_stay_finite_and_ordered(self):
        for mu in (-70.0, 0.0, 70.0):
            for line in (-70.5, -70.0, 70.0, 70.5):
                q = ALP.price_rung("spread", line, 5000, -20000, mu, M.SD_MARGIN, M.P_BLEND_MODEL)
                for side in ("a", "b"):
                    for k in ("win", "loss", "blend", "ev_raw", "ev_blend"):
                        self.assertTrue(math.isfinite(q[side][k]), (mu, line, side, k))
                    self.assertGreaterEqual(q[side]["win"], 0.0)
                    self.assertLessEqual(q[side]["win"], 1.0)
                self.assertAlmostEqual(q["a"]["win"] + q["push"] + q["b"]["win"], 1.0, places=12)
        self.assertLess(ALP.line_probs(0.0, M.SD_TOTAL, 90.5)[0], 1e-9)
        for bad in (float("nan"), float("inf"), 3.25):
            with self.assertRaises(ALP.AltLineError):
                ALP.line_probs(0.0, 10.0, bad)
        with self.assertRaises(ALP.AltLineError):
            ALP.line_probs(0.0, 0.0, 3.5)

    def test_long_odds_tails_match_simulated_scores(self):
        """Self-consistency at the tails: the closed form agrees with whole-point scores drawn from
        the same distribution. This checks the math, not real-world calibration (no alt-line
        results history exists yet)."""
        rng = random.Random(20261217)
        mu, sd, n = 6.5, M.SD_MARGIN, 200000
        draws = [round(rng.gauss(mu, sd)) for _ in range(n)]
        for line in (-30.5, -21.0, 14.0, 24.5, 35.5):
            win, push, _ = ALP.line_probs(mu, sd, -line)
            emp_win = sum(1 for x in draws if x + line > 0) / n
            emp_push = sum(1 for x in draws if x + line == 0) / n
            tol = 4 * math.sqrt(max(win * (1 - win), 1e-6) / n)
            self.assertLess(abs(emp_win - win), tol, line)
            self.assertLess(abs(emp_push - push), 4 * math.sqrt(max(push, 1e-6) / n) + 1e-4, line)


class EV(unittest.TestCase):
    def test_push_refunds_the_stake(self):
        self.assertAlmostEqual(ALP.ev_per_unit(0.45, 0.10, 100), 0.45 - 0.45)
        self.assertAlmostEqual(ALP.ev_per_unit(0.5, 0.0, -110), 0.5 * (100 / 110) - 0.5)

    def test_no_push_blend_matches_the_frozen_card_formula(self):
        p_win, p_mkt, odds = 0.58, 0.52, -115
        pb = ALP.blend(p_win, p_mkt, M.P_BLEND_MODEL, 0.0)
        self.assertAlmostEqual(pb, M.P_BLEND_MODEL * p_win + (1 - M.P_BLEND_MODEL) * p_mkt, places=12)
        self.assertAlmostEqual(ALP.ev_per_unit(pb, 0.0, odds), pb * M.dec(odds) - 1, places=12)

    def test_prices_are_kept_exactly(self):
        q = ALP.price_rung("total", 47.5, "+250", "\u2212330", 50.0, 15.0, 0.3)
        self.assertEqual(q["price"], (250, -330))
        for bad in (99, -99, 250.5, True, None, "10a", 100001):
            with self.assertRaises(ALP.AltLineError):
                ALP.american(bad)


class Ladder(unittest.TestCase):
    MAIN = (-3.5, -110, -110)

    def test_clean_ladder_passes_and_is_sorted(self):
        rungs = [(-7.5, 150, -180), (-10.5, 230, -290), (0.5, -165, 140), (3.5, -210, 175)]
        kept, refused = ALP.check_ladder("spread", rungs, self.MAIN)
        self.assertEqual(refused, [])
        self.assertEqual([k[0] for k in kept], [-10.5, -7.5, 0.5, 3.5])
        self.assertEqual(kept[0], (-10.5, 230, -290))

    def test_duplicates(self):
        rungs = [(-7.5, 150, -180), (-7.5, 150, -180), (-10.5, 230, -290), (-10.5, 240, -300), (-3.5, -105, -115)]
        kept, refused = ALP.check_ladder("spread", rungs, self.MAIN)
        self.assertEqual([k[0] for k in kept], [-7.5])
        why = dict(refused)
        self.assertTrue(why[-10.5].startswith("ALT_CONFLICTING_DUPLICATE"))
        self.assertTrue(why[-3.5].startswith("ALT_DUPLICATES_MAIN"))

    def test_mis_oriented_rung_is_refused(self):
        # -10.5 with home/away prices swapped reads as the home side being likelier at a harder line
        rungs = [(-7.5, 150, -180), (-10.5, -290, 230), (3.5, -210, 175)]
        kept, refused = ALP.check_ladder("spread", rungs, self.MAIN)
        self.assertNotIn(-10.5, [k[0] for k in kept])
        self.assertTrue(dict(refused)[-10.5].startswith("ALT_LADDER_NOT_MONOTONE"))

    def test_totals_ladder_runs_the_other_way(self):
        main = (51.5, -110, -110)
        ok = [(44.5, -220, 180), (58.5, 190, -235)]
        self.assertEqual(ALP.check_ladder("total", ok, main)[1], [])
        flipped = [(44.5, 180, -220), (58.5, 190, -235)]
        _, refused = ALP.check_ladder("total", flipped, main)
        self.assertIn(44.5, dict(refused))

    def test_bad_quotes_are_refused_not_raised(self):
        rungs = [(-7.5, 150, None), ("x", 150, -180), (-7.25, 150, -180), (-10.5, 230, -290)]
        kept, refused = ALP.check_ladder("spread", rungs, self.MAIN)
        self.assertEqual([k[0] for k in kept], [-10.5])
        self.assertEqual(len(refused), 3)
        self.assertTrue(all(r[1].startswith("ALT_BAD_QUOTE") for r in refused))


if __name__ == "__main__":
    unittest.main()
