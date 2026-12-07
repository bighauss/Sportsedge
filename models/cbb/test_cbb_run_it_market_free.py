"""P6 standing test (audit CBB_RUN_IT_AUDIT_REPORT F2): every emitted ``model_prob``
is a function of the projection only. A hard price poison must change NO emitted
model probability (moneyline / spread / total, bitwise), while the market's own
recorded numbers (``market_novig_prob``) DO move — the positive control that the
poison landed. The emitted moneyline probability must equal the pure projection
probability ``NM.market_probs(projection, "moneyline")`` exactly, and the ML
paper EV must be that pure probability's EV at the quoted price, so neither
ranking nor grading can see the market through the ML row.

Synthetic fixtures only; offline; PAPER / 0u.
"""
import copy, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbbd_native_score_model as NM
import test_cbb_run_it as T


def _poisoned_board():
    board = copy.deepcopy(T.BOARD)
    for row in board:
        if row["market"] == "ML":
            row["price_a"], row["price_b"] = "500", "-700"        # was -150/+130
        elif row["market"] == "SPREAD":
            row["price_a"], row["price_b"] = "-105", "-115"       # was -110/-110
        elif row["market"] == "TOTAL":
            row["price_a"], row["price_b"] = "120", "-140"        # was -110/-110
    return board


def _build(board):
    with tempfile.TemporaryDirectory() as d:
        card, _, _ = T.run(d, board_rows=board, totals_order_verified=True)
    return card


def _priced(card):
    out = {}
    for r in card["rows"]:
        for m in r["markets"]:
            if m["status"] == "PRICED_PAPER":
                out[(r["game_id"], m["market"])] = m
    return out


class MarketFreeEmission(unittest.TestCase):
    def test_every_emitted_model_prob_invariant_to_price_poison(self):
        clean, poisoned = _build(T.BOARD), _build(_poisoned_board())
        rows_c = {r["game_id"]: r for r in clean["rows"]}
        rows_p = {r["game_id"]: r for r in poisoned["rows"]}
        self.assertEqual(set(rows_c), set(rows_p))
        for gid in rows_c:
            self.assertEqual(rows_c[gid]["projection"], rows_p[gid]["projection"])
        mc, mp = _priced(clean), _priced(poisoned)
        self.assertEqual(set(mc), set(mp))
        self.assertIn(("9001", "moneyline"), mc)                  # fixture sanity
        for key in mc:
            self.assertEqual(mc[key]["model_prob"], mp[key]["model_prob"],
                             f"model_prob moved under price poison: {key}")
            # positive control: the poison really landed in the market record
            self.assertNotEqual(mc[key]["market_novig_prob"], mp[key]["market_novig_prob"],
                                f"poison did not reach the market record: {key}")

    def test_ml_model_prob_is_the_pure_projection_probability(self):
        card = _build(T.BOARD)
        checked = 0
        for r in card["rows"]:
            for m in r["markets"]:
                if m["market"] != "moneyline" or m["status"] != "PRICED_PAPER":
                    continue
                pa, push, pb = NM.market_probs(r["projection"], "moneyline")
                self.assertEqual(m["model_prob"], {"home": pa, "push": push, "away": pb})
                q = m["quote"]
                self.assertEqual(m["paper_ev_per_1u_at_price"],
                                 {"home": NM.ev_per_unit(pa, push, q["price_a"]),
                                  "away": NM.ev_per_unit(pb, push, q["price_b"])})
                checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
