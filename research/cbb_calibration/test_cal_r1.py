"""CAL-R1 scoring layer (preregistered in PREREG_CBB_CALIBRATION_REPAIR.md). PAPER / 0u.

Synthetic unit fixtures only: they test the arithmetic and the verdict rules, never claim an edge.
"""
import json, math, os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cal_r1 as C  # noqa: E402

lg = lambda p: math.log(p / (1 - p))
ex = lambda x: 1 / (1 + math.exp(-x))


class Shrink(unittest.TestCase):
    def test_endpoints_midpoint_and_push(self):
        w, pu, l = C.shrink(0.6, 0.1, 0.5, k=1.0)
        self.assertAlmostEqual(w, 0.6); self.assertAlmostEqual(pu, 0.1); self.assertAlmostEqual(l, 0.3)
        w, pu, l = C.shrink(0.6, 0.1, 0.5, k=0.0)
        self.assertAlmostEqual(w / (w + l), 0.5); self.assertAlmostEqual(pu, 0.1)
        w, _, l = C.shrink(0.8, 0.0, 0.5)
        self.assertAlmostEqual(lg(w), 0.5 * lg(0.8)); self.assertAlmostEqual(w + l, 1.0)

    def test_fixed_constants(self):
        self.assertEqual((C.K, C.SENSITIVITY_K, C.SEED, C.N_GAMES), (0.5, (0.3, 0.7), 20261212, 150))

    def test_refuses_degenerate(self):
        for args in ((0.0, 0.0, 0.5), (0.5, 0.0, 1.0), (0.6, 0.5, 0.5)):
            with self.assertRaises(ValueError):
                C.shrink(*args)


EV = dict(game_id=7, market="spread", line=-3.5, side="home", price=-110, captured_utc="2026-12-13T15:00:00Z",
          book="DraftKings", model_prob=0.61, push=0.02, market_novig=0.5)


class Ledger(unittest.TestCase):
    def test_public_row_has_no_price_information(self):
        priv = C.private_row(EV, "a" * 64)
        pub = C.public_row(priv)
        for k in ("price", "p_dk", "p_rep", "p_rep_k03", "p_rep_k07"):
            self.assertNotIn(k, pub)
        self.assertEqual(pub["private_row_sha256"], C.sha_canonical(priv))
        self.assertEqual(pub["capture_sha256"], "a" * 64)
        self.assertEqual((pub["game_id"], pub["market"], pub["side"], pub["line"]), (7, "spread", "home", -3.5))

    def test_private_row_values(self):
        priv = C.private_row(EV, "a" * 64)
        self.assertAlmostEqual(priv["p_rep"], C.shrink(0.61, 0.02, 0.5)[0])
        self.assertEqual(priv["family"], "spread")

    def test_alt_and_unknown_markets_refused(self):
        for m in ("alt_spread", "alt_total", "1h_spread"):
            with self.assertRaises(ValueError):
                C.private_row(dict(EV, market=m), "a" * 64)


def synthetic(n_games, over=2.0, seed=1):
    """Outcomes drawn from the market probability; the 'model' is overconfident (log-odds x over)."""
    rnd, rows = random.Random(seed), []
    for g in range(n_games):
        for fam in ("moneyline", "spread", "total", "team_total_home"):
            p_dk = rnd.uniform(0.25, 0.75)
            pm = ex(over * lg(p_dk) + rnd.gauss(0, 0.3))
            priv = C.private_row(dict(EV, game_id=g, market=fam, model_prob=pm, push=0.0, market_novig=p_dk), "a" * 64)
            priv["outcome"] = "win" if rnd.random() < p_dk else "loss"
            rows.append(priv)
    return rows


class Reads(unittest.TestCase):
    def test_overconfident_model_repair_validates_edge_does_not(self):
        r = C.reads(synthetic(150), n_boot=300)
        self.assertEqual(r["A"]["verdict"], "VALIDATED")
        self.assertNotEqual(r["C"]["verdict"], "VALIDATED")
        self.assertEqual(r["games"], 150)

    def test_below_floor_inconclusive(self):
        r = C.reads(synthetic(20), n_boot=100)
        self.assertEqual({r[x]["verdict"] for x in "ABC"}, {"INCONCLUSIVE"})

    def test_pushes_excluded_and_counted(self):
        rows = synthetic(40)
        rows[0]["outcome"] = "push"
        r = C.reads(rows, n_boot=100)
        self.assertEqual(r["push_rows_excluded"], 1)

    def test_deterministic(self):
        a, b = C.reads(synthetic(60), n_boot=200), C.reads(synthetic(60), n_boot=200)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
