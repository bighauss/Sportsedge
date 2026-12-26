"""Owner scope (Dec 12 2026): CBB moneylines priced only in -179..+199; no priced play longer than +250."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_run_it as R  # noqa: E402


def row(market, a, b):
    return dict(market=market, away="A", home="B", price_a=a, price_b=b)


class CbbOwnerScope(unittest.TestCase):
    def test_ml_band_and_cap(self):
        rows = [row("ML", -150, 130), row("ML", -180, 155), row("ML", -260, 210),
                row("SPREAD", -110, -110), row("TT_HOME", 260, -340), row("TOTAL", "-105", "-115")]
        kept, refused = R.apply_owner_price_scope(rows)
        self.assertEqual([(r["market"], r["price_a"]) for r in kept],
                         [("ML", -150), ("SPREAD", -110), ("TOTAL", "-105")])
        self.assertEqual([(g, m, why.split(":")[0]) for g, m, why in refused],
                         [("A @ B", "ML", "OWNER_ML_BAND"), ("A @ B", "ML", "OWNER_ML_BAND"),
                          ("A @ B", "TT_HOME", "OWNER_MAX_PRICE")])

    def test_excluded_teams_refused_every_market(self):
        rows = [dict(row("SPREAD", -110, -110), away="Illinois"), dict(row("TOTAL", -110, -110), home="Tennessee"),
                dict(row("1H_TOTAL", -110, -110), away="Loyola Chicago"), row("SPREAD", -110, -110),
                dict(row("SPREAD", -110, -110), home="Tennessee State")]     # not on the owner list
        kept, refused = R.apply_owner_price_scope(rows)
        # Tennessee removed from the owner list Dec 19 2026: now priced.
        self.assertEqual([(r["away"], r["home"]) for r in kept], [("A", "Tennessee"), ("A", "B"), ("A", "Tennessee State")])
        self.assertEqual([(g, m, why) for g, m, why in refused],
                         [("Illinois @ B", "SPREAD", R.OS.EXCLUSION_REASON),
                          ("Loyola Chicago @ B", "1H_TOTAL", R.OS.EXCLUSION_REASON)])

    def test_default_is_apply(self):
        self.assertTrue(R.APPLY_OWNER_PRICE_SCOPE)

    def test_build_applies_scope_before_quotes(self):
        import inspect
        src = inspect.getsource(R.build)
        self.assertLess(src.index("apply_owner_price_scope("), src.index("board_quotes("))


if __name__ == "__main__":
    unittest.main()
