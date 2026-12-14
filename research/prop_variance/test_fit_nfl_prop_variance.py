"""Synthetic checks: strict prior-only forecasts, role eligibility, duplicate refusal."""
import csv, gzip, io, math, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_nfl_prop_variance as V

COLS = ["player_id", "season", "week", "season_type", "passing_yards", "attempts",
        "rushing_yards", "carries", "receiving_yards", "targets", "receptions"]


def write(rows):
    d = tempfile.mkdtemp(); p = os.path.join(d, "x.csv.gz")
    with gzip.open(p, "wt", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        for r in rows:
            w.writerow({**{c: 0 for c in COLS}, **r})
    return p


def wr(week, yds, tgt=6, pid="P1", season=2020, st="REG"):
    return {"player_id": pid, "season": season, "week": week, "season_type": st,
            "receiving_yards": yds, "targets": tgt, "receptions": 3}


class T(unittest.TestCase):
    def rec(self, rows):
        return [(f, y) for s, st, f, y in V.forecasts(V.load([write(rows)])) if st == "rec_yds"]

    def test_forecast_uses_only_prior_games(self):
        out = self.rec([wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 999)])
        self.assertEqual(len(out), 1)
        f, y = out[0]
        ew = 40; ew = .35 * 60 + .65 * ew; ew = .35 * 50 + .65 * ew
        self.assertAlmostEqual(f, ew); self.assertEqual(y, 999)

    def test_future_rows_do_not_change_past_forecast(self):
        a = self.rec([wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 70)])
        b = self.rec([wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 70), wr(5, 500), wr(6, 0)])
        self.assertEqual(a[0], b[0])

    def test_input_order_irrelevant(self):
        rows = [wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 70), wr(5, 20)]
        self.assertEqual(self.rec(rows), self.rec(list(reversed(rows))))

    def test_role_collapse_is_scored_and_updates_next_forecast(self):
        out = self.rec([wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 5, tgt=1), wr(5, 70)])
        self.assertEqual([y for _, y in out], [5, 70])
        self.assertAlmostEqual(out[1][0], .35 * 5 + .65 * out[0][0])

    def test_current_opportunities_cannot_change_admission(self):
        history = [wr(1, 40), wr(2, 60), wr(3, 50)]
        low = self.rec(history + [wr(4, 0, tgt=0)])
        high = self.rec(history + [wr(4, 90, tgt=12)])
        self.assertEqual(len(low), 1)
        self.assertEqual(low[0][0], high[0][0])
        self.assertEqual(low[0][1], 0)

    def test_prior_low_usage_blocks_even_a_high_usage_game(self):
        history = [wr(1, 5, tgt=1), wr(2, 5, tgt=1), wr(3, 5, tgt=1)]
        self.assertEqual(self.rec(history + [wr(4, 90, tgt=12)]), [])

    def test_duplicate_player_week_refused(self):
        self.assertEqual(self.rec([wr(1, 40), wr(1, 41), wr(2, 60), wr(3, 50), wr(4, 70)]), [])

    def test_preseason_excluded(self):
        self.assertEqual(self.rec([wr(1, 40, st="PRE"), wr(2, 60), wr(3, 50), wr(4, 70)]), [])

    def test_power_fit_recovers_known_scale(self):
        import random; random.seed(1)
        train = [(f, random.gauss(f, 0.5 * f)) for f in [random.uniform(20, 80) for _ in range(20000)]]
        a, b = V.fit_power(train)
        self.assertAlmostEqual(b, 1.0, delta=0.05)
        self.assertAlmostEqual(a * 50 ** b, 25, delta=2.5)

    def test_gamma_upper_tail_matches_closed_forms(self):
        # k=1 is exponential: Q(1,x)=e^-x; k=2: Q=(1+x)e^-x
        for x in (0.1, 0.9, 2.5, 7.0):
            self.assertAlmostEqual(V.gammainc_upper_reg(1, x), math.exp(-x), places=10)
            self.assertAlmostEqual(V.gammainc_upper_reg(2, x), (1 + x) * math.exp(-x), places=10)

    def test_gamma_is_right_skewed_vs_normal(self):
        # same mean/sd: gamma median < mean so P(Y > mean) < 0.5 (normal gives 0.5)
        p = V.p_over_gamma((1.0, 0.7, 1.0), 45.0, 45.0)
        self.assertLess(p, 0.5); self.assertGreater(p, 0.35)

    def test_gamma_fit_uses_train_only_and_recovers_shape(self):
        import random; random.seed(2)
        tr = []
        for _ in range(20000):
            f = random.uniform(20, 80); mu = 0.9 * f; sd = 0.6 * mu
            tr.append((f, random.gammavariate((mu / sd) ** 2, sd * sd / mu)))
        m, a, b = V.fit_gamma(tr)
        self.assertAlmostEqual(m, 0.9, delta=0.02)
        self.assertAlmostEqual(a * 45 ** b, 0.6 * 45, delta=3.5)


class CommonSupport(unittest.TestCase):
    def test_common_support_preserves_outcomes_and_half_open_bins(self):
        rows = [(4., 0.), (10., 20.), (24., 0.), (25., 30.), (50., 1.)]
        bins = {(10, 25): [0., 1.], (50, 100): [0., 1.]}
        self.assertEqual(V.common_ratio_support(rows, bins), [rows[1], rows[2], rows[4]])

    def test_empty_support_is_explicit(self):
        self.assertEqual(V.common_ratio_support([(40., 0.)], {}), [])

    def test_all_distributions_score_identical_number_of_proxy_lines(self):
        bins = {(10, 25): [0., .5, 1., 2.]}
        shared = V.common_ratio_support([(12., 0.), (18., 20.), (40., 30.)], bins)
        self.assertEqual(V.evaluate(shared, lambda f: .5 * f)["n"],
                         V.evaluate(shared, bins=bins)["n"])


class WeekBootstrap(unittest.TestCase):
    def test_seeded_cluster_intervals_and_common_support(self):
        rows = [(2023, 1, 20., 0.), (2023, 1, 21., 0.),
                (2023, 2, 22., 0.), (2023, 3, 50., 50.)]
        bins = {(10, 25): [0.] * 100}
        first = V.paired_week_bootstrap(rows, bins, .5, draws=200, seed=7)
        second = V.paired_week_bootstrap(rows, bins, .5, draws=200, seed=7)
        self.assertEqual(first, second)
        self.assertEqual(first["clusters"], 2)
        self.assertEqual(first["n"], 15)
        self.assertIsNone(first["brier"]["ci95"])
        self.assertIsNone(first["logloss"]["ci95"])
        for n in (3, 4, 5):
            expanded = rows + [(2023, w, 20., 0.) for w in range(4, 4 + n - 2)]
            result = V.paired_week_bootstrap(expanded, bins, .5, draws=200, seed=7)
            self.assertEqual(result["blocks"], n)
            self.assertEqual((result["seed"], result["block_unit"]), (7, "SEASON_WEEK"))
            if n < 5:
                self.assertIsNone(result["brier"]["ci95"])
            else:
                self.assertLess(result["brier"]["ci95"][1], 0)
                self.assertLess(result["logloss"]["ci95"][1], 0)

    def test_single_week_cannot_claim_confidence(self):
        result = V.paired_week_bootstrap([(2023, 1, 20., 0.)],
                                         {(10, 25): [0., 1.]}, .5)
        self.assertEqual(result["state"], "INSUFFICIENT_BLOCKS")
        self.assertIsNone(result["brier"]["ci95"])

    def test_overlapping_training_and_holdout_rejected_before_io(self):
        with self.assertRaises(SystemExit):
            V.main(["unused", "--train", "2020-2023", "--holdout", "2023-2025"])


class ReviewDiagnostics(unittest.TestCase):
    def test_power_comparison_matches_equivalent_fixed_scale(self):
        rows = [(2023, 1, 20., 0.), (2023, 2, 21., 25.), (2023, 3, 50., 0.)]
        bins = {(10, 25): [0., .5, 1., 2.]}
        fixed = V.paired_week_bootstrap(rows, bins, .5, draws=50)
        power = V.paired_week_bootstrap(rows, bins, .9, draws=50, power=(.5, 1.))
        self.assertEqual(power["direction"], "EMPIRICAL_MINUS_POWER_NORMAL")
        self.assertEqual(fixed["n"], power["n"])
        self.assertEqual(fixed["brier"], power["brier"])
        self.assertEqual(fixed["logloss"], power["logloss"])

    def test_unpinned_input_not_claimed_verified(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "unexpected.csv")
            with open(path, "wb") as stream:
                stream.write(b"test")
            result = V.replay_provenance([path])
            self.assertEqual(result["input_hash_verification"], "NOT_VERIFIED")
            self.assertEqual(len(result["input_sha256"]["unexpected.csv"]), 64)


if __name__ == "__main__":
    unittest.main()
