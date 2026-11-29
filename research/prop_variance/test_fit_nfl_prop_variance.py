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

    def test_ineligible_role_games_do_not_update_or_score(self):
        out = self.rec([wr(1, 40), wr(2, 60), wr(3, 50), wr(4, 5, tgt=1), wr(5, 70)])
        self.assertEqual([y for _, y in out], [70])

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

    def test_gammainc_matches_known_values(self):
        self.assertAlmostEqual(V.gammainc_upper(1.0, 2.0), math.exp(-2.0), places=9)
        # k=2: Q = e^-x (1+x)
        for x in (0.3, 1.5, 4.0, 9.0):
            self.assertAlmostEqual(V.gammainc_upper(2.0, x), math.exp(-x) * (1 + x), places=9)

    def test_gamma_bins_recover_skewed_shape_and_overs_below_half(self):
        import random; random.seed(2)
        # true ratio ~ Gamma(k=2, theta=0.5): mean 1, right-skewed, median < mean
        train = [(f, f * random.gammavariate(2.0, 0.5)) for f in [random.uniform(30, 45) for _ in range(20000)]]
        g = V.gamma_bins(train)
        k, th = g[(25, 50)]
        self.assertAlmostEqual(k, 2.0, delta=0.1); self.assertAlmostEqual(k * th, 1.0, delta=0.02)
        # at line == forecast, a symmetric normal says 0.5; the skewed fit must say < 0.5
        p = V.p_over_gamma(g, 40.0, 40.0)
        self.assertAlmostEqual(p, V.gammainc_upper(k, 1 / th), places=12)
        self.assertLess(p, 0.45)
        self.assertGreater(p, 0.35)

    def test_gamma_fit_is_train_only(self):
        tr = [(40.0, 40.0 * x) for x in (0.5, 1.0, 1.5) * 100]
        self.assertEqual(V.gamma_bins(tr), V.gamma_bins(list(tr)))
        self.assertNotIn((50, 100), V.gamma_bins(tr))

    def test_negbin_sf_matches_closed_forms(self):
        # r=1 is geometric: P(Y > n) = (1-p)^(n+1), p = 1/(1+mu)
        for mu, n in ((4.0, 3.5), (2.0, 0.5), (6.0, 8.5)):
            self.assertAlmostEqual(V.negbin_sf(mu, 1.0, n), (mu / (1 + mu)) ** (int(n) + 1), places=10)
        # huge r -> Poisson
        po = 1 - sum(math.exp(-4) * 4 ** k / math.factorial(k) for k in range(5))
        self.assertAlmostEqual(V.negbin_sf(4.0, 1e7, 4.5), po, places=5)

    def test_negbin_bins_recover_dispersion_train_only(self):
        import random; random.seed(3)
        def nb(mu, r):  # gamma-Poisson mixture
            lam = random.gammavariate(r, mu / r); k, t = 0, random.expovariate(1)
            while t < lam:
                k += 1; t += random.expovariate(1)
            return k
        train = [(f, nb(f, 4.0)) for f in [random.uniform(3, 6) for _ in range(20000)]]
        g = V.negbin_bins(train, edges=(0, 10, 1e9))
        m, r = g[(0, 10)]
        self.assertAlmostEqual(m, 1.0, delta=0.03); self.assertAlmostEqual(r, 4.0, delta=0.6)
        self.assertIsNone(V.p_over_negbin(g, 50.0, 49.5))
        self.assertEqual(V.negbin_bins(list(train), edges=(0, 10, 1e9)), g)


if __name__ == "__main__":
    unittest.main()
