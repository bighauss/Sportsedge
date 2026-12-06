"""Synthetic tests only."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trends as T


def g(season, week, h, a, hs, as_, spread, total_line, div="0", hr="7", ar="7", day="2020-09-13"):
    return dict(game_id=f"{season}_{week}_{a}_{h}", season=str(season), week=str(week), gameday=day,
                game_type="REG", home_team=h, away_team=a, result=str(hs - as_), total=str(hs + as_),
                spread_line=str(spread), total_line=str(total_line), home_spread_odds="-110",
                away_spread_odds="-110", under_odds="-110", div_game=div, home_rest=hr, away_rest=ar)


class Rules(unittest.TestCase):
    def test_home_dog_and_push(self):
        b = {t: y for t, _, y, _ in T.bets([g(2020, 1, "A", "B", 20, 21, -3, 40)])}
        self.assertEqual(b["T1"], 1)            # home lost by 1 as 3-pt dog -> covers
        b = {t: y for t, _, y, _ in T.bets([g(2020, 1, "A", "B", 20, 23, -3, 43)])}
        self.assertIsNone(b["T1"])              # push
        self.assertIsNone(b["T8"])              # total push

    def test_prev_cover_point_in_time(self):
        gs = [g(2020, 1, "A", "B", 40, 10, 3, 40), g(2020, 2, "A", "C", 20, 10, 3, 40)]
        b = [(t, r["week"], y) for t, r, y, _ in T.bets(gs) if t == "T5"]
        self.assertEqual(b, [("T5", "2", 0)])   # week 1 not eligible; week 2 bet against A (A covered) -> loss
        gs[1]["season"] = "2021"
        self.assertEqual([t for t, *_ in T.bets(gs) if t == "T5"], [])   # does not cross seasons

    def test_bye_dog_and_short_rest(self):
        b = {t: y for t, _, y, _ in T.bets([g(2020, 5, "A", "B", 10, 14, 3, 40, ar="14")])}
        self.assertEqual(b["T2"], 1)            # away dog off bye covered
        b = {t: y for t, _, y, _ in T.bets([g(2020, 5, "A", "B", 24, 14, 3, 40, ar="4")])}
        self.assertEqual(b["T4"], 1)

    def test_summary_and_gate(self):
        rows = [(f"w{i // 25}", 1 if i % 10 < 6 else 0, "-110") for i in range(3000)]
        s = T.summarize(rows)
        self.assertAlmostEqual(s["win_rate"], 0.6)
        self.assertLess(s["p_two_sided"], T.ALPHA)
        self.assertAlmostEqual(s["roi_listed_odds"], 0.6 * 100 / 110 - 0.4, places=4)

    def test_constants(self):
        self.assertEqual((T.K, T.ALPHA), (8, 0.00625))


if __name__ == "__main__":
    unittest.main()
