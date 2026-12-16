"""Phrase catalog only. The parser lives on draft #780. PAPER / 0u."""
import ast
import json
import unittest
from pathlib import Path

from sportsedge.control.commands import IMPLEMENTATION, PHRASES

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "control_center_branch_inventory.json"
SOURCE = ROOT / "sportsedge" / "control" / "commands.py"


class Catalog(unittest.TestCase):
    def test_phrases_are_the_one_list_and_exclude_nba_nhl(self):
        self.assertEqual(PHRASES, (
            "run it",
            "run it all",
            "run it nfl",
            "run it cbb",
            "run it cfb",
            "run it mlb",
            "run it pga",
            "grade it",
            "audit it",
            "repair it",
            "show me the final card",
            "show me system status",
        ))
        self.assertNotIn("run it nba", PHRASES)
        self.assertNotIn("run it nhl", PHRASES)

    def test_implementation_names_780_and_this_file_does_not_parse(self):
        self.assertEqual(IMPLEMENTATION, "sportsedge.runit.command")
        source = SOURCE.read_text()
        tree = ast.parse(source)
        imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])
        defined = [
            node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        self.assertNotIn("parse", defined)
        self.assertNotIn("execute", defined)
        self.assertNotIn("subprocess", source)
        self.assertNotIn("os.system", source)
        self.assertNotIn("Popen", source)
        called = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name):
                    called.append(func.id)
                elif isinstance(func, ast.Attribute):
                    called.append(func.attr)
        for banned in ("system", "popen", "Popen", "check_output", "check_call", "exec", "eval", "open"):
            self.assertNotIn(banned, called)


class BranchInventory(unittest.TestCase):
    def test_thirty_four_unmerged_inputs(self):
        doc = json.loads(INVENTORY.read_text())
        self.assertEqual(doc["count"], 34)
        self.assertEqual(len(doc["branches"]), 34)
        self.assertIn("unmerged", doc["role"])
        names = []
        shas = []
        for row in doc["branches"]:
            self.assertEqual(set(row), {"name", "sha", "note"})
            self.assertIn("control-center", row["name"])
            self.assertRegex(row["sha"], r"^[0-9a-f]{40}$")
            self.assertTrue(row["note"])
            self.assertNotIn("\n", row["note"])
            names.append(row["name"])
            shas.append(row["sha"])
        self.assertEqual(len(set(names)), 34)
        self.assertEqual(names, sorted(names))


if __name__ == "__main__":
    unittest.main()
