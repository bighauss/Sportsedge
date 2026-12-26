"""Status-page fragments open the named console view. Unknown hashes stay on Overview."""

import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / "web" / "console" / "app.js"
STATUS = ROOT / "web" / "console" / "status.html"


class ConsoleFragmentNavTests(unittest.TestCase):
    def test_status_links_target_the_three_known_fragments(self):
        text = STATUS.read_text(encoding="utf-8")
        for href in (
            'href="./index.html#view-markets"',
            'href="./index.html#view-sources"',
            'href="./index.html#view-toolkit"',
        ):
            self.assertIn(href, text)

    def test_startup_and_hashchange_use_tab_from_hash(self):
        source = APP.read_text(encoding="utf-8")
        self.assertIn("navigate(tabFromHash(window.location.hash))", source)
        self.assertIn("addEventListener('hashchange'", source)
        self.assertIn("navigate(tabFromHash(window.location.hash))", source)
        match = re.search(r"function tabFromHash\(hash\) \{.*?\n  \}", source, re.S)
        self.assertIsNotNone(match)
        script = match.group(0) + """
const cases = [
  ['#view-markets', 'markets'],
  ['#view-sources', 'sources'],
  ['#view-toolkit', 'toolkit'],
  ['#view-overview', 'overview'],
  ['#markets', 'markets'],
  ['', 'overview'],
  ['#', 'overview'],
  ['#nope', 'overview'],
  ['#view-bets', 'overview'],
  [null, 'overview']
];
for (const [hash, expected] of cases) {
  const got = tabFromHash(hash);
  if (got !== expected) {
    console.error(JSON.stringify(hash), got, expected);
    process.exit(1);
  }
}
"""
        run = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr + run.stdout)


if __name__ == "__main__":
    unittest.main()
