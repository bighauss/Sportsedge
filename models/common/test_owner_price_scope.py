import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import owner_price_scope as S  # noqa: E402


class OwnerScope(unittest.TestCase):
    def test_ml_band_edges(self):
        self.assertIsNone(S.refusal([-179, 199], moneyline=True))
        self.assertEqual(S.refusal([-180, 160], moneyline=True), S.ML_REASON)
        self.assertEqual(S.refusal([-240, 200], moneyline=True), S.ML_REASON)
        self.assertEqual(S.refusal(["+200", "-250"], moneyline=True), S.ML_REASON)

    def test_max_price_any_market(self):
        self.assertIsNone(S.refusal([250, -320], moneyline=False))
        self.assertEqual(S.refusal([251, -330], moneyline=False), S.MAX_REASON)
        self.assertIsNone(S.refusal([-400, 300 - 50], moneyline=False))

    def test_unparseable_left_to_validators(self):
        self.assertIsNone(S.refusal([None, "x"], moneyline=True))


if __name__ == "__main__":
    unittest.main()
