"""NFL workspace challengers are frozen as received (FREEZE.json). PAPER/0u."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FREEZE = json.loads((HERE / "FREEZE.json").read_text())


def violations(root, files):
    out = []
    for rel, digest in sorted(files.items()):
        p = root / rel
        if not p.is_file():
            out.append("FROZEN_FILE_MISSING:" + rel)
        elif hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            out.append("FROZEN_FILE_CHANGED:" + rel)
    return out


class ChallengerFreeze(unittest.TestCase):
    def test_every_frozen_file_matches_its_bundle_hash(self):
        self.assertEqual(violations(HERE, FREEZE["files_sha256"]), [])
        self.assertEqual(FREEZE["source_bundle"]["sha256"][:8], "ff14edbc")

    def test_tampered_or_missing_file_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_bytes(b"x = 1\n")
            files = {"a.py": hashlib.sha256(b"x = 1\n").hexdigest(), "b.py": "0" * 64}
            self.assertEqual(violations(root, files), ["FROZEN_FILE_MISSING:b.py"])
            (root / "a.py").write_bytes(b"x = 2\n")
            self.assertIn("FROZEN_FILE_CHANGED:a.py", violations(root, files))

    def test_excluded_private_material_is_not_in_the_tree(self):
        excluded = set(FREEZE["excluded_from_public_repo_sha256"].values())
        present = {hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.rglob("*") if p.is_file()}
        self.assertEqual(excluded & present, set())
        self.assertFalse((HERE / "n2_ngs" / "prop_history_20261206").exists())

if __name__ == "__main__":
    unittest.main()
