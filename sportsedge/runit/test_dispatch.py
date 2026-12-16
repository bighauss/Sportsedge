"""Cross-agent Run it gate. Two calls are the stand-in for two agents.

PAPER / 0u. No private capture is written. Official results stay refused.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from sportsedge.runit.dispatch import ROOT, WIRED, dispatch

SECRET = b"DK-PRIVATE-LINE-DO-NOT-STORE-+110"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _model(sport):
    return _sha((ROOT / WIRED[sport]).read_bytes())


def _pins(sport, odds, inputs, seed=0):
    return dict(
        sport=sport,
        model_sha256=_model(sport) if sport in WIRED else "a" * 64,
        odds_snapshot_sha256=_sha(odds),
        inputs_sha256=_sha(inputs),
        seed=seed,
        odds_bytes=odds,
        inputs_bytes=inputs,
    )


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_odds_holds_and_does_not_project(self):
        inputs = b"{}"
        got = dispatch("NFL", model_sha256=_model("NFL"), odds_snapshot_sha256=_sha(SECRET),
                       inputs_sha256=_sha(inputs), seed=0, odds_bytes=None,
                       inputs_bytes=inputs, registry_dir=self.reg)
        self.assertEqual(got["status"], "HOLD")
        self.assertIn("MISSING_ODDS_BYTES", got["hold_reasons"])
        self.assertIsNone(got["projections"])
        self.assertIsNone(got["card"])
        self.assertEqual(got["official_counted"], 0)
        self.assertEqual(got["approved_stake_u"], 0)

    def test_odds_mismatch_does_not_retain_private_bytes(self):
        inputs = b"{}"
        got = dispatch("NFL", model_sha256=_model("NFL"), odds_snapshot_sha256="b" * 64,
                       inputs_sha256=_sha(inputs), seed=0, odds_bytes=SECRET,
                       inputs_bytes=inputs, registry_dir=self.reg)
        self.assertIn("ODDS_SNAPSHOT_MISMATCH", got["hold_reasons"])
        blob = json.dumps(got).encode()
        self.assertNotIn(b"DK-PRIVATE-LINE", blob)
        self.assertFalse(got["private_bytes_retained"])

    def test_nfl_two_calls_share_one_execution_and_hold_the_card(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        calls = {"n": 0}
        import sportsedge.runit.dispatch as D
        real = D._nfl_projections

        def wrapped(raw):
            calls["n"] += 1
            return real(raw)

        D._nfl_projections = wrapped
        try:
            kwargs = _pins("NFL", SECRET, inputs)
            kwargs["registry_dir"] = self.reg
            first = dispatch(**kwargs)
            second = dispatch(**kwargs)
        finally:
            D._nfl_projections = real
        self.assertEqual(calls["n"], 1)
        self.assertTrue(second["duplicate"])
        self.assertFalse(first["duplicate"])
        self.assertEqual(first["receipt_sha256"], second["receipt_sha256"])
        self.assertEqual(first["projections"], {"ARI@SEA": [20.0, 17.0]})
        self.assertEqual(second["projections"], first["projections"])
        self.assertIsNone(first["card"])
        self.assertIn("PRICING_NOT_WIRED", first["hold_reasons"])
        self.assertEqual(first["official_counted"], 0)
        self.assertNotIn(b"DK-PRIVATE-LINE", json.dumps(first).encode())
        stored = list(Path(self.reg).iterdir())
        self.assertEqual(len(stored), 1)
        self.assertEqual(os.stat(stored[0]).st_mode & 0o777, 0o600)

    def test_bad_model_pin_does_not_project(self):
        inputs = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
        kwargs = _pins("NFL", SECRET, inputs)
        kwargs["model_sha256"] = "c" * 64
        kwargs["registry_dir"] = self.reg
        got = dispatch(**kwargs)
        self.assertIn("MODEL_PIN_MISMATCH", got["hold_reasons"])
        self.assertIsNone(got["projections"])
        self.assertFalse(got["model_verified"])

    def test_unused_seed_holds(self):
        inputs = b"{}"
        kwargs = _pins("NFL", SECRET, inputs, seed=1)
        kwargs["registry_dir"] = self.reg
        got = dispatch(**kwargs)
        self.assertIn("SEED_UNUSED", got["hold_reasons"])
        self.assertIsNone(got["card"])

    def test_cbb_same_hold_for_two_callers(self):
        inputs = b'{"capture":"absent"}'
        kwargs = _pins("CBB", SECRET, inputs)
        kwargs["registry_dir"] = self.reg
        first = dispatch(**kwargs)
        second = dispatch(**kwargs)
        self.assertIn("CBB_PRIVATE_CAPTURE_REQUIRED", first["hold_reasons"])
        self.assertTrue(first["model_verified"])
        self.assertIsNone(first["card"])
        self.assertEqual(first["receipt_sha256"], second["receipt_sha256"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(first["official_counted"], 0)

    def test_cfb_mlb_pga_hold(self):
        inputs = b"{}"
        for sport in ("CFB", "MLB", "PGA"):
            kwargs = _pins(sport, SECRET, inputs)
            kwargs["registry_dir"] = self.reg
            got = dispatch(**kwargs)
            self.assertIn("SPORT_NOT_WIRED", got["hold_reasons"])
            self.assertIsNone(got["card"])
            self.assertEqual(got["official_counted"], 0)

    def test_tampered_registry_does_not_return_a_card(self):
        inputs = b"{}"
        kwargs = _pins("CBB", SECRET, inputs)
        kwargs["registry_dir"] = self.reg
        first = dispatch(**kwargs)
        path = next(Path(self.reg).iterdir())
        path.write_bytes(path.read_bytes().replace(b"HOLD", b"CARD"))
        second = dispatch(**kwargs)
        self.assertIn("REGISTRY_TAMPER", second["hold_reasons"])
        self.assertIsNone(second["card"])
        self.assertNotEqual(second["receipt_sha256"], first["receipt_sha256"])


if __name__ == "__main__":
    unittest.main()
