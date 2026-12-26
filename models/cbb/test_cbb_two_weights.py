"""CBB has two separate model weights; one card run must keep them apart (PAPER / 0u, synthetic).

* pricing blend (cbb_pricing DEFAULT_CONFIG blend_weight_model, 0.25 EXPERIMENTAL; owner Dec 26 2026) ->
  each priced market's `blend` block;
* card EV weight (cbb_run_it.CARD_EV_WEIGHT_MODEL, 0.0 RESEARCH hold, Dec 21 2026 review) -> card_ev and
  selection, which ranks nothing at 0.
A change to either constant must not move the other.
"""
import sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R  # noqa: E402
import cbb_pricing as PR  # noqa: E402
import test_cbb_end_to_end_fixes as X  # noqa: E402
from cbbd_native_score_model import ev_per_unit  # noqa: E402


def setUpModule():
    X.setUpModule()


def tearDownModule():
    X.tearDownModule()


class TwoWeights(unittest.TestCase):
    def test_one_card_keeps_pricing_and_card_weights_apart(self):
        self.assertEqual((PR.DEFAULT_CONFIG["blend_weight_model"], R.CARD_EV_WEIGHT_MODEL), (0.25, 0.0))
        card, _, _ = X.go([X.row("SPREAD", "-3.5")])
        m = X.m_of(card, "9001", "spread")
        self.assertEqual((m["blend"]["label"], m["blend"]["weight_model"]), ("EXPERIMENTAL", 0.25))
        want = 0.25 * m["model_prob"]["home"] + 0.75 * m["market_novig_prob"]["home"]
        self.assertAlmostEqual(m["blend"]["prob"]["home"], want)
        rows = R.ev_report_rows(card, {})
        self.assertTrue(rows)
        for r in rows:
            at_card = ev_per_unit(PR.blend(r["model_prob"], r["market_novig"], 0.0, push=r["push"]), r["push"], r["price"])
            self.assertAlmostEqual(r["card_ev"], at_card)
        md = "\n".join(R.render_ev_report(card, {}, {}))
        self.assertIn("(0 positive after owner lane caps", md)
        self.assertIn("CBB card status RESEARCH", md)

    def test_pricing_override_does_not_move_card_ev(self):
        a, _, _ = X.go([X.row("SPREAD", "-3.5")])
        b, _, _ = X.go([X.row("SPREAD", "-3.5")], config={"blend_weight_model": 1.0})
        self.assertEqual(X.m_of(b, "9001", "spread")["blend"]["weight_model"], 1.0)
        ka = sorted((r["side"], round(r["card_ev"], 12)) for r in R.ev_report_rows(a, {}))
        kb = sorted((r["side"], round(r["card_ev"], 12)) for r in R.ev_report_rows(b, {}))
        self.assertEqual(ka, kb)


if __name__ == "__main__":
    unittest.main()
