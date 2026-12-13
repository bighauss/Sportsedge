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

    def test_nfl_owner_excluded_pregame_families_are_explicit(self):
        expected = {"First drive outcome", "Drive result", "Drive yards", "Next score",
                    "Next touchdown", "Next play result", "Longest fourth-down conversion"}
        nfl = [r for r in self.rows if r["sport"] == "NFL"]
        excluded = [r for r in nfl if r["status"] == "OWNER_EXCLUDED"]
        self.assertEqual({r["family"] for r in excluded}, expected)
        self.assertTrue(all(r["section"] == "team, drive and play" and not r["model"]
                            and "pregame" in r["note"] for r in excluded))
        self.assertEqual(len(nfl), 118)
        self.assertEqual(next(r["status"] for r in nfl if r["family"] == "Longest scoring play"), "NO_MODEL")

    def test_nothing_claims_validated(self):
        self.assertEqual([r for r in self.rows if r["status"] == "VALIDATED"], [])
        self.assertTrue(all(r["model"] for r in self.rows if r["status"] in ("SUPPORTED", "RESEARCH_ONLY")))


if __name__ == "__main__":
    unittest.main()
