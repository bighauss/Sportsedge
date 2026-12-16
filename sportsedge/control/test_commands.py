"""Every Control Center phrase holds or reports. PAPER / 0u. Not a card."""
import ast
import json
import unittest
from pathlib import Path

from sportsedge.control.commands import PHRASES, SPORTS, execute, parse

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "control_center_branch_inventory.json"


class ParseMatches780(unittest.TestCase):
    def test_every_catalog_phrase_and_case_variants(self):
        cases = (
            ("Run it", {"command": "run", "sport": None}),
            ("run it", {"command": "run", "sport": None}),
            ("RUN IT", {"command": "run", "sport": None}),
            ("  Run   it  ", {"command": "run", "sport": None}),
            ("Run it ALL", {"command": "run", "sport": "ALL"}),
            ("run it all", {"command": "run", "sport": "ALL"}),
            ("RUN IT ALL", {"command": "run", "sport": "ALL"}),
            ("  run   it   all ", {"command": "run", "sport": "ALL"}),
            ("Run it NFL", {"command": "run", "sport": "NFL"}),
            ("run it nfl", {"command": "run", "sport": "NFL"}),
            ("RUN IT NFL", {"command": "run", "sport": "NFL"}),
            ("  run   it   cbb ", {"command": "run", "sport": "CBB"}),
            ("Run it CBB", {"command": "run", "sport": "CBB"}),
            ("Run It CfB", {"command": "run", "sport": "CFB"}),
            ("run it mlb", {"command": "run", "sport": "MLB"}),
            ("RUN IT PGA", {"command": "run", "sport": "PGA"}),
            ("Grade it", {"command": "grade"}),
            ("grade it", {"command": "grade"}),
            ("GRADE IT", {"command": "grade"}),
            ("Audit it", {"command": "audit"}),
            ("audit it", {"command": "audit"}),
            ("AUDIT IT", {"command": "audit"}),
            ("Repair it", {"command": "repair"}),
            ("repair it", {"command": "repair"}),
            ("REPAIR IT", {"command": "repair"}),
            ("Show me the final card", {"command": "card"}),
            ("show me the final card", {"command": "card"}),
            ("SHOW ME THE FINAL CARD", {"command": "card"}),
            ("  Show   me   the   final   card  ", {"command": "card"}),
            ("Show me system status", {"command": "status"}),
            ("show me system status", {"command": "status"}),
            ("SHOW ME SYSTEM STATUS", {"command": "status"}),
            ("  show   me   system   status ", {"command": "status"}),
        )
        for phrase, expected in cases:
            self.assertEqual(parse(phrase), expected, phrase)

    def test_unknown_phrases_including_nba_nhl_and_extra_words(self):
        for phrase in (
            "bet the farm",
            "Run it cricket",
            "Run it NBA",
            "Run it NHL",
            "run it nba",
            "RUN IT NHL",
            "run it all sports",
            "Run it NFL now",
            "run it nfl extra",
            "",
            "   ",
            "show me the card",
            "repair",
            "grade",
            "audit",
            "sportsedge run nfl",
            "Run it ALL NFL",
        ):
            self.assertEqual(parse(phrase), {"command": "unknown"}, phrase)
        self.assertNotIn("nba", SPORTS)
        self.assertNotIn("nhl", SPORTS)


class ExecuteHolds(unittest.TestCase):
    def _assert_zero(self, got):
        self.assertEqual(got["official_counted"], 0)
        self.assertEqual(got["approved_stake_u"], 0)
        self.assertIsNone(got["card"])

    def test_every_non_status_phrase_holds_and_writes_nothing(self):
        expected = (
            ("Run it", "SPORT_REQUIRED"),
            ("  run   it  ", "SPORT_REQUIRED"),
            ("Run it ALL", "ALL_NOT_ONE_EXECUTION"),
            ("run it all", "ALL_NOT_ONE_EXECUTION"),
            ("RUN IT ALL", "ALL_NOT_ONE_EXECUTION"),
            ("Run it NFL", "DISPATCH_ON_780"),
            ("run it nfl", "DISPATCH_ON_780"),
            ("RUN IT NFL", "DISPATCH_ON_780"),
            ("  run   it   cbb ", "DISPATCH_ON_780"),
            ("Run it CBB", "DISPATCH_ON_780"),
            ("Run It CfB", "DISPATCH_ON_780"),
            ("run it mlb", "DISPATCH_ON_780"),
            ("RUN IT PGA", "DISPATCH_ON_780"),
            ("Grade it", "GRADER_NOT_WIRED"),
            ("GRADE IT", "GRADER_NOT_WIRED"),
            ("Audit it", "AUDIT_NOT_WIRED"),
            ("AuDiT iT", "AUDIT_NOT_WIRED"),
            ("Repair it", "REPAIR_NOT_AUTHORIZED"),
            ("REPAIR IT", "REPAIR_NOT_AUTHORIZED"),
            ("Show me the final card", "NO_CERTIFIED_CARD"),
            ("SHOW ME THE FINAL CARD", "NO_CERTIFIED_CARD"),
            ("bet the farm", "UNKNOWN_COMMAND"),
            ("Run it cricket", "UNKNOWN_COMMAND"),
            ("Run it NBA", "UNKNOWN_COMMAND"),
            ("Run it NHL", "UNKNOWN_COMMAND"),
            ("", "UNKNOWN_COMMAND"),
        )
        for phrase, reason in expected:
            got = execute(phrase)
            self.assertEqual(got["status"], "HOLD", phrase)
            self.assertEqual(got["hold_reasons"], [reason], phrase)
            self.assertFalse(got["persisted"], phrase)
            self._assert_zero(got)

    def test_single_sport_with_pins_still_holds_for_780(self):
        secret = "DK-PRIVATE-LINE-DO-NOT-STORE-+110"
        got = execute(
            "Run it NFL",
            model_sha256="a" * 64,
            odds_snapshot_sha256="b" * 64,
            inputs_sha256="c" * 64,
            seed=0,
            odds_bytes=secret.encode(),
            inputs_bytes=b"{}",
            registry_dir="/tmp/not-a-registry",
            agent_id="grok-build",
            agent_token="not-a-real-token",
            code_sha256="d" * 64,
            commit_sha="e" * 40,
        )
        self.assertEqual(got["status"], "HOLD")
        self.assertEqual(got["hold_reasons"], ["DISPATCH_ON_780"])
        self.assertFalse(got["persisted"])
        self._assert_zero(got)
        self.assertNotIn(secret, json.dumps(got))
        self.assertNotIn("not-a-real-token", json.dumps(got))

    def test_status_is_not_a_certification_or_a_card(self):
        for phrase in ("Show me system status", "SHOW ME SYSTEM STATUS", "  show   me   system   status "):
            got = execute(phrase)
            self.assertEqual(got["status"], "REPORT", phrase)
            self.assertFalse(got["certified"])
            self.assertFalse(got["live_execution"])
            self._assert_zero(got)
            self.assertEqual(list(got["commands"]), list(PHRASES))
            self.assertIn("run it all", got["commands"])
            self.assertNotIn("run it nba", got["commands"])

    def test_module_does_not_import_or_shell(self):
        source = (ROOT / "sportsedge" / "control" / "commands.py").read_text()
        tree = ast.parse(source)
        imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])
        self.assertNotIn("subprocess", source)
        self.assertNotIn("os.system", source)
        self.assertNotIn("sportsedge.runit", source)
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
