import json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_bias_backtest as B

ROWS = [{"week": 5, "game": f"A{i} @ H{i}", "proj_total": 60.0 + i % 3, "proj_margin": 3.0, "pts_h": 31, "pts_a": 29,
         "mkt_total": 52.5, "cand_total": 52.0 + i % 3, "cand_margin": 3.0, "pit_ppg": 25.5, "mkt_spread": -3.0, "act_h": 24 + i % 7, "act_a": 21 + i % 5} for i in range(40)]

class T(unittest.TestCase):
    def test_bias_and_recentre(self):
        md, js = B.report(ROWS)
        self.assertGreater(js["frozen"]["bias_model_total_vs_actual"], 5)
        self.assertAlmostEqual(js["recentred"]["bias_model_total_vs_actual"], 0, places=6)
        self.assertEqual(js["frozen"]["model_says_over_rate"], 1.0)
        self.assertIn("RESEARCH ONLY", md); self.assertIn("Candidate C1", md)
        self.assertLess(abs(js["candidate_c1"]["bias_model_total_vs_actual"]), abs(js["frozen"]["bias_model_total_vs_actual"]))

    def test_all_push_market_families_report_no_decision_metrics(self):
        for total, spread in ((55, -7), (55, -6.5), (54.5, -7)):
            with self.subTest(total=total, spread=spread):
                md, js = B.report([dict(ROWS[0], act_h=31, act_a=24,
                                        mkt_total=total, mkt_spread=spread)])
                self.assertIn("N/A", md)
                for key in ("frozen", "recentred", "candidate_c1"):
                    m = js[key]
                    self.assertEqual(m["n_total"], int(total != 55))
                    self.assertEqual(m["n_spread"], int(spread != -7))
                    self.assertEqual(m["brier_over"]["model"] is None, total == 55)
                    self.assertEqual(m["logloss_over"]["model"] is None, total == 55)
                    self.assertEqual(m["actual_over_rate"] is None, total == 55)
                    self.assertEqual(m["brier_cover"]["model"] is None, spread == -7)
                    self.assertEqual(m["mae_total"]["market"], abs(total - 55))
                    self.assertEqual(m["mae_margin"]["market"], abs(-spread - 7))

    def test_cli_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "r.json"); json.dump(ROWS, open(f, "w"))
            self.assertEqual(B.main(["--fixture", f, "--out", d]), 0)
            self.assertTrue((Path(d) / "bias.json").exists())

if __name__ == "__main__":
    unittest.main()
