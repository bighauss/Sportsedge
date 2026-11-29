"""#565 ChatGPT audit (#57, 2026-11-29 20:37 UTC): usage contract and tainted duplicate quotes.

Synthetic deterministic fixtures only; not model validation. PAPER / 0u / NON_COUNTED.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_prop_independent as P
from test_cfb_prop_independence import USAGE, _ctx, _proj, _prop


class UsageContractAndTaintedDuplicates(unittest.TestCase):
    def test_share_above_one_withheld(self):
        for share in (1.0000001, 1.7, 50):
            with self.subTest(share=share):
                ctx = _ctx((dict(USAGE, share=share),))
                res = P.price_props_independent(_proj(ctx), ctx, [_prop()])
                self.assertEqual(res["rows"], [])
                self.assertEqual(res["withheld"][0]["reason"], "INVALID_USAGE_NUMBER")

    def test_share_exactly_one_priced(self):
        ctx = _ctx((dict(USAGE, share=1.0),))
        self.assertEqual(len(P.price_props_independent(_proj(ctx), ctx, [_prop()])["rows"]), 1)

    def test_malformed_usage_identity_withheld_not_crash(self):
        for kw in (dict(player=["QB One"]), dict(player=None), dict(player=" "),
                   dict(market=["pass_yds"]), dict(market={})):
            with self.subTest(**{k: repr(v) for k, v in kw.items()}):
                ctx = _ctx((dict(USAGE, **kw),))
                res = P.price_props_independent(_proj(ctx), ctx, [_prop()])
                self.assertIn("MALFORMED_USAGE_IDENTITY", [d.get("reason") for d in res["distributions"]])
                self.assertEqual(res["rows"], [])

    def test_unhashable_team_usage_ignored_not_crash(self):
        ctx = _ctx((USAGE, dict(USAGE, team=["Home U"])))
        self.assertEqual(len(P.price_props_independent(_proj(ctx), ctx, [_prop()])["rows"]), 1)

    def test_invalid_and_valid_same_key_withheld_both_orders(self):
        ctx, proj = _ctx(), _proj()
        for order in ([_prop(over=20000), _prop()], [_prop(), _prop(over=20000)]):
            with self.subTest(first=order[0]["overOdds"]):
                res = P.price_props_independent(proj, ctx, order)
                self.assertEqual(res["rows"], [])
                self.assertIn("DUPLICATE_CONFLICTING_QUOTE", [w["reason"] for w in res["withheld"]])

    def test_invalid_quote_at_other_line_does_not_taint(self):
        ctx, proj = _ctx(), _proj()
        res = P.price_props_independent(proj, ctx, [_prop(285.5, over=20000), _prop()])
        self.assertEqual(len(res["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
