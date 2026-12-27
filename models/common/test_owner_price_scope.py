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

    def test_float_spelled_prices_cannot_skip_the_band_or_the_cap(self):
        # Downstream pricers read "-200.0", -200.0 and U+2212 minus as -200, so the scope must too.
        for p in (-200.0, "-200.0", " -200 ", "\u2212200", -180.5):
            self.assertEqual(S.refusal([p, 165], moneyline=True), S.ML_REASON, p)
        for p in (300.0, "+300.0", "1e3", float("inf")):
            self.assertEqual(S.refusal([p, -400], moneyline=False), S.MAX_REASON, p)
        for p in (-150.0, "-150.0", float("nan"), "nan", True):
            self.assertIsNone(S.refusal([p, 130], moneyline=True), p)


class OwnerExclusions(unittest.TestCase):
    def test_illinois_college_teams_excluded(self):
        for t in ("Illinois", "Northwestern", "Northern Illinois",
                  "Illinois State", "Loyola Chicago", "  northern illinois "):
            self.assertTrue(S.excluded(t), t)

    def test_other_teams_not_excluded(self):
        # Tennessee removed by owner ruling Dec 19 2026 ("It's not on my do not price list").
        for t in ("Tennessee", "Tennessee Volunteers", "East Tennessee State", "Tennessee State", "Middle Tennessee", "Indiana", "Northwestern State", None, ""):
            self.assertFalse(S.excluded(t), t)


if __name__ == "__main__":
    unittest.main()
