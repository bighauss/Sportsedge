"""One prop window: P2S-1 intake -> frozen runner (validated, experimental, leans) -> paired P2S-1 rows. PAPER/0u."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "nfl"))
import p2s_window as W      # noqa: E402
import runit_ledger as L    # noqa: E402

GAME = dict(book="DK", away="PIT", home="JAX", spread=-6.5, sp_a=-110, sp_h=-110, total=42.5, o=-110, u=-110,
            ml_a=220, ml_h=-270, h1_spread=-3.5, h1_a=-110, h1_h=-110, h1_total=21.5, h1_o=-110, h1_u=-110,
            h1_ml_a=180, h1_ml_h=-220)
BASE = {"PIT@JAX": {"away_pts": 18.0, "home_pts": 24.0, "source": "test", "ratings_half_present": True}}
PROPS = ("player,team,game,market,line,over_price,under_price,capture_time_ct,book\n"
         "Jaylen Warren,PIT,PIT @ JAX,Rushing Yards,54.5,-115,-105,2026-12-13 10:05,DK\n"
         "Mason Rudolph,PIT,PIT @ JAX,Passing Attempts,30.5,-110,-110,2026-12-13 10:05,DK\n").encode()


class Window(unittest.TestCase):
    def test_window_runs_cards_and_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "w"
            res = W.window({"games": [GAME], "props": [{"book": "DK", "file": "8.03.40", "game": ["PIT", "JAX"],
                                                         "player": "old ladder", "line": 50, "odds": -150}]},
                           PROPS, BASE, {"PIT@JAX": "2026-12-14T01:15:00Z"}, "2026-12-13T16:10:00Z", out)
            man = json.loads((out / "manifest.json").read_text())
            self.assertEqual(man["ledger_rows"], 12 + 1)              # ladder props replaced by the two-sided file
            pr = [json.loads(l) for l in (out / "p2s_paired.jsonl").read_text().splitlines()]
            self.assertEqual(len(pr), 1)
            self.assertAlmostEqual(pr[0]["challenger"]["market_p"], L.nv(-115, -105)[0])
            self.assertAlmostEqual(pr[0]["frozen"]["market_p"], min(.97, L.imp(-115) / L.ONE_SIDED_VIG))
            self.assertEqual(res["intake"]["no_model"], {"Passing Attempts": 1})
            self.assertTrue((out / "experimental_card.json").exists())
            self.assertEqual(oct((out / "p2s_paired.jsonl").stat().st_mode & 0o777), "0o600")

    def test_evening_eastern_run_keeps_tonights_kickoff(self):
        # 00:30Z on Dec 14 is 7:30 pm ET on Dec 13: the 8:15 pm game is still to come.
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "games.csv"
            p.write_text("gameday,gametime,away_team,home_team,away_score\n2026-12-13,20:15,PIT,JAX,\n")
            want = {"PIT@JAX": "2026-12-14T01:15:00Z"}
            self.assertEqual(W.kickoffs_from_history(p, "2026-12-13T16:10:00Z"), want)
            self.assertEqual(W.kickoffs_from_history(p, "2026-12-14T00:30:00Z"), want)
            self.assertEqual(W.kickoffs_from_history(p, "2026-12-14T05:30:00Z"), {})


if __name__ == "__main__":
    unittest.main()
