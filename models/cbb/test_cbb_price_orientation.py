"""Home/away prices must agree on the board route and the side-column route.

PAPER / 0u. Totals stay withheld until that board order is verified.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cbb_run_it as R
import sportsedge_cbb_quote_challenger as Q

SLATE = [{"game_id": "synthetic", "_home": "Belmont", "_away": "St. Bonaventure",
          "tipoff_utc": "2026-11-25T15:00:00Z"}]
COMMON = dict(sport="CBB", home="Belmont", away="Saint Bonaventure",
              dk_event_id="35083406", tip_utc="2026-11-25T15:00:00Z",
              captured_utc="2026-11-25T11:34:00Z", period="FG")


class Orientation(unittest.TestCase):
    def test_asymmetric_moneyline_keeps_home_on_price_a_and_the_side_column(self):
        board = dict(COMMON, market="ML", line="", price_a="-150", price_b="+130")
        quotes, holds = R.board_quotes([board], SLATE, COMMON["captured_utc"])
        self.assertEqual(holds, [])
        self.assertEqual((quotes[0]["price_a"], quotes[0]["price_b"]), ("-150", "+130"))

        home = {"game_id": "synthetic", "market": "ml", "side": "home", "line": "",
                "price_american": "-150"}
        away = {"game_id": "synthetic", "market": "ml", "side": "away", "line": "",
                "price_american": "+130"}
        self.assertEqual(Q.captured_opposite(home, [home, away]), "+130")
        self.assertEqual(Q.captured_opposite(away, [home, away]), "-150")

        swapped = dict(board, price_a="+130", price_b="-150")
        swapped_quotes, _ = R.board_quotes([swapped], SLATE, COMMON["captured_utc"])
        self.assertNotEqual(swapped_quotes[0]["price_a"], quotes[0]["price_a"])

    def test_spread_and_moneyline_must_name_the_same_favorite(self):
        spread = dict(COMMON, market="SPREAD", line="-3.5", price_a="-110", price_b="-110")
        home_fav = dict(COMMON, market="ML", line="", price_a="-150", price_b="+130")
        quotes, holds = R.board_quotes([spread, home_fav], SLATE, COMMON["captured_utc"])
        self.assertEqual(holds, [])
        by_market = {q["market"]: q for q in quotes}
        self.assertEqual(set(by_market), {"moneyline", "spread"})
        self.assertEqual(by_market["spread"]["price_a"], "-110")
        self.assertEqual(by_market["moneyline"]["price_a"], "-150")

        away_fav = dict(home_fav, price_a="+130", price_b="-150")
        quotes, holds = R.board_quotes([spread, away_fav], SLATE, COMMON["captured_utc"])
        self.assertEqual(quotes, [])
        self.assertEqual(sorted(row[1] for row in holds), ["ML", "SPREAD"])
        self.assertTrue(all("ORIENTATION_HOME_AWAY" in row[2] for row in holds))

        dog_spread = dict(spread, line="3.5")
        quotes, holds = R.board_quotes([dog_spread, away_fav], SLATE, COMMON["captured_utc"])
        self.assertEqual(holds, [])
        self.assertEqual(sorted(q["market"] for q in quotes), ["moneyline", "spread"])

    def test_asymmetric_total_stays_withheld(self):
        board = dict(COMMON, market="TOTAL", line="137.5", price_a="-112", price_b="-108")
        quotes, holds = R.board_quotes([board], SLATE, COMMON["captured_utc"])
        self.assertEqual(quotes, [])
        self.assertIn("over/under price order not verified", holds[0][2])


if __name__ == "__main__":
    unittest.main()
