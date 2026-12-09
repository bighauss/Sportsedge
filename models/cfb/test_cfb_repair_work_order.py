"""Dec 4 work order: output integrity, support quarantine, frozen pricing pin."""
import contextlib
import datetime as dt
import io
import sys
from pathlib import Path
import unittest
from unittest import mock

import cfb_run_it as R
from test_cfb_run_it import fixture, INTAKE

class Repair(unittest.TestCase):
    def run_fixture(self, cap=None, **kw):
        cap = fixture() if cap is None else cap
        now = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
        card, projections, withheld, _ = R.run(INTAKE, cap, now, lambda *_: cap["_weather"], **kw)
        return card, projections, withheld, now

    def test_unsupported_classification_quarantined_and_override_stamped(self):
        cap = fixture()
        cap["games"][0]["awayClassification"] = "fcs"
        cap["games"][0]["homeClassification"] = "fcs"
        card, projections, withheld, _ = self.run_fixture(cap)
        self.assertEqual(projections, [])
        self.assertEqual(card, [])
        self.assertTrue(any("NO_FITTED_SUPPORT" in reason for _, reason in withheld))
        card, projections, _, _ = self.run_fixture(cap, quarantine_unsupported=False)
        self.assertTrue(projections)
        self.assertTrue(all(r["support_quarantine"] == "DISABLED_RESEARCH_ONLY" for r in card))

    def test_fbs_roster_absence_is_fail_closed(self):
        cap = fixture()
        cap["teams"] = [t for t in cap["teams"] if t["school"] != "UCLA"]
        _, projections, withheld, _ = self.run_fixture(cap)
        self.assertFalse(projections)
        self.assertTrue(any("NO_FITTED_SUPPORT" in reason for _, reason in withheld))

    def test_card_json_excludes_tiers_and_stamps_legacy(self):
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            card, projections, withheld, now = self.run_fixture(legacy_inputs=True)
        self.assertIn(R.LEGACY_INPUT_STAMP, stderr.getvalue())
        self.assertTrue(card)
        self.assertTrue(all(r["input_integrity"] == R.LEGACY_INPUT_STAMP for r in card))
        self.assertTrue(all(R.LEGACY_INPUT_STAMP in p["notes"] for p in projections))
        self.assertTrue(all(R.LEGACY_INPUT_STAMP in why for _, why in withheld))
        self.assertTrue(all("stars" not in r and "flames" not in r for r in card))
        card[0].update(stars=5, flames="FIRE")  # legacy caller cannot persist tiers
        doc = R.to_doc(card, projections, withheld, INTAKE, now, [])
        self.assertTrue(all("stars" not in r and "flames" not in r for r in doc["card"]["rows"]))

    def test_exact_file_pin_refuses_decorator_only_change(self):
        """Owner decision (Dec 5): keep the exact-file SHA. A pricing-AST digest missed changed decorators."""
        import tempfile, shutil
        self.assertEqual(R.sha256(Path(R.M.__file__).read_bytes()), R.MODEL_SHA256_PIN)
        source = Path(R.M.__file__).read_text(encoding="utf-8")
        first_def = source.index("\ndef ") + 1
        changed = source[:first_def] + "@staticmethod\n" + source[first_def:]   # decorator only, no other edit
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sportsedge_cfb_model.py"
            p.write_text(changed, encoding="utf-8")
            with mock.patch.object(R.M, "__file__", str(p)):
                with self.assertRaises(R.Fail) as e:
                    R.run({}, {"advanced": [], "games": []}, None)
        self.assertIn("FROZEN_MODEL_FILE_SHA_DRIFT", str(e.exception))

    def test_mid_favourite_ml_band_no_price_changes(self):
        p, tagged = R.home_market_ml_band({"homeMoneyline": -150, "awayMoneyline": 150})
        self.assertAlmostEqual(p, 0.6); self.assertTrue(tagged)
        p, tagged = R.home_market_ml_band({"homeMoneyline": -400, "awayMoneyline": 400})
        self.assertAlmostEqual(p, 0.8); self.assertTrue(tagged)
        self.assertFalse(R.home_market_ml_band({"homeMoneyline": -450, "awayMoneyline": 450})[1])
        self.assertEqual(R.home_market_ml_band({"homeMoneyline": -150}), (None, False))

if __name__ == "__main__":
    unittest.main()
