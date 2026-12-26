"""Read-only check: the console status page matches the operational record."""

import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGE = ROOT / "web" / "console" / "status.html"
RECORD = ROOT / "web" / "console" / "status.json"
LOADER = ROOT / "web" / "console" / "status.js"

REQUIRED = (
    "certified",
    "false",
    "live_execution",
    "official_counted",
    "approved_stake_u",
    "No final card is available.",
    "Run it",
    "Run it ALL",
    "Run it NFL/CBB/CFB/MLB/PGA",
    "Grade it",
    "Audit it",
    "Repair it",
    "Show me the final card",
    "Show me system status",
)

FRAGMENTS = (
    'href="./index.html#view-markets"',
    'href="./index.html#view-sources"',
    'href="./index.html#view-toolkit"',
)

COMMANDS = (
    "Run it",
    "Run it ALL",
    "Run it NFL/CBB/CFB/MLB/PGA",
    "Run it NFL",
    "Run it CBB",
    "Run it CFB",
    "Run it MLB",
    "Run it PGA",
    "Grade it",
    "Audit it",
    "Repair it",
    "Show me the final card",
    "Show me system status",
)


class ConsoleStatusPageTests(unittest.TestCase):
    def test_status_page_is_uncertified_and_has_no_sample_price(self):
        text = PAGE.read_text(encoding="utf-8")
        record_text = RECORD.read_text(encoding="utf-8")
        record = json.loads(record_text)
        loader = LOADER.read_text(encoding="utf-8")
        for needle in REQUIRED:
            self.assertIn(needle, text)
        self.assertIn("certified: false", text)
        self.assertIn("live_execution: false", text)
        self.assertIn('data-status-record="./status.json"', text)
        self.assertIn('src="./status.js"', text)
        self.assertIn("fetch('./status.json'", loader)
        self.assertIs(record["certified"], False)
        self.assertIs(record["live_execution"], False)
        self.assertEqual(record["official_counted"], 0)
        self.assertEqual(record["approved_stake_u"], 0)
        self.assertIs(record["merge_pause"], True)
        self.assertIsNone(record["final_card"])
        self.assertEqual(record["source"], "web/console/status.json")
        self.assertEqual(tuple(record["commands"]), COMMANDS)
        for command in record["commands"]:
            self.assertIn(command, text)
            self.assertNotIn("NBA", command)
            self.assertNotIn("NHL", command)
        for href in FRAGMENTS:
            self.assertIn(href, text)
        visible = text + record_text + loader
        self.assertNotIn("-110", visible)
        self.assertNotIn("Run it NBA", visible)
        self.assertNotIn("Run it NHL", visible)


if __name__ == "__main__":
    unittest.main()
