"""Synthetic JS->Python shared bootstrap boundary check; no real inputs."""
import csv
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("node"), "Node unavailable")
class MarginBootstrap(unittest.TestCase):
    def test_four_and_five_week_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "games.csv"
            for weeks in (4, 5):
                with path.open("w", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow("date,season,home_team,away_team,home_points,away_points,total_points,point_diff,winner,neutral_site,postseason".split(","))
                    for year, count in ((2020, 2), (2021, 2), (2022, weeks)):
                        for i in range(count):
                            writer.writerow([f"{year}-09-{1 + 7*i:02}", year, "A", "B", 30, 20, 50, 10, "A", "False", "False"])
                result = json.loads(subprocess.check_output(["node", str(Path(__file__).with_name("cfb_margin_baseline.mjs")), str(path)]))
                meta = result["bootstrap"]
                self.assertEqual((meta["blocks"], meta["block_unit"], meta["seed"]), (weeks, "week", 98765))
                self.assertEqual(result["improvement95"] is None, weeks < 5)


if __name__ == "__main__":
    unittest.main()
