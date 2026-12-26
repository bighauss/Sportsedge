"""Keep set is a recommendation. PAPER / 0u. No network."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "control_center_branch_inventory.json"
DECISION = ROOT / "docs" / "control_center_consolidation.json"


class ConsolidationDecision(unittest.TestCase):
    def test_keep_and_redundant_are_inventoried_and_disjoint(self):
        inventory = json.loads(INVENTORY.read_text())
        decision = json.loads(DECISION.read_text())
        self.assertEqual(inventory["count"], 34)
        self.assertEqual(len(inventory["branches"]), 34)
        self.assertEqual(decision["inventoried"], 34)
        inventoried = {row["sha"] for row in inventory["branches"]}
        self.assertEqual(len(inventoried), 34)

        keep = []
        redundant = []
        for cluster in decision["clusters"]:
            keep.append(cluster["keep"]["sha"])
            redundant.extend(row["sha"] for row in cluster["redundant_ancestors"])
        separate = [row["sha"] for row in decision["separate"]]

        self.assertTrue(set(keep) <= inventoried)
        self.assertTrue(set(redundant) <= inventoried)
        self.assertTrue(set(separate) <= inventoried)
        self.assertEqual(set(keep) & set(redundant), set())
        self.assertEqual(set(keep) | set(redundant) | set(separate), inventoried)
        self.assertEqual(decision["keep_count"], len(set(keep)))
        self.assertEqual(decision["redundant_count"], len(set(redundant)))
        self.assertEqual(decision["separate_count"], len(set(separate)))


if __name__ == "__main__":
    unittest.main()
