"""Adversarial regressions for freeze, settle and scorecard. Invented rows only."""
import csv, json, os, sys, tempfile, unittest
from datetime import datetime, timezone

NFL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, NFL)
import freeze, scorecard, settle  # noqa: E402

FINALS = {"away": "CIN", "home": "WAS", "away_score": 27, "home_score": 24}
FIELDS = ["game", "market", "pick", "player", "line", "price"]


class Round2(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.write("board.csv", [["a"]])
        self.write("picks.csv", [FIELDS, ["CIN@WAS", "ml", "CIN", "", "", "-110"]])
        with open(self.at("p.json"), "w") as f:
            json.dump({}, f)

    def at(self, *p):
        return os.path.join(self.t, *p)

    def write(self, name, rows):
        with open(self.at(name), "w", newline="") as f:
            csv.writer(f).writerows(rows)

    def freeze(self, start, runs="runs", now=datetime(2026, 11, 24, 2, 0, tzinfo=timezone.utc)):
        return freeze.freeze("CIN@WAS", self.at("board.csv"), self.at("p.json"), {"challenger": self.at("picks.csv")},
                             start_utc=start, runs_dir=self.at(runs), now=now)

    def pregame(self, i, start):
        with open(os.path.join(self.freeze(start, f"r{i}"), "manifest.json")) as f:
            return json.load(f)["pregame"]

    def test_pregame_compares_instants_not_text(self):
        """Frozen at 02:00Z. Text order called a 01:00Z start written as 03:00+02:00 pregame, and any word too."""
        starts = [("2026-11-24T01:15:00Z", False), ("2026-11-24T03:00:00+02:00", False), ("2026-11-23T20:15:00-05:00", False),
                  ("tomorrow", False), ("2026-11-24T08:00:00", False), ("2026-11-24T02:00:00Z", False),
                  ("2026-11-24T02:15:00Z", True), ("2026-11-23T21:15:00-05:00", True)]
        self.assertEqual([self.pregame(i, s) for i, (s, _) in enumerate(starts)], [ok for _, ok in starts])

    def test_numbers_that_are_not_numbers_never_settle(self):
        nan = float("nan")
        g = lambda f=FINALS, stats=None, **row: settle.grade_row(dict(dict(market="total", pick="under", line="50.5", price="-110"), **row), f, stats or {})[0]  # noqa: E731
        self.assertEqual(g(), "L")
        for bad in (nan, float("inf"), None, "", True, -3, 20.5, "abc"):
            self.assertEqual(g(dict(FINALS, away_score=bad)), "NG", bad)
            self.assertEqual(g(dict(FINALS, periods={"1H": [bad, 7]}), market="1H_total"), "NG", bad)
        self.assertEqual(g(line="nan"), "NG")
        self.assertEqual(g(line="inf"), "NG")
        self.assertEqual(g(market="prop_rec_yds", player="A", stats={("a", "rec_yds"): nan}), "NG")
        self.assertEqual(g(market="spread", pick=""), "NG")
        self.assertEqual(g(dict(FINALS, away_score="27")), "L")                # numeric text is how a hand-made file has it

    def test_a_run_frozen_after_kickoff_is_not_in_the_record(self):
        for i, start in enumerate(("2026-11-24T01:15:00Z", "2026-11-24T05:15:00Z")):
            rd = self.freeze(start, now=datetime(2026, 11, 24, 2, i, tzinfo=timezone.utc))
            settle.settle(rd, FINALS, "box", settle_dir=self.at("s"))
        md = scorecard.build(scorecard.load_week("2026-11-24", "2026-11-24", self.at("runs"), self.at("s")))
        self.assertIn("All: 1-0-0", md)
        self.assertIn("NOT PREGAME", md)


if __name__ == "__main__":
    unittest.main()
