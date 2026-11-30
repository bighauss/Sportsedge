"""P0 independent projections (#57): cfb_run_it one-sided prop forecasts must not read the DK quote."""
import copy
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R
import sportsedge_cfb_model as M
from test_cfb_run_it import INTAKE, fixture

NOW = dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00")


def _raw(over_odds, line=69.5):
    intake = copy.deepcopy(INTAKE)
    intake["props"][0]["overOdds"] = over_odds
    intake["props"][0]["line"] = line
    captured = []
    orig = M.bet

    def spy(rows, *a, **k):
        orig(rows, *a, **k)
        if rows and str(rows[-1]["market"]).startswith("Prop"):
            captured.append(rows[-1])

    M.bet = spy
    try:
        cap = fixture()
        R.run(intake, cap, NOW, lambda *_: cap["_weather"])
    finally:
        M.bet = orig
    return captured


class MarketBlindPropForecast(unittest.TestCase):
    def test_mean_and_p_model_invariant_to_quote(self):
        base = _raw(100)
        self.assertEqual(len(base), 1)
        for odds in (-400, -150, 130, 400):
            got = _raw(odds)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["proj"], base[0]["proj"], odds)
            self.assertEqual(got[0]["p_model"], base[0]["p_model"], odds)

    def test_market_column_still_tracks_quote(self):
        a, b = _raw(-200), _raw(200)
        self.assertAlmostEqual(a[0]["p_market"], M.imp(-200))
        self.assertAlmostEqual(b[0]["p_market"], M.imp(200))

    def test_why_reports_market_blind(self):
        rows = _raw(100)
        self.assertNotIn("/ mkt", rows[0]["why"])
        self.assertIn("market-blind", rows[0]["why"])

    def test_p_model_uses_model_sd_not_line(self):
        r = _raw(100)[0]
        sd_f = M.PROP_SD_FRAC.get("rush_yds", 0.45)
        self.assertAlmostEqual(r["p_model"], M.pgt(r["proj"], 69.5, max(1.0, sd_f * r["proj"])))


if __name__ == "__main__":
    unittest.main()
