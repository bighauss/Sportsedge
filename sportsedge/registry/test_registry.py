import csv, sys, tempfile, unittest
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_registry as B

HERE = Path(__file__).resolve().parent


class Registry(unittest.TestCase):
    def setUp(self):
        self.rows = list(csv.DictReader(open(HERE / "market_registry.csv")))

    def test_committed_csv_matches_builder(self):
        with tempfile.TemporaryDirectory() as d:
            B.write(Path(d) / "r.csv")
            self.assertEqual((Path(d) / "r.csv").read_text(), (HERE / "market_registry.csv").read_text())

    def test_every_family_has_one_known_status(self):
        keys = Counter((r["sport"], r["section"], r["family"]) for r in self.rows)
        self.assertEqual([k for k, n in keys.items() if n > 1], [])
        self.assertTrue(all(r["status"] in B.STATUSES for r in self.rows))
        self.assertEqual({r["sport"] for r in self.rows}, {"NFL", "CFB", "CBB", "MLB", "PGA"})

    def test_state_overrides_name_real_families(self):
        fams = {(r["sport"], r["section"], r["family"]) for r in self.rows}
        self.assertEqual([k for k in B.STATE if k not in fams], [])

    def test_known_runner_capabilities_are_not_confused_with_policy_or_capture(self):
        registry = {(r["sport"], r["section"], r["family"]): r for r in self.rows}
        for family in ("Alternate spreads", "Alternate totals", "Alternate team totals"):
            self.assertEqual(registry["CBB", "first half", family]["status"], "NO_MODEL")
        for family in ("Alternate spread", "Alternate total"):
            self.assertEqual(registry["CFB", "game and period", family]["status"], "NO_MODEL")
        self.assertEqual(registry["CFB", "game and period", "First-half team totals"]["status"],
                         "NOT_CAPTURED")
        self.assertEqual(registry["CFB", "game and period", "Team totals"]["status"], "SUPPORTED")
        self.assertEqual(registry["NFL", "touchdown", "First team touchdown"]["status"], "RESEARCH_ONLY")
        self.assertEqual(registry["NFL", "touchdown", "First touchdown"]["status"], "NO_MODEL")

    def test_nothing_claims_validated(self):
        self.assertEqual([r for r in self.rows if r["status"] == "VALIDATED"], [])
        self.assertTrue(all(r["model"] for r in self.rows if r["status"] in ("SUPPORTED", "RESEARCH_ONLY")))


if __name__ == "__main__":
    unittest.main()
