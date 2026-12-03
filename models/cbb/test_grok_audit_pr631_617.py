"""Grok independent audit of #631 / #617 (2026-12-02 ~22:40 CT). PAPER / 0u / NON_COUNTED.

unittest-style on purpose: #617's own lineage test lives in test_cbb_ml_anchor.py, which
is pytest-only (monkeypatch fixture) and is not invoked by any CI workflow, so it is not
CI-enforced. These tests run under `python -m unittest` from models/cbb.

Expected results:
  * origin/main (cffba84b): 631_* and 617_* tests FAIL (they reproduce the defects);
    test_priced_numbers_unchanged PASSES (golden values were taken from main).
  * #631 head: 631_* pass; #617 head: 617_* pass; main+#636+#637 merge: all pass.
Synthetic fixtures only; no real market data.
"""
import os, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import test_cbb_end_to_end_fixes as F
import cbbd_paper_synthetic as S
import cbb_pricing as P

R, T, row = F.R, F.T, F.row
G2_HOME, G2_AWAY = "Synthetic 3", "Synthetic 4"   # slate game 9002


def quotes(rows):
    sl = R.slate(T.provider()[0], T.NOW.date(), T.NOW, S.SEASON)
    return R.board_quotes(rows, sl, "2026-11-21T14:30:00Z")


def priced_markets():
    with tempfile.TemporaryDirectory() as d:
        card, _, _ = T.run(d)
    return {(r["game_id"], m["market"]): m for r in card["rows"] for m in r["markets"]
            if m.get("model_prob") is not None}


class PR631DuplicateMoneylineScope(unittest.TestCase):
    def test_631_quarantine_is_game_scoped(self):
        q, un = quotes([row("ML", "", "-150", "+130"), row("ML", "", "-120", "+100"),
                        row("ML", "", "-150", "+130", home=G2_HOME, away=G2_AWAY)])
        self.assertEqual([(x["game_id"], x["market"]) for x in q], [("9002", "moneyline")])
        self.assertEqual(sum(u[2].startswith("DUPLICATE_FG_ML_SLOT") for u in un), 2)

    def test_631_mixed_event_id_copies_all_withheld(self):
        # main admits the copy carrying an event id and rejects the other as an event conflict
        q, un = quotes([row("ML", "", "-150", "+130", dk_event_id="E1"),
                        row("ML", "", "-120", "+100")])
        self.assertEqual(q, [])
        self.assertTrue(all(u[2].startswith("DUPLICATE_FG_ML_SLOT") for u in un))


class PR617ProbabilityLineage(unittest.TestCase):
    def test_617_moneyline_keeps_pre_anchor_probability(self):
        m = priced_markets()[("9001", "moneyline")]
        self.assertEqual(m["probability_basis"], "MARKET_ANCHORED")
        self.assertNotEqual(m["independent_model_prob"], m["model_prob"])
        again = P.market_anchored_ml(m["independent_model_prob"], m["market_novig_prob"],
                                     tuple(m["sides"]), P.make_config())
        for s in m["sides"]:
            self.assertAlmostEqual(again[s], m["model_prob"][s], places=12)
        self.assertNotEqual(m["independent_paper_ev_per_1u_at_price"], m["paper_ev_per_1u_at_price"])

    def test_617_non_moneyline_independent_equals_priced(self):
        m = priced_markets()[("9001", "spread")]
        self.assertEqual(m["probability_basis"], "MODEL_INDEPENDENT")
        self.assertEqual(m["independent_model_prob"], m["model_prob"])
        self.assertEqual(m["independent_paper_ev_per_1u_at_price"], m["paper_ev_per_1u_at_price"])


class PricedNumbersUnchanged(unittest.TestCase):
    """Golden values from the synthetic fixture on origin/main cffba84b (default sd 12.5).
    #631/#617 (and #637 at default config) must not move priced probabilities or EV."""
    GOLD = {("9001", "moneyline"): ({"away": 0.6949100142855162, "home": 0.3050899857144837},
                                    {"away": 0.5982930328566872, "home": -0.4915166904758605}),
            ("9001", "spread"): ({"away": 0.7861629767633943, "home": 0.2138370232366057},
                                 {"away": 0.5008565920028437, "home": -0.5917656829119345})}

    def test_priced_numbers_unchanged(self):
        got = priced_markets()
        self.assertEqual(sorted(got), sorted(self.GOLD))
        for k, (prob, ev) in self.GOLD.items():
            for s in prob:
                self.assertAlmostEqual(got[k]["model_prob"][s], prob[s], places=12)
                self.assertAlmostEqual(got[k]["paper_ev_per_1u_at_price"][s], ev[s], places=12)


if __name__ == "__main__":
    unittest.main()
