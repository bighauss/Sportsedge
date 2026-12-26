"""Rusty Bill run 20261225, repair R1 — kickoffs_from_history must include only
kickoffs strictly AFTER the as-of instant.

Defect (Cluster B, Audit 10): the filter compared nflverse `gameday` (an Eastern
date) to `asof_utc[:10]` (a UTC date slice) and never compared the kickoff time
itself, so a game that kicked off earlier the same day (score not yet in the
history file) was returned as a future kickoff — the same defect family as the
Dec 25 evening-inputs Eastern-date fix in the NFL game runner. PAPER/0u.
"""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "nfl"))
import p2s_window as W  # noqa: E402

ASOF = "2026-12-13T18:00:00Z"  # 13:00 Eastern, Dec 13 2026

ROWS = [
    # kicked off 12:00 ET (17:00Z), BEFORE asof, no score yet -> must be excluded
    dict(gameday="2026-12-13", gametime="12:00", away_team="AAA", home_team="BBB", away_score=""),
    # kicks off 16:25 ET (21:25Z), after asof -> included
    dict(gameday="2026-12-13", gametime="16:25", away_team="CCC", home_team="DDD", away_score=""),
    # next day 20:15 ET -> included
    dict(gameday="2026-12-14", gametime="20:15", away_team="EEE", home_team="FFF", away_score=""),
    # already scored -> excluded either way
    dict(gameday="2026-12-13", gametime="20:20", away_team="GGG", home_team="HHH", away_score="17"),
]


class KickoffGuard(unittest.TestCase):
    def _history(self, d):
        p = Path(d) / "games.csv"
        with p.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(ROWS[0]))
            w.writeheader()
            w.writerows(ROWS)
        return p

    def test_only_future_unscored_kickoffs_returned(self):
        with tempfile.TemporaryDirectory() as d:
            out = W.kickoffs_from_history(self._history(d), ASOF)
        self.assertNotIn("AAA@BBB", out)   # already kicked off: the defect case
        self.assertIn("CCC@DDD", out)
        self.assertIn("EEE@FFF", out)
        self.assertNotIn("GGG@HHH", out)
        self.assertEqual(out["CCC@DDD"], "2026-12-13T21:25:00Z")


if __name__ == "__main__":
    unittest.main()
