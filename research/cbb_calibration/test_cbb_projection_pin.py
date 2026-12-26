"""SE-D020: Python-version-independent projection dependency-closure pin for frozen models/cbb/sportsedge_cbb_model.py.

Ported cleanly onto main from orphaned PR #663 (whose base #581 closed unmerged), using
ast.get_source_segment instead of version-sensitive ast.dump so the pin is invariant across
Python 3.11 / 3.12 / 3.13, plus exact git blob SHA-1 verification.
PAPER / 0u — research only.
"""
import ast
import hashlib
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "..", "..", "models", "cbb", "sportsedge_cbb_model.py")

EXPECTED_GIT_BLOB_SHA1 = "8bbe83b7a17d184b3521094b40e00be66ba0f852"
PROJECTION_PIN = "c22c02fc8b36608cce433200e043a7b2e603439a9da80cbe7ef4501821eae81a"


def projection_digest(source: str) -> str:
    definitions = {}
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            definitions[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        definitions[name.id] = node
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                definitions[alias.asname or alias.name.split(".")[0]] = node
    pending = {"project_game", "LEAGUE", "SD_MARGIN", "SD_TOTAL", "SD_TT"}
    seen = set()
    selected = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        node = definitions[name]
        seg = ast.get_source_segment(source, node)
        assert seg is not None, f"Missing source segment for {name}"
        selected.add(seg)
        pending.update(
            n.id
            for n in ast.walk(node)
            if isinstance(n, ast.Name)
            and isinstance(n.ctx, ast.Load)
            and n.id in definitions
            and n.id not in seen
        )
    return hashlib.sha256("\n".join(sorted(selected)).encode("utf-8")).hexdigest()


class TestCbbProjectionPin(unittest.TestCase):
    def test_pinned_model_blob_and_projection_closure_unchanged(self):
        raw = open(MODEL_PATH, "rb").read()
        blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
        self.assertEqual(blob, EXPECTED_GIT_BLOB_SHA1)
        data = raw.decode("utf-8")
        self.assertEqual(projection_digest(data), PROJECTION_PIN)
        self.assertEqual(
            projection_digest(data.replace("def stars(ev):", "def stars(ev):\n    # display only")),
            PROJECTION_PIN,
        )
        self.assertNotEqual(projection_digest(data.replace("K_REG = 12.0", "K_REG = 13.0")), PROJECTION_PIN)
        self.assertNotEqual(projection_digest(data.replace("hp - ap", "hp - ap + 1")), PROJECTION_PIN)


if __name__ == "__main__":
    unittest.main()
