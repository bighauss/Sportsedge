"""Every DK CBB market family stays visible on the card (CLAUDE.md coverage inventory). PAPER / 0u.

Audit 2026-12-21 (research/cbb_audit_20261221/AUDIT_2H_PROPS_SGP.md, C1/C2): 2H, player-prop and SGP
families vanished from the card when the board had none, and the card said first-half pricing was not
implemented although C1H prices it.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_run_it as R  # noqa: E402
from test_cbb_end_to_end_fixes import row, go, setUpModule  # noqa: E402,F401


class CoverageInventory(unittest.TestCase):
    def test_absent_families_are_named(self):
        inv = R.coverage_inventory([row("SPREAD", "-3.5"), row("TOTAL", "140.5", period="1H")])
        got = {(p, m): s for p, m, s in inv}
        for m in ("SPREAD", "TOTAL", "ML", "TT_HOME", "TT_AWAY"):
            self.assertTrue(got[("2H", m)].startswith("NOT_SUPPLIED"))
        self.assertTrue(got[("COMBO", "ANY")].startswith("NOT_SUPPLIED"))
        self.assertTrue(got[("PLAYER", "PROPS")].startswith("NO_PRICE"))
        self.assertTrue(got[("SGP", "ANY")].startswith("BLOCK"))

    def test_supplied_2h_family_not_reported_missing(self):
        inv = R.coverage_inventory([row("TOTAL", "70.5", period="2H"), dict(row("TOTAL", "70.5", period="2H"), sport="NBA")])
        fams = {(p, m) for p, m, _ in inv}
        self.assertNotIn(("2H", "TOTAL"), fams)
        self.assertIn(("2H", "SPREAD"), fams)

    def test_card_lists_inventory_and_no_false_1h_claim(self):
        card, names, extra = go([row("SPREAD", "-3.5"), row("TOTAL", "140.5")])
        text = R.render(card, names, extra)
        self.assertIn("| 2H | SPREAD | NOT_SUPPLIED", text)
        self.assertIn("| PLAYER | PROPS | NO_PRICE", text)
        self.assertIn("| SGP | ANY | BLOCK", text)
        self.assertNotIn("First-half pricing and player-prop forecasts are not implemented", text)
        self.assertNotIn("First-half and player-prop forecasts are not implemented", text)


if __name__ == "__main__":
    unittest.main()
