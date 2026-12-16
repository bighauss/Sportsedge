"""Read-only check: the console status page is uncertified and has no sample price."""

import pathlib
import unittest

PAGE = pathlib.Path(__file__).resolve().parents[1] / "web" / "console" / "status.html"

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


class ConsoleStatusPageTests(unittest.TestCase):
    def test_status_page_is_uncertified_and_has_no_sample_price(self):
        text = PAGE.read_text(encoding="utf-8")
        for needle in REQUIRED:
            self.assertIn(needle, text)
        self.assertIn("certified: false", text)
        self.assertIn("live_execution: false", text)
        self.assertNotIn("-110", text)
        self.assertNotIn("Run it NBA", text)
        self.assertNotIn("Run it NHL", text)


if __name__ == "__main__":
    unittest.main()
