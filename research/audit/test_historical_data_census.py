import json
import tempfile
import unittest
from pathlib import Path

from historical_data_census import census


class CensusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_census(self, files, datasets=None):
        for name, content in files.items():
            (self.root / name).write_text(content, encoding="utf-8")
        if datasets is None:
            datasets = [{"sport": "CBB", "kind": "player_game", "source": "fixture",
                         "files": list(files), "key": ["game", "player"],
                         "season": "season", "player": "player"}]
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"datasets": datasets}), encoding="utf-8")
        return census(manifest)

    def test_partition_deduplication_and_players(self):
        result = self.run_census({"a.csv": "game,player,season\ng1,p1,2025\ng1,p2,2025\n",
                                  "b.csv": "game,player,season\ng1,p1,2025\ng2,p1,2026\n"})
        row = result["datasets"][0]
        self.assertEqual((row["rows"], row["unique_keys"], row["duplicates"], row["unique_players"]),
                         (4, 3, 1, 2))
        self.assertEqual(row["by_season"], {"2025": 2, "2026": 1})
        self.assertEqual(row["status"], "COUNTED")
        self.assertFalse(result["wager_eligible"])
        self.assertFalse(row["pit_verified"])
        self.assertEqual(len(result["missing"]), 14)

    def test_conflict_and_blank_key(self):
        result = self.run_census({"a.csv": "game,player,season,points\ng1,p1,2025,10\ng1,p1,2025,11\ng2,,2025,7\n"})
        row = result["datasets"][0]
        self.assertEqual((row["conflicting_duplicate_rows"], row["invalid_rows"]), (1, 1))
        self.assertEqual(row["status"], "REVIEW_REQUIRED")

    def test_empty_data(self):
        row = self.run_census({"a.csv": "game,player,season\n"})["datasets"][0]
        self.assertEqual(row["status"], "REVIEW_REQUIRED")

    def test_duplicate_partition(self):
        with self.assertRaisesRegex(ValueError, "duplicate partition"):
            self.run_census({"a.csv": "game,player,season\ng1,p1,2025\n",
                             "b.csv": "game,player,season\ng1,p1,2025\n"})

    def test_missing_header(self):
        with self.assertRaisesRegex(ValueError, "headers"):
            self.run_census({"a.csv": "game,season\ng1,2025\n"})

    def test_no_cross_provider_pooling(self):
        sources = [{"sport": "CBB", "kind": "game", "source": provider,
                    "files": ["a.csv"], "key": ["game"], "season": "season"}
                   for provider in ("one", "two")]
        result = self.run_census({"a.csv": "game,season\ng1,2025\n"}, sources)
        self.assertEqual([x["unique_keys"] for x in result["datasets"]], [1, 1])
        self.assertNotIn("total_unique_games", result)

    def test_empty_manifest_exposes_all_missing(self):
        result = self.run_census({}, [])
        self.assertEqual(len(result["missing"]), 15)
        self.assertFalse(result["source_authentication"])


if __name__ == "__main__":
    unittest.main()
