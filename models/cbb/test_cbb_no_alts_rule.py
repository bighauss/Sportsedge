"""Owner rule (Dec 8 2026): no CBB alternate lines are priced at all. Alt rungs are refused with a named reason."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_run_it as R  # noqa: E402


class NoCbbAlts(unittest.TestCase):
    def test_alt_rows_refused_team_totals_and_mains_kept(self):
        rows = [dict(market="ALT_SPREAD", away="A", home="B", line=-7.5),
                dict(market="ALT_TOTAL", away="A", home="B", line=150.5),
                dict(market="TT_HOME", away="A", home="B", line=75.5),
                dict(market="SPREAD", away="A", home="B", line=-3.5)]
        kept, refused = R.exclude_cbb_alts(rows)
        self.assertEqual([r["market"] for r in kept], ["TT_HOME", "SPREAD"])
        self.assertEqual([(m, why) for _, m, why in refused],
                         [("ALT_SPREAD", R.NO_ALTS_REASON), ("ALT_TOTAL", R.NO_ALTS_REASON)])
        self.assertEqual(refused[0][0], "A @ B")

    def test_default_is_refuse(self):
        self.assertFalse(R.PRICE_CBB_ALTS)

    def test_input_not_mutated(self):
        rows = [dict(market="ALT_SPREAD", away="A", home="B")]
        R.exclude_cbb_alts(rows)
        self.assertEqual(rows, [dict(market="ALT_SPREAD", away="A", home="B")])


if __name__ == "__main__":
    unittest.main()
