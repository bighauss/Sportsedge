"""Synthetic receipt provenance only; never uses real quotes or outcomes."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runit_nfl as R
from test_runit_nfl import BOARD, BASE


class ReceiptProvenance(unittest.TestCase):
    def emit(self, root, source):
        base = {k: dict(v, source=source) for k, v in BASE.items()}
        result = R.run(BOARD, base)
        return R.write_outputs(Path(root) / "out", result, {}), result

    def test_unverified_external_points_never_assert_independence(self):
        # Even a caller choosing an official-looking source cannot certify it.
        for source in ("EXTERNAL_UNKNOWN", "R2_2026-11-29T17:00:00Z",
                       "DK_DERIVED", "INDEPENDENT_OF_MARKET_INPUTS"):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as t:
                manifest, result = self.emit(t, source)
                self.assertEqual(manifest["independence"]["forecast"], "UNVERIFIED_SOURCE_PROVENANCE")
                self.assertEqual(manifest["status"], "PAPER / 0u / NON_COUNTED")
                self.assertIn("not independent", manifest["independence"]["props"])

    def test_input_mode_is_not_market_independence_proof(self):
        # Bare or historical-looking labels are not authenticated source snapshots.
        res = R.run(BOARD, BASE)
        res["forecast_audit"]["input_coverage"] = {"projection_mode": "history"}
        with tempfile.TemporaryDirectory() as t:
            m = R.write_outputs(Path(t) / "out", res, {})
            self.assertEqual(m["independence"]["forecast"], "UNVERIFIED_SOURCE_PROVENANCE")

    def test_receipt_binds_frozen_configuration_and_owner_scope_bytes(self):
        exact = {"game_model_r2/dist.json": R.HERE / "game_model_r2/dist.json",
                 "team_totals/ttk_1h_weights.json": R.HERE / "team_totals/ttk_1h_weights.json",
                 "owner_price_scope.py": Path(R.OS.__file__)}
        with tempfile.TemporaryDirectory() as t:
            manifest, _ = self.emit(t, "EXTERNAL_UNKNOWN")
            for name, path in exact.items():
                self.assertIn(name, manifest["pricing_dependencies_sha256"])
                self.assertEqual(manifest["pricing_dependencies_sha256"][name], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_changed_config_or_price_scope_stops_before_receipt_creation(self):
        # The already loaded model parameters must not be represented by newer
        # on-disk bytes, even a JSON whitespace-only revision. No real edits.
        result = R.run(BOARD, BASE)
        paths = (R.HERE / "game_model_r2/dist.json", R.HERE / "team_totals/ttk_1h_weights.json",
                 Path(R.OS.__file__))
        rawread = Path.read_bytes
        for target in paths:
            def amended(p):
                raw = rawread(p)
                return raw + b"\n" if p == target else raw
            with self.subTest(name=target.name), tempfile.TemporaryDirectory() as t:
                destination = Path(t) / "out"
                with patch.object(Path, "read_bytes", amended):
                    with self.assertRaisesRegex(ValueError, "NFL_PRICING_DEPENDENCY_DRIFT"):
                        R.write_outputs(destination, result, {})
                self.assertFalse(destination.exists())

    def test_missing_pricing_dependency_stops_before_receipt_creation(self):
        result = R.run(BOARD, BASE)
        paths = (R.HERE / "game_model_r2/dist.json", R.HERE / "team_totals/ttk_1h_weights.json",
                 Path(R.OS.__file__))
        rawread = Path.read_bytes
        for target in paths:
            def missing(p):
                if p == target:
                    raise FileNotFoundError("synthetic absent dependency")
                return rawread(p)
            with self.subTest(name=target.name), tempfile.TemporaryDirectory() as t:
                destination = Path(t) / "out"
                with patch.object(Path, "read_bytes", missing):
                    with self.assertRaisesRegex(ValueError, "NFL_PRICING_DEPENDENCY_DRIFT"):
                        R.write_outputs(destination, result, {})
                self.assertFalse(destination.exists())

    def test_manifest_does_not_qualify_rows(self):
        with tempfile.TemporaryDirectory() as t:
            res = R.run(BOARD, BASE)
            before = copy.deepcopy(res)
            R.write_outputs(Path(t) / "out", res, {})
            self.assertEqual(res, before)


if __name__ == "__main__":
    unittest.main()
