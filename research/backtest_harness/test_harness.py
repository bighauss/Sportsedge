"""Synthetic checks for every harness metric. No real prices; no edge claim."""
import csv, math, os, random, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness as H

COLS = ["event_id", "date", "market", "selection", "line", "model_p", "push_p", "price", "opp_price",
        "outcome", "close_price", "close_opp_price"]


def write(rows):
    d = tempfile.mkdtemp(); p = os.path.join(d, "r.csv")
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLS})
    return p


def synth(n=3000, edge=0.0, seed=3, per_game=2, corr=0.0):
    """Market p true; model = market + edge*signal + noise. Selections in a game share a shock."""
    rng = random.Random(seed); out = []
    for g in range(n // per_game):
        shock = rng.gauss(0, 1)
        for j in range(per_game):
            q = rng.uniform(0.3, 0.7)
            true = min(max(q + edge * rng.choice((-1, 1)), 0.02), 0.98)
            model = min(max(true + rng.gauss(0, 0.03), 0.02), 0.98)
            u = (corr * shock + math.sqrt(1 - corr ** 2) * rng.gauss(0, 1))
            won = 0.5 * (1 + math.erf(u / math.sqrt(2))) < true
            # fair two-sided prices around q with ~4.5% hold
            def am(p):
                p = p * 1.0227
                return int(round(-100 * p / (1 - p))) if p >= 0.5 else int(round(100 * (1 - p) / p))
            out.append({"event_id": f"g{g}", "date": f"d{g // 8}", "market": "spread" if j else "total",
                        "selection": f"s{j}", "line": "1.5", "model_p": round(model, 6), "push_p": 0,
                        "price": am(q), "opp_price": am(1 - q), "outcome": "W" if won else "L"})
    return out


class Metrics(unittest.TestCase):
    def test_novig_and_ev_arithmetic(self):
        self.assertAlmostEqual(H.novig(-110, -110), 0.5)
        r = H.Row(); r.p, r.push, r.price = 0.4, 0.2, 100
        self.assertAlmostEqual(H.ev(r), 0.4 * 1 - 0.4)  # push returns stake

    def test_scores_perfect_and_coinflip(self):
        s = H.score([(1 - 1e-9, 1), (1e-9, 0)])
        self.assertLess(s["brier"], 1e-9)
        c = H.score([(0.5, 1), (0.5, 0)] * 50)
        self.assertAlmostEqual(c["brier"], 0.25); self.assertAlmostEqual(c["logloss"], math.log(2)); self.assertAlmostEqual(c["ece"], 0.0)

    def test_ece_detects_overconfidence(self):
        pairs = [(0.8, 1 if i % 2 else 0) for i in range(1000)]
        self.assertAlmostEqual(H.score(pairs)["ece"], 0.3, places=6)

    def test_market_equal_model_gives_zero_paired_difference(self):
        rows = synth(800)
        for r in rows:
            r["model_p"] = round(H.novig(r["price"], r["opp_price"]), 12)
        out = H.run(H.load(write(rows))[0], reps=200)
        self.assertAlmostEqual(out["paired_logloss_model_minus_market"]["mean"], 0.0, places=6)

    def test_real_edge_is_detected_and_noise_is_not(self):
        noisy = H.run(H.load(write(synth(4000, edge=0.0)))[0], reps=300)
        lo, hi = noisy["paired_logloss_model_minus_market"]["ci95"]
        self.assertGreater(hi, 0)  # pure noise model cannot be significantly better than market

    def test_block_bootstrap_wider_when_selections_correlated(self):
        a = H.block_bootstrap({i: [random.Random(i).gauss(0, 1)] for i in range(400)}, 400)
        b = H.block_bootstrap({i: [random.Random(i).gauss(0, 1)] * 5 for i in range(80)}, 400)
        self.assertGreater(b["ci95"][1] - b["ci95"][0], (a["ci95"][1] - a["ci95"][0]) * 0.9)
        self.assertEqual(b["blocks"], 80)

    def test_roi_and_drawdown(self):
        rows = [dict(event_id=f"e{i}", market="m", selection="a", model_p=.6, price=100, opp_price=-120,
                     outcome=o) for i, o in enumerate("WWLLLW")]
        r = H.roi_dd(H.load(write(rows))[0])
        self.assertEqual(r["n"], 6); self.assertAlmostEqual(r["units"], 0.0); self.assertAlmostEqual(r["max_drawdown_u"], 3.0)

    def test_push_and_void_handling(self):
        rows = [dict(event_id="e1", market="m", selection="a", model_p=.45, push_p=.1, price=-110, opp_price=-110, outcome="P"),
                dict(event_id="e2", market="m", selection="a", model_p=.5, price=-110, opp_price=-110, outcome="V")]
        out = H.run(H.load(write(rows))[0], reps=50)
        self.assertEqual(out["voids"], 1); self.assertIsNone(out["model"])

    def test_clv(self):
        rows = [dict(event_id="e1", market="m", selection="a", model_p=.6, price=110, opp_price=-130,
                     outcome="W", close_price=-120, close_opp_price=100)]
        c = H.clv(H.load(write(rows))[0])
        self.assertEqual(c["n"], 1); self.assertGreater(c["mean_clv_ev"], 0)

    def test_selection_null_withholds_inference_for_heterogeneous_prices(self):
        rows = H.load(write(synth(2000, edge=0.0)))[0]
        for row in rows:
            row.p = row.q
        report = H.selection_null(rows, k=20, reps=100)
        self.assertLess(report["observed_topk_mean_ev"], 0)
        self.assertEqual(report["state"], "WITHHELD_UNVERIFIED_EXCHANGEABILITY")
        for key in ("null_expected_topk_ev", "ev_net_of_selection_bias",
                    "null_topk_roi_mean", "p_value_roi_vs_null"):
            self.assertIsNone(report[key])
        self.assertEqual(H.run(rows, reps=10)["selection_bias_limit"],
                         "WITHHELD_UNVERIFIED_EXCHANGEABILITY")

    def test_mde_grows_with_clustering(self):
        ind = H.mde(H.load(write(synth(2000, per_game=1)))[0], lambda x: x.event)
        clu_rows = synth(2000, per_game=10, corr=0.9)
        clu = H.mde(H.load(write(clu_rows))[0], lambda x: x.event)
        self.assertGreater(clu["design_effect"], ind["design_effect"])
        self.assertGreater(clu["mde_roi"], ind["mde_roi"] * 0.95)

    def test_rejects_bad_rows_and_duplicates(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.5, price=-110, opp_price=-110, outcome="W")
        rows, rej = H.load(write([good, dict(good, event_id="e2", model_p=1.4), dict(good, event_id="e3", price=50),
                                  dict(good, event_id="e4", outcome="X")]))
        self.assertEqual(len(rows), 1); self.assertEqual(sum(rej.values()), 3)
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            H.load(write([good, good]))


class Integrity(unittest.TestCase):
    def test_clv_push_adjustment_and_void_exclusion(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.4,
                    push_p=.2, price=120, opp_price=-130, outcome="P",
                    close_price=-110, close_opp_price=-110)
        rows, rejected = H.load(write([good, dict(good, event_id="e2", outcome="V"),
                                      dict(good, event_id="e3", close_opp_price="")]))
        report = H.clv(rows)
        self.assertEqual(report["n"], 1)
        self.assertAlmostEqual(report["mean_conditional_clv_ev"], .1)
        self.assertAlmostEqual(report["mean_clv_ev"], .08)
        self.assertEqual(report["push_source"], "MODEL_PROXY_NOT_CLOSING_PUSH_RATE")
        self.assertIsNone(H.clv([])["mean_clv_ev"])

    def test_bad_closing_quote_only_excludes_clv(self):
        win = dict(event_id="e1", market="m", selection="a", model_p=.7, price=-110,
                   opp_price=-110, outcome="W", close_price=-110, close_opp_price=-110)
        loss = dict(win, event_id="e2", outcome="L", close_price="bad")
        rows, rejected = H.load(write([win, loss]))
        report = H.run(rows, reps=20)
        self.assertEqual(rejected, {})
        self.assertEqual(report["model"]["n"], 2)
        self.assertEqual(report["flat_stake_ev_gt_threshold"]["n"], 2)
        self.assertEqual(report["clv_diagnostic"]["n"], 1)
        self.assertEqual(report["clv_diagnostic"]["invalid_closing_odds_rows"], 1)

    def test_mde_single_block_suppresses_precision(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.7,
                    price=-110, opp_price=-110, outcome="W")
        rows, rejected = H.load(write([good, dict(good, selection="b", outcome="L")]))
        self.assertEqual(len(rows), 2)
        report = H.mde(rows, lambda x: x.event)
        self.assertEqual(report["blocks"], 1)
        self.assertIsNone(report["mde_roi"])
        self.assertEqual(report["state"], "INSUFFICIENT_BLOCKS")

    def test_mde_few_blocks_is_exploratory(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.7,
                    price=-110, opp_price=-110, outcome="W")
        rows, rejected = H.load(write([good, dict(good, event_id="e2", outcome="L")]))
        report = H.mde(rows, lambda x: x.event)
        self.assertEqual(report["blocks"], 2)
        self.assertEqual(report["state"], "EXPLORATORY_FEW_BLOCKS")

    def test_odds_are_not_silently_truncated(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.5,
                    price=-110, opp_price=-110, outcome="W")
        rows, rejected = H.load(write([good, dict(good, event_id="e2", price=-110.5),
                                      dict(good, event_id="e3", opp_price="inf"),
                                      dict(good, event_id="e4", close_price=110.5),
                                      dict(good, event_id="")]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(rejected.values()), 3)
        self.assertEqual(H.clv(rows)["invalid_closing_odds_rows"], 1)

    def test_single_event_cannot_claim_interval(self):
        out = H.block_bootstrap({"event": [0.1, -0.2]})
        self.assertIsNone(out["ci95"])
        self.assertEqual(out["state"], "INSUFFICIENT_BLOCKS")
        self.assertIsNone(H.block_bootstrap({})["mean"])

    def test_small_cluster_sample_explicitly_exploratory(self):
        out = H.block_bootstrap({"a": [0.1], "b": [-0.2]}, reps=50)
        self.assertEqual(out["state"], "INSUFFICIENT_BLOCKS")
        self.assertIsNone(out["ci95"])
        for n in range(5):
            result = H.block_bootstrap({i: [0.1] for i in range(n)}, reps=50)
            self.assertIsNone(result["ci95"])
            self.assertEqual(result["blocks"], n)
        result = H.block_bootstrap({i: [0.1] for i in range(5)}, reps=50, seed=19, block_unit="week")
        self.assertEqual(result["state"], "EXPLORATORY_FEW_BLOCKS")
        self.assertEqual(result["ci95"], [0.1, 0.1])
        self.assertEqual((result["seed"], result["blocks"], result["block_unit"]), (19, 5, "week"))
        self.assertEqual(out, H.block_bootstrap({"a": [0.1], "b": [-0.2]}, reps=50))

    def test_invalid_parameters_rejected(self):
        for kwargs in ({"k": 0}, {"reps": 1}, {"ev_threshold": float("nan")}, {"block": "invalid"}):
            with self.assertRaisesRegex(ValueError, "INVALID_BACKTEST_PARAMETERS"):
                H.run([], **kwargs)
        with self.assertRaises(ValueError):
            H.block_bootstrap({"a": [float("nan")]})

    def test_missing_dates_not_collapsed_into_one_block(self):
        good = dict(event_id="e1", market="m", selection="a", model_p=.5,
                    price=-110, opp_price=-110, outcome="W")
        with self.assertRaisesRegex(ValueError, "MISSING_BLOCK_DATE"):
            H.run(H.load(write([good]))[0], block="date")
        report = H.run(H.load(write([good]))[0], reps=10)
        self.assertEqual(report["flat_stake_ev_gt_threshold"]["drawdown_order"],
                         "INPUT_ORDER_NOT_VERIFIED_CHRONOLOGICAL")


if __name__ == "__main__":
    unittest.main()
