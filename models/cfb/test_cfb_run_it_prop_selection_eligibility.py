"""#57 P1: one-sided props are coverage-only, never ranked/starred/selection-eligible."""
import copy
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R
from test_cfb_run_it import INTAKE, fixture

NOW = dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00")


def _card(over_odds=400):
    intake = copy.deepcopy(INTAKE)
    intake["props"][0]["overOdds"] = over_odds
    intake["props"][0]["line"] = 20.5  # low line + long price -> positive blended EV, survives finalize
    cap = fixture()
    card, *_ = R.run(intake, cap, NOW, lambda *_: cap["_weather"])
    return card


class OneSidedPropSelection(unittest.TestCase):
    def test_props_present_for_coverage(self):
        self.assertTrue([r for r in _card() if r["market"].startswith("Prop")])

    def test_props_not_selection_eligible(self):
        for r in _card():
            if r["market"].startswith("Prop"):
                self.assertIs(r["selection_eligible"], False)
                self.assertEqual(r["ineligible_reason"], R.ONE_SIDED_REASON)
                self.assertIsNone(r["rank"]); self.assertEqual(r["stars"], 0); self.assertEqual(r["flames"], "")

    def test_eligible_rows_ranked_contiguously(self):
        el = [r for r in _card() if r["selection_eligible"]]
        self.assertEqual([r["rank"] for r in el], list(range(1, len(el) + 1)))
        self.assertTrue(all(not r["market"].startswith("Prop") for r in el))


if __name__ == "__main__":
    unittest.main()
