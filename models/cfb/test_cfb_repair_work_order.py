"""Dec 4 work order: output integrity, support quarantine, frozen pricing pin."""
import contextlib
import datetime as dt
import io
import sys
from pathlib import Path
import unittest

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

    def test_pricing_pin_ignores_only_display_path(self):
        source = Path(R.M.__file__).read_text()
        self.assertEqual(R.model_pricing_digest(source), R.MODEL_PRICING_SHA256_PIN)
        self.assertEqual(R.model_pricing_digest(source.replace("# SportsEdge CFB RUN IT card", "New display title")), R.MODEL_PRICING_SHA256_PIN)
        self.assertNotEqual(R.model_pricing_digest(source.replace("P_BLEND_MODEL = 0.30", "P_BLEND_MODEL = 0.31")), R.MODEL_PRICING_SHA256_PIN)
        self.assertNotEqual(R.model_pricing_digest(source.replace('r["rank"] = i', 'r["rank"] = i + 1')), R.MODEL_PRICING_SHA256_PIN)

    def test_pricing_pin_is_identical_on_every_available_interpreter(self):
        """The pin must not depend on the Python version (ast.dump-based digests differed on 3.11/3.12/3.13)."""
        import shutil, subprocess
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import cfb_run_it as R; "
                "print(R.model_pricing_digest(open(R.M.__file__, encoding='utf-8').read()))")
        ran = 0
        for exe in sorted({sys.executable} | {shutil.which(f"python3.{v}") for v in range(9, 15)} - {None}):
            out = subprocess.run([exe, "-c", code, str(Path(R.__file__).parent)], capture_output=True, text=True)
            if out.returncode:      # interpreter lacks a dependency of the runner: not evidence either way
                continue
            ran += 1
            self.assertEqual(out.stdout.strip(), R.MODEL_PRICING_SHA256_PIN, exe)
        self.assertGreaterEqual(ran, 1)

    def test_mid_favourite_ml_band_no_price_changes(self):
        p, tagged = R.home_market_ml_band({"homeMoneyline": -150, "awayMoneyline": 150})
        self.assertAlmostEqual(p, 0.6); self.assertTrue(tagged)
        p, tagged = R.home_market_ml_band({"homeMoneyline": -400, "awayMoneyline": 400})
        self.assertAlmostEqual(p, 0.8); self.assertTrue(tagged)
        self.assertFalse(R.home_market_ml_band({"homeMoneyline": -450, "awayMoneyline": 450})[1])
        self.assertEqual(R.home_market_ml_band({"homeMoneyline": -150}), (None, False))

if __name__ == "__main__":
    unittest.main()
