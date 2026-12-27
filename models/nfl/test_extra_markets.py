import copy, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extra_markets as XM
import runit_nfl as R
from test_runit_nfl import BASE, BOARD


def tt(game, team, line, period="", over=-110, under=-110, book="DK"):
    return dict(book=book, game=game, market=f"{period}Team Total", team=team, line=line, over=over, under=under)


def alt_sp(game, team, line, odds=-110, opp=-110, period=""):
    return dict(book="DK", game=game, market=f"{period}Alt Spread", team=team, line=line, odds=odds, opp_odds=opp)


def alt_tot(game, line, over=-110, under=-110, period=""):
    return dict(book="DK", game=game, market=f"{period}Alt Total", line=line, over=over, under=under)


def run(extra):
    b = copy.deepcopy(BOARD)
    b["extra"] = extra
    return R.run(b, copy.deepcopy(BASE))["rows"]


def extras(rows):
    return [r for r in rows if r.get("market") in XM.MARKETS]


class ReversedLadder(unittest.TestCase):
    """An alternate ladder whose Over shortens as the line rises has Over/Under swapped (seen in HOU@PIT
    Dec 6 and MIN@NE Dec 10 2026): every rung is held; a sound ladder and 1-2 rungs are priced."""

    def test_reversed_total_ladder_is_rejected_and_sound_one_priced(self):
        bad = [alt_tot("NYJ@BUF", 35.5 + i, over=-110 - 10 * i, under=100 + 8 * i) for i in range(4)]
        good = [alt_tot("NYJ@BUF", 35.5 + i, over=-190 + 20 * i, under=150 - 10 * i, period="1H ") for i in range(4)]
        rows = extras(run(bad + good + [tt("NYJ@BUF", "BUF", 23.5)]))
        self.assertEqual([r["reject_reason"] for r in rows if r["market"] == "Alt Total"], ["LADDER_SIDES_REVERSED"] * 4)
        self.assertFalse([r for r in rows if r["market"] != "Alt Total" and r["status"] == "rejected_input"])
        two = extras(run(bad[:2]))
        self.assertFalse([r for r in two if r["status"] == "rejected_input"])

    def test_reversed_spread_ladder_is_rejected_from_either_team_side(self):
        bad = [alt_sp("NYJ@BUF", "BUF", -6.5, -150, 130), alt_sp("NYJ@BUF", "BUF", -3.5, 100, -120),
               alt_sp("NYJ@BUF", "NYJ", -2.5, -170, 145)]   # BUF +2.5 at +145: gets longer with more points
        rows = extras(run(bad))
        self.assertEqual({r.get("reject_reason") for r in rows}, {"LADDER_SIDES_REVERSED"})


class Probabilities(unittest.TestCase):
    def test_sides_sum_to_one(self):
        g = {"away": "NYJ", "home": "BUF"}
        for x in (tt("NYJ@BUF", "BUF", 24.0), tt("NYJ@BUF", "NYJ", 17.5, "1H "), alt_sp("NYJ@BUF", "BUF", -7.0),
                  alt_sp("NYJ@BUF", "NYJ", 3.5, period="1H "), alt_tot("NYJ@BUF", 41.0), alt_tot("NYJ@BUF", 20.5, period="1H ")):
            (a, b), _ = XM.priced_pair(x, g, (19.0, 24.0))
            self.assertAlmostEqual(a[2] + b[2] + a[3], 1.0, places=9, msg=x["market"])
            self.assertEqual(a[3], b[3])

    def test_integer_line_has_push_half_line_none(self):
        g = {"away": "NYJ", "home": "BUF"}
        (a, _), _ = XM.priced_pair(alt_sp("NYJ@BUF", "BUF", -3.0), g, (19.0, 24.0))
        self.assertGreater(a[3], 0.05)            # 3 is the main key number
        (a, _), _ = XM.priced_pair(alt_sp("NYJ@BUF", "BUF", -3.5), g, (19.0, 24.0))
        self.assertEqual(a[3], 0.0)

    def test_team_total_monotone_in_line(self):
        g = {"away": "NYJ", "home": "BUF"}
        ps = [XM.priced_pair(tt("NYJ@BUF", "BUF", L), g, (19.0, 24.0))[0][0][2] for L in (16.5, 20.5, 23.5, 27.5)]
        self.assertEqual(ps, sorted(ps, reverse=True))
        self.assertAlmostEqual(XM.SD_TT, 9.49, places=2)

    def test_alt_at_main_line_matches_main_pricing(self):
        rows = run([alt_sp("NYJ@BUF", "BUF", -3.5), alt_tot("NYJ@BUF", 44.5)])
        main_sp = next(r for r in rows if r["market"] == "Spread" and r["selection"] == "BUF -3.5")
        alt = next(r for r in rows if r["market"] == "Alt Spread" and r["selection"] == "BUF -3.5")
        self.assertAlmostEqual(main_sp["model_p"], alt["model_p"], places=9)
        main_t = next(r for r in rows if r["market"] == "Total" and r["selection"] == "Over 44.5")
        alt_t = next(r for r in rows if r["market"] == "Alt Total" and r["selection"] == "Over 44.5")
        self.assertAlmostEqual(main_t["model_p"], alt_t["model_p"], places=9)

    def test_alt_spread_sides_mirror(self):
        g = {"away": "NYJ", "home": "BUF"}
        (a, b), _ = XM.priced_pair(alt_sp("NYJ@BUF", "NYJ", 6.5), g, (19.0, 24.0))
        (c, d), _ = XM.priced_pair(alt_sp("NYJ@BUF", "BUF", -6.5), g, (19.0, 24.0))
        self.assertAlmostEqual(a[2], d[2], places=9)
        self.assertAlmostEqual(b[2], c[2], places=9)
        self.assertEqual((a[0], b[0]), ("NYJ +6.5", "BUF -6.5"))


class Runner(unittest.TestCase):
    def test_denominator_rejections_and_zero_stake(self):
        rows = run([tt("NYJ@BUF", "BUF", 24.5), tt("NYJ@BUF", "BUF", 24.5, book="FD"),
                    dict(book="DK", game="NYJ@BUF", market="Anytime TD", line=0.5),
                    tt("CHI@GB", "GB", 21.5), tt("NYJ@BUF", "MIA", 21.5),
                    tt("NYJ@BUF", "NYJ", 19.5, under=None)])
        reasons = [r["reject_reason"] for r in rows if r.get("status") == "rejected_input"
                   and (r["market"] in XM.MARKETS or r["selection"].startswith("extra input"))]
        self.assertIn("non_DK_book:FD", reasons)
        self.assertTrue(any(x.startswith("NO_MODEL:unsupported_market") for x in reasons))
        self.assertIn("NO_MAIN_GAME: game not on the priced board", reasons)
        self.assertIn("BAD_TEAM: team is neither side of the game", reasons)
        self.assertIn("NO_PRICE:side_not_on_board", reasons)
        one = [r for r in rows if r.get("selection") == "NYJ TT Over 19.5"]
        self.assertEqual(one[0]["vig_basis"], "ASSUMED_ONE_SIDED")
        self.assertEqual(len([r for r in rows if r.get("selection", "").startswith("BUF TT ")]), 2)
        self.assertTrue(all(r["approved_stake_u"] == 0 for r in rows))

    def test_main_line_hold_propagates(self):
        # LV@KC: KC projected by 12 against -2.5, so the full-game spread carries the NFL 6-pt hold.
        rows = run([alt_sp("LV@KC", "KC", -6.5), tt("LV@KC", "KC", 24.5), tt("LV@KC", "LV", 10.5, "1H ")])
        self.assertEqual(len(extras(rows)), 6)
        for r in extras(rows):
            self.assertTrue(any(h.startswith("XMARKET_DEP_HOLD:SPREAD") for h in r["policy_holds"]), r["selection"])
            self.assertFalse(r["card_eligible"])

    def test_rejected_main_game_fails_closed(self):
        b = copy.deepcopy(BOARD)
        b["games"][0]["sp_h"] = None          # NYJ@BUF main input malformed -> no priced main lines
        b["extra"] = [tt("NYJ@BUF", "BUF", 24.5)]
        rows = R.run(b, copy.deepcopy(BASE))["rows"]
        self.assertTrue(any(r.get("reject_reason", "").startswith("NO_MAIN_GAME") for r in rows))
        self.assertFalse(any(r.get("market") == "Team Total" and r.get("model_p") is not None for r in rows))

    def test_labels(self):
        rows = run([tt("NYJ@BUF", "BUF", 24.5), tt("NYJ@BUF", "BUF", 12.5, "1H ")])
        fg = {r["pricing"] for r in rows if r["market"] == "Team Total"}
        h1 = {r["pricing"] for r in rows if r["market"] == "1H Team Total"}
        self.assertEqual((fg, h1), ({"NORMAL_SD_TT_CONSISTENT"}, {"TTK_1H_EXPERIMENTAL"}))

    def test_no_extra_leaves_main_rows_unchanged(self):
        b = copy.deepcopy(BOARD)
        before = R.run(b, copy.deepcopy(BASE))["rows"]
        after = run([])
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
