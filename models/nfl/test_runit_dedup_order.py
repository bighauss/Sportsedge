"""D15 (owner go Dec 19): signal dedup must not let a policy-held winner suppress an unheld sibling."""
import unittest
import runit_nfl as R


def row(market, sel, blended, holds=(), status=None, qualifies=False):
    return dict(game="SEA@PHI", kind="game", market=market, selection=sel, model_p=0.6, raw_ev=0.1,
                blended_ev=blended, policy_holds=list(holds), status=status, qualifies=qualifies,
                card_eligible=bool(qualifies) and not holds)


class DedupAfterHolds(unittest.TestCase):
    def test_held_winner_releases_unheld_sibling(self):
        win = row("1H Spread", "PHI 1H +6.5", 0.031, holds=["GAP_HOLD_GT_12PP"], status="policy_hold", qualifies=True)
        sib = row("Spread", "PHI +11.5", 0.020, status="deduped_same_signal")
        R.rededupe_after_holds([win, sib])
        self.assertEqual(sib["status"], "on_card")
        self.assertTrue(sib["qualifies"] and sib["card_eligible"])
        self.assertEqual(win["status"], "policy_hold")
        self.assertFalse(win["card_eligible"])

    def test_held_sibling_labelled_policy_hold_not_deduped(self):
        win = row("1H Spread", "PHI 1H +6.5", 0.031, holds=["GAP_HOLD_GT_12PP"], status="policy_hold", qualifies=True)
        sib = row("Spread", "PHI +11.5", 0.020, holds=["GAP_HOLD_GT_12PP"], status="deduped_same_signal")
        R.rededupe_after_holds([win, sib])
        self.assertEqual(sib["status"], "policy_hold")
        self.assertFalse(sib["qualifies"] or sib["card_eligible"])
        self.assertIn("GAP_HOLD_GT_12PP", sib["reject_reason"])

    def test_unheld_winner_still_dedupes(self):
        win = row("Spread", "PHI +11.5", 0.031, status="on_card", qualifies=True)
        sib = row("Moneyline", "PHI ML", 0.020, status="deduped_same_signal")
        R.rededupe_after_holds([win, sib])
        self.assertEqual((win["status"], sib["status"]), ("on_card", "deduped_same_signal"))
        self.assertFalse(sib["qualifies"])

    def test_other_statuses_untouched_and_stakes_zero(self):
        neg = row("Spread", "SEA -11.5", -0.1, status="negative_ev")
        R.rededupe_after_holds([neg])
        self.assertEqual(neg["status"], "negative_ev")
        self.assertNotIn("approved_stake_u", neg)


if __name__ == "__main__":
    unittest.main()
