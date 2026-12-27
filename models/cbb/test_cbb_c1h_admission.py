"""First-half rows must pass the same admission checks as full-game rows (SYNTHETIC prices; PAPER / 0u).

Before Dec 26 2026 a 1H row with a NaN or infinite line crashed the whole card, a fractional price crashed
the render after the ledger was already frozen, an impossible price pair or a total typed as a spread was
priced at a huge EV, and a quote taken after tip, after the freeze or weeks ago was priced as current.
"""
import sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import test_cbb_run_it as T
from test_cbb_screenshot_bindings import game, row

EV = "35083406"


def h1(market, line, pa="-110", pb="-110", **kw):
    return row(market, line, pa, pb, event_id=EV, period="1H", **kw)


def run(board, render=True):
    with tempfile.TemporaryDirectory() as d:
        card, names, extra = T.run(d, board_rows=board, totals_order_verified=True)
        if render:
            R.render(card, names, extra)
    c = extra["c1h_shadow"]
    return {(r["market"], r["line"]) for r in c["rows"]}, {(s["market"], s["reason"].split(":")[0]) for s in c["skipped"]}


class Admission(unittest.TestCase):
    def test_unusable_lines_are_refused_by_name_and_the_rest_is_priced(self):
        for market, line in (("SPREAD", "nan"), ("TOTAL", "inf"), ("SPREAD", "-inf"), ("SPREAD", "70.5"),
                             ("SPREAD", "-3.2"), ("TOTAL", "147.5"), ("TT_HOME", "70.5")):
            with self.subTest(market=market, line=line):
                good = ("TT_AWAY", "34.5") if market == "TOTAL" else ("TOTAL", "70.5")
                rows, skipped = run(game(event_id=EV) + [h1(market, line), h1(*good)])
                self.assertEqual(rows, {(good[0], float(good[1]))})
                self.assertEqual(skipped, {(market, "LINE_INVALID")})

    def test_price_pairs_are_held_to_the_main_line_rules(self):
        for pa, pb, why in (("-110.5", "-109.5", "PRICE_INVALID"), ("+150", "+150", "NOVIG_SUM_OUT_OF_RANGE"),
                            ("-900", "-900", "NOVIG_SUM_OUT_OF_RANGE"), ("-9000", "+240", "PRICE_IMPLAUSIBLE")):
            with self.subTest(pa=pa, pb=pb):
                rows, skipped = run(game(event_id=EV) + [h1("SPREAD", "-3", pa, pb)])
                self.assertEqual((rows, skipped), (set(), {("SPREAD", why)}))

    def test_a_non_finite_full_game_line_is_not_an_anchor(self):
        g = game(event_id=EV); g[0]["line"] = "nan"
        self.assertEqual(run(g + [h1("SPREAD", "-3")]), (set(), {("SPREAD", "NO_FG_ANCHOR")}))

    def test_capture_time_rules(self):
        for t, why in (("2026-11-22T22:00:00Z", "CAPTURED_AFTER_TIP"), ("2026-11-21T22:00:00Z", "CAPTURED_AFTER_FREEZE"),
                       ("2026-11-01T22:00:00Z", "STALE_QUOTE"), ("yesterday", "CAPTURE_TIME_INVALID")):
            with self.subTest(t=t):
                self.assertEqual(run(game(event_id=EV) + [h1("SPREAD", "-3", captured_utc=t)]), (set(), {("SPREAD", why)}))
                old = game(event_id=EV); old[0]["captured_utc"] = t          # the anchor itself is old or from the future
                self.assertEqual(run(old + [h1("SPREAD", "-3")]), (set(), {("SPREAD", "NO_FG_ANCHOR")}))


if __name__ == "__main__":
    unittest.main()
