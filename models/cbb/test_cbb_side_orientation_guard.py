"""Side-orientation guard (SYNTHETIC fixtures; PAPER / 0u).

Dec 26 2026 audit: one DK capture file (Dec 2 close) listed spread and moneyline from the AWAY side.
DK's own team totals show it, and bind_screenshot_events reported NOT_BOUND:TT_INCONSISTENT, yet the
reversed spread was still priced and frozen. Side-dependent rows of such a game must be withheld with
a reason; the game total does not depend on the side and stays priced.
"""
import sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import test_cbb_run_it as T
from test_cbb_screenshot_bindings import game, row

CODE = "SIDE_ORIENTATION_CONFLICT"


def reversed_game(**kw):
    """Home favoured by 8 per DK's team totals and total, but spread and ML written from the away side."""
    g = game(spread="+8", total="149.5", tth="78.5", tta="70.5", **kw)
    g[2].update(price_a="+160", price_b="-178")
    return g


def run(board):
    with tempfile.TemporaryDirectory() as d:
        card, _, extra = T.run(d, board_rows=board, totals_order_verified=True)
    priced = {m["market"] for r in card["rows"] for m in r["markets"] if m["status"] == "PRICED_PAPER"}
    return priced, {l["kind"] for l in extra["ladders"]}, extra


class SideOrientation(unittest.TestCase):
    def test_reversed_spread_and_ml_are_withheld_total_is_kept(self):
        for board in (reversed_game(), reversed_game(event_id="35083406")):
            with self.subTest(event=board[0].get("event_id")):
                priced, ladders, extra = run(board)
                self.assertEqual(priced, {"total"})
                self.assertEqual(ladders, set())
                why = [w for _, m, w in extra["quotes_unmatched"] if w.startswith(CODE)]
                self.assertEqual(len(why), 4)      # SPREAD, ML, TT_HOME, TT_AWAY

    def test_spread_against_moneyline_favourite_is_withheld_without_team_totals(self):
        g = game(event_id="35083406")[:3]
        g[2].update(price_a="+160", price_b="-178")          # home -5.5 but the away team is the ML favourite
        priced, _, extra = run(g)
        self.assertEqual(priced, {"total"})

    def test_first_half_rows_of_a_conflicted_game_are_not_priced(self):
        g = reversed_game(event_id="35083406") + [
            row("SPREAD", "+4.5", event_id="35083406", period="1H"), row("TOTAL", "70.5", event_id="35083406", period="1H")]
        _, _, extra = run(g)
        self.assertEqual(extra["c1h_shadow"]["rows"], [])
        self.assertEqual({s["reason"] for s in extra["c1h_shadow"]["skipped"]}, {"NO_FG_ANCHOR"})

    def test_consistent_and_near_pickem_games_are_untouched(self):
        priced, ladders, _ = run(game(event_id="35083406"))
        self.assertEqual(priced, {"spread", "total"})        # the ML is outside the owner band
        self.assertEqual(ladders, {"team_total_home", "team_total_away"})
        # half-point disagreement at a pick'em is DK rounding, not a reversed side
        near = game(spread="+1", total="147.5", tth="74.5", tta="73.5", event_id="35083406")
        near[2].update(price_a="-112", price_b="-108")
        self.assertEqual(R.withhold_side_conflicts(near), (near, []))

    def test_input_is_never_mutated(self):
        g = reversed_game(); before = [dict(b) for b in g]
        R.withhold_side_conflicts(g)
        self.assertEqual(g, before)


if __name__ == "__main__":
    unittest.main()
