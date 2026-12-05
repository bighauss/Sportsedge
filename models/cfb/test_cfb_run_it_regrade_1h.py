"""1H rows: missing half scores must not block a later grade (synthetic; not model validation).

Repro from #57 (ChatGPT 2026-12-05 audit): a final without line scores wrote a permanent
NO_HALF_SCORES entry and a later complete final returned already_graded, so the 1H row was never
settled. The latest entry per (card, row) must be authoritative and evaluation must count it once.
"""
import datetime as dt, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from models.cfb import cfb_ledger as ledger
from models.cfb import cfb_run_it_grade as G
from models.cfb.test_cfb_run_it_grade import seed, FINALS, PLAYERS, NOW


def h1(p):
    return [e for e in ledger.verify(p) if e["type"] == "GAME_GRADED" and e["market"] == "1H Total"]


class FirstHalfRegrade(unittest.TestCase):
    def test_missing_half_scores_then_complete_final_grades_1h(self):
        no_halves = {k: v for k, v in FINALS[0].items() if k not in ("homeLineScores", "awayLineScores")}
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            first = G.grade(p, [no_halves, FINALS[1]], PLAYERS, [], now=NOW)
            self.assertEqual(first["ungraded:NO_HALF_SCORES"], 1)
            again = G.grade(p, [no_halves, FINALS[1]], PLAYERS, [], now=NOW + dt.timedelta(minutes=1))
            self.assertEqual(len(h1(p)), 1)                       # same reason: not re-appended
            second = G.grade(p, FINALS, PLAYERS, [], now=NOW + dt.timedelta(minutes=2))
            self.assertEqual(second["graded"], 1)                 # 1H only; other rows already graded
            self.assertEqual([e["result"] for e in h1(p)], [None, "W"])   # 1H = 7+3=10 vs 17.5 Under
            self.assertAlmostEqual(h1(p)[-1]["paper_units_1u"], 100 / 108)
            rep = G.evaluate(p)
            self.assertEqual(rep["graded_rows"], 6)
            self.assertEqual(rep["ungraded"], {})


if __name__ == "__main__":
    unittest.main()
