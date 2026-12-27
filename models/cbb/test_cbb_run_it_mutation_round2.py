"""CBB runner guards and report signs that deliberate breaks passed unseen. PAPER / 0u. Made-up prices."""
import copy, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import cbb_run_it as R  # noqa: E402


def g(i, spread, th, ta):
    b = dict(sport="CBB", period="FG", home=f"H{i}", away=f"A{i}", tip_utc="2026-12-05T20:00:00Z", price_a="-110", price_b="-110")
    out = [dict(b, market="SPREAD", line=spread)]
    return out + ([dict(b, market="TT_HOME", line=th), dict(b, market="TT_AWAY", line=ta)] if th else [])


class Guards(unittest.TestCase):
    def test_price_size_is_checked_on_both_sides(self):
        self.assertIsNone(R.main_quote_sanity("-5000", "+2500"))
        for a, b in (("-5001", "+2500"), ("+2500", "-5001")):
            self.assertIn("IMPLAUSIBLE", R.main_quote_sanity(a, b))

    def test_a_board_is_refused_whole_only_when_conflicts_are_three_and_the_majority(self):
        bad, good, open_ = (lambda i: g(i, "-6", "68", "74")), (lambda i: g(i, "-6", "74", "68")), g(99, "-6", None, None)
        def kept_open(nbad, ngood):
            rows = [r for i in range(nbad) for r in bad(i)] + [r for i in range(50, 50 + ngood) for r in good(i)] + open_
            kept, refused = R.withhold_side_conflicts(rows)
            self.assertEqual(sum(r["home"] == "H0" for r in kept), 0 if nbad else 0)
            self.assertEqual(sum(r["home"] == "H50" for r in kept), 3 if ngood else 0)
            return any(r["home"] == "H99" for r in kept)
        self.assertTrue(kept_open(2, 0))         # two conflicts: those games only
        self.assertFalse(kept_open(3, 0))
        self.assertFalse(kept_open(3, 2))
        self.assertTrue(kept_open(3, 3))         # a tie is not a majority
        self.assertTrue(kept_open(1, 5))


class ReportSigns(unittest.TestCase):
    def test_the_away_side_shows_its_own_spread(self):
        p = {"home": .52, "away": .46, "push": .02}
        ev = {s: p[s] * 100 / 110 - (1 - p[s] - .02) for s in ("home", "away")}
        m = dict(status="PRICED_PAPER", market="spread", sides=("home", "away"), model_prob=p,
                 market_novig_prob={"home": .5, "away": .5}, paper_ev_per_1u_at_price=ev,
                 quote=dict(line=-6.0, price_a=-110, price_b=-110, captured_utc="2026-12-05T19:00:00Z", book="DraftKings"))
        tot = copy.deepcopy(m); tot.update(market="total", sides=("over", "under"), model_prob={"over": .52, "under": .46, "push": .02},
                                           market_novig_prob={"over": .5, "under": .5},
                                           paper_ev_per_1u_at_price={"over": ev["home"], "under": ev["away"]}); tot["quote"]["line"] = 145.0
        rows = R.ev_report_rows({"rows": [dict(game_id="1", markets=[m, tot])]}, {})
        self.assertEqual({(r["side"], r["line"]) for r in rows}, {("home", -6.0), ("away", 6.0), ("over", 145.0), ("under", 145.0)})


if __name__ == "__main__":
    unittest.main()
