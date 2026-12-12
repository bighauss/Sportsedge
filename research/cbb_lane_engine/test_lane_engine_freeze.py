"""CBB lane engine is frozen as received; DK-priced material stays out of the public tree. PAPER/0u."""
import hashlib
import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FREEZE = json.loads((HERE / "FREEZE.json").read_text())
ALLOWED = {"-179", "+199", "+200", "+250", "-110", "-100"}   # owner band/caps, assumed price, odds-conversion constant
ODDS = re.compile(r"(?:^|[^0-9.])([-+](?:1\d\d|[2-9]\d\d|[1-9]\d{3}))\b")


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


class LaneEngineFreeze(unittest.TestCase):
    def test_every_committed_file_matches_its_bundle_hash(self):
        for rel, digest in FREEZE["files_sha256"].items():
            self.assertEqual(sha(HERE / rel), digest, rel)
        self.assertEqual(FREEZE["source_bundle"]["sha256"][:8], "1e289ed9")

    def test_runtime_dependency_already_in_repo_is_the_same_bytes(self):
        for rel, digest in FREEZE["already_in_repo_sha256"].items():
            self.assertEqual(sha(REPO / rel), digest, rel)

    def test_price_bearing_material_is_not_in_the_tree(self):
        excluded = set(FREEZE["excluded_from_public_repo_sha256"].values())
        present = {sha(p) for p in HERE.rglob("*") if p.is_file()}
        self.assertEqual(excluded & present, set())
        self.assertIn(FREEZE["card_of_record_reprice_sha256"], excluded)

    def test_committed_frozen_files_carry_no_price_literal_beyond_band_constants(self):
        for rel in FREEZE["files_sha256"]:
            found = set(ODDS.findall((HERE / rel).read_text()))
            self.assertEqual(found - ALLOWED, set(), rel)

    def test_tree_holds_only_the_frozen_files_and_this_scaffolding(self):
        tree = {str(p.relative_to(HERE)) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(tree - set(FREEZE["files_sha256"]), {"FREEZE.json", "README.md", "test_lane_engine_freeze.py"})


if __name__ == "__main__":
    unittest.main()
