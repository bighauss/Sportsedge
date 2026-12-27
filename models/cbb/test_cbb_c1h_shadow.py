"""C1H shadow adapter (SYNTHETIC boards; PAPER / 0u; not predictive validation).

The frozen C1H challenger (research/cbb_first_half, PREREG_cbb_1h.md) is priced on run-it boards as a
separate SHADOW section. Same frozen math as cbb_1h.py: 1H means anchored on DK's own FG main spread and
total, normal with continuity correction, fitted TRAIN SDs. The card of record is never changed.
"""
import copy, json, math, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_c1h_shadow as C
import test_cbb_run_it as T
import cbbd_paper_synthetic as S
import cbb_run_it as R

Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


def row(market, line, pa="-110", pb="-110", period="FG", home="Synthetic 1", away="Synthetic 2", **kw):
    return {"sport": "CBB", "home": home, "away": away, "period": period, "market": market, "line": line,
            "price_a": pa, "price_b": pb, **kw}


def board(**kw):
    return [row("SPREAD", "-10", "-110", "-110", **kw), row("TOTAL", "150", "-110", "-110", **kw),
            row("SPREAD", "-5.5", "-105", "-115", "1H", **kw), row("TOTAL", "70.5", "-110", "-110", "1H", **kw),
            row("TT_HOME", "38.5", "-120", "-100", "1H", **kw), row("TT_AWAY", "32.5", "-110", "-110", "1H", **kw),
            row("SPREAD", "-5", "-110", "-110", "1H", **kw), row("ML", "", "-200", "+165", "1H", **kw)]


def ok(_):
    return "ok"


class FrozenConstants(unittest.TestCase):
    def test_loads_the_v2_pregame_constants_and_pins_the_fit_hash(self):
        fit = C.load_fit()
        self.assertEqual((fit["s_m"], fit["s_t"]), (0.5396, 0.4706))
        self.assertEqual((fit["sd_m"], fit["sd_t"], fit["sd_tt"]), (9.683, 10.551, 7.188))
        self.assertTrue(C.FIT_SHA256.startswith("d62fbcf2"))

    def test_tampered_fit_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fit.json"
            j = json.loads(C.FIT_PATH.read_text()); j["s_t"] = 0.5
            p.write_text(json.dumps(j))
            with self.assertRaises(C.FitTampered):
                C.load_fit(p)


class DuplicateRows(unittest.TestCase):
    """Dec 26 2026 audit: two different FG main spreads for one game silently used whichever came first,
    so the 1H price depended on row order. Full-game markets already quarantine duplicate slots."""
    def test_conflicting_fg_anchor_is_refused_in_either_order(self):
        rest = [row("TOTAL", "150"), row("SPREAD", "-5.5", period="1H"), row("TOTAL", "70.5", period="1H")]
        for lines in (("-10", "-20"), ("-20", "-10")):
            with self.subTest(lines=lines):
                rows, skipped = C.price([row("SPREAD", x) for x in lines] + rest, totals_order=ok)
                self.assertEqual(rows, [])
                self.assertEqual({s["reason"] for s in skipped}, {"FG_ANCHOR_AMBIGUOUS"})

    def test_repeated_identical_anchor_is_one_anchor(self):
        rows, _ = C.price([row("SPREAD", "-10"), row("SPREAD", "-10.0"), row("TOTAL", "150"),
                           row("SPREAD", "-5.5", period="1H")], totals_order=ok)
        self.assertEqual(len(rows), 1)

    def test_same_first_half_rung_posted_twice_is_quarantined(self):
        b = [row("SPREAD", "-10"), row("TOTAL", "150"), row("TOTAL", "70.5", "-110", "-110", "1H"),
             row("TOTAL", "70.5", "+150", "-190", "1H"), row("TOTAL", "71.5", "-105", "-115", "1H")]
        rows, skipped = C.price(b, totals_order=ok)
        self.assertEqual([r["line"] for r in rows], [71.5])
        self.assertEqual([s["reason"] for s in skipped], ["DUPLICATE_1H_RUNG"] * 2)


class Pricing(unittest.TestCase):
    def setUp(self):
        self.rows, self.skipped = C.price(board(), totals_order=ok)
        self.by = {(r["market"], r["line"]): r for r in self.rows}

    def test_total_uses_share_of_fg_total(self):
        mu = 0.4706 * 150
        self.assertAlmostEqual(self.by[("TOTAL", 70.5)]["p_a"], 1 - Phi((70.5 - mu) / 10.551), places=12)

    def test_home_spread_uses_share_of_fg_margin(self):
        mu = 0.5396 * 10
        r = self.by[("SPREAD", -5.5)]
        self.assertAlmostEqual(r["p_a"], 1 - Phi((5.5 - mu) / 9.683), places=12)
        self.assertAlmostEqual(r["p_a"] + r["p_b"], 1.0, places=12)

    def test_whole_line_push_is_separated(self):
        mu = 0.5396 * 10; r = self.by[("SPREAD", -5.0)]
        self.assertAlmostEqual(r["p_push"], Phi((5.5 - mu) / 9.683) - Phi((4.5 - mu) / 9.683), places=12)
        self.assertAlmostEqual(r["p_a"], 1 - Phi((5.5 - mu) / 9.683), places=12)
        self.assertAlmostEqual(r["p_a"] + r["p_b"] + r["p_push"], 1.0, places=12)
        dec = 1 + 100 / 110
        self.assertAlmostEqual(r["ev_a"], r["p_a"] * dec + r["p_push"] - 1, places=12)

    def test_team_totals_split_total_and_margin(self):
        mt, mm = 0.4706 * 150, 0.5396 * 10
        self.assertAlmostEqual(self.by[("TT_HOME", 38.5)]["p_a"], 1 - Phi((38.5 - (mt + mm) / 2) / 7.188), places=12)
        self.assertAlmostEqual(self.by[("TT_AWAY", 32.5)]["p_a"], 1 - Phi((32.5 - (mt - mm) / 2) / 7.188), places=12)

    def test_market_no_vig_and_status(self):
        r = self.by[("SPREAD", -5.5)]
        a, b = 105 / 205, 115 / 215
        self.assertAlmostEqual(r["market_a"], a / (a + b), places=12)
        self.assertTrue(all(x["status"] == "C1H_ON_CARD_UNVALIDATED" for x in self.rows))
        self.assertEqual(len(self.rows), 6)


class Moneyline(unittest.TestCase):
    def test_1h_moneyline_is_win_mass_with_tie_pushed(self):
        rows, _ = C.price(board(), totals_order=ok)
        r = next(x for x in rows if x["market"] == "ML")
        mu, sd = 0.5396 * 10, 9.683
        self.assertIsNone(r["line"])
        self.assertAlmostEqual(r["p_a"], 1 - Phi((0.5 - mu) / sd), places=12)
        self.assertAlmostEqual(r["p_push"], Phi((0.5 - mu) / sd) - Phi((-0.5 - mu) / sd), places=12)
        self.assertAlmostEqual(r["p_b"], Phi((-0.5 - mu) / sd), places=12)
        self.assertEqual(r["tie_rule"], "TIE_PUSH_ASSUMED")
        self.assertAlmostEqual(r["ev_b"], r["p_b"] * 2.65 + r["p_push"] - 1, places=12)


class Refusals(unittest.TestCase):
    def reasons(self, b, order=ok):
        return sorted(s["reason"] for s in C.price(b, totals_order=order)[1])

    def test_no_fg_anchor(self):
        self.assertEqual(self.reasons(board()[2:]), ["NO_FG_ANCHOR"] * 6)

    def test_unverified_totals_order_refuses_over_under_markets_only(self):
        rows, skipped = C.price(board(), totals_order=lambda _: None)
        self.assertEqual(sorted(r["market"] for r in rows), ["ML", "SPREAD", "SPREAD"])
        self.assertEqual([s["reason"] for s in skipped], ["TOTALS_ORDER_UNVERIFIED"] * 3)

    def test_swapped_totals_order_is_honoured(self):
        b = board(); b[3] = row("TOTAL", "70.5", "-130", "+110", "1H")
        swapped = {r["market"]: r for r in C.price(b, totals_order=lambda x: "swap")[0]}
        self.assertAlmostEqual(swapped["TOTAL"]["price_over"], 110)

    def test_unscoped_1h_markets_and_bad_prices_are_named_not_dropped(self):
        b = board()[:2] + [row("ALT_SPREAD", "-7.5", "+150", "-180", "1H"), row("TOTAL", "70.5", "abc", "-110", "1H")]
        self.assertEqual(self.reasons(b), ["NO_MODEL_C1H_SCOPE", "PRICE_INVALID"])

    def test_input_is_not_mutated(self):
        b = board(); before = copy.deepcopy(b)
        C.price(b, totals_order=ok)
        self.assertEqual(b, before)


class RunnerIntegration(unittest.TestCase):
    def test_card_of_record_is_identical_with_and_without_1h_rows(self):
        fg = [row("SPREAD", "-5.5", "-105", "-115", tip_utc=S.TIP), row("TOTAL", "147.5", "-110", "-110", tip_utc=S.TIP)]
        h1 = [row("SPREAD", "-3", "-110", "-110", "1H", tip_utc=S.TIP), row("TOTAL", "64.5", "-110", "-110", "1H", tip_utc=S.TIP)]
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            card1, n1, x1 = T.run(d1, board_rows=fg, totals_order_verified=True)
            card2, n2, x2 = T.run(d2, board_rows=fg + h1, totals_order_verified=True)
        self.assertEqual(card1["rows"], card2["rows"])
        self.assertEqual(x1["c1h_shadow"]["rows"], [])
        self.assertEqual(sorted(r["market"] for r in x2["c1h_shadow"]["rows"]), ["SPREAD", "TOTAL"])
        self.assertEqual(x2["c1h_shadow"]["fit_sha256"], C.FIT_SHA256)
        gid = card2["rows"][0]["game_id"]
        self.assertTrue(all(r["game_id"] == gid for r in x2["c1h_shadow"]["rows"]))
        ev = R.ev_report_rows(card2, x2)
        h1 = [r for r in ev if r["market"].startswith("1h_")]
        self.assertEqual(sorted({r["market"] for r in h1}), ["1h_spread", "1h_total"])
        self.assertTrue(all(r["ev_basis"] == "DK_FG_LINE_ANCHORED" for r in h1))
        self.assertEqual(len(h1), 4)
        md2, md1 = R.render(card2, n2, x2), R.render(card1, n1, x1)
        self.assertIn("## First half detail: C1H (on card, unvalidated; PAPER / 0u)", md2)
        self.assertIn("| Synthetic 2 @ Synthetic 1 | 1H TOTAL | +64.5 |", md2)
        self.assertNotIn("C1H", md1)
        # Dec 21 2026: the ranked section selects on card EV (model weight R.CARD_EV_WEIGHT_MODEL);
        # 1H rows stay in the same pool, and appear ranked only when their card EV is positive.
        self.assertIn("1h_total", md2.split("### All priced sides")[1])
        ranked_sec = md2.split("### All priced sides")[0]
        self.assertFalse([r for r in h1 if r["card_ev"] > 0])      # nothing here is ranked at weight 0
        self.assertNotIn("| 1h_", ranked_sec)
        with mock.patch.object(R, "CARD_EV_WEIGHT_MODEL", 1.0):
            sides = {(r["market"], r["side"]) for r in R.ev_report_rows(card2, x2)
                     if r["market"].startswith("1h_") and r["card_ev"] > 0}
            ranked_sec = R.render(card2, n2, x2).split("### All priced sides")[0]
        self.assertTrue(sides)
        for market, side in sides:
            self.assertIn(f"| {market} | {side} |", ranked_sec)

    def test_screenshot_board_1h_rows_find_their_bound_fg_anchor(self):
        import test_cbb_screenshot_bindings as SB
        h1 = [row(m, l, "-110", "-110", "1H", tip_utc=S.TIP, source="screenshot")
              for m, l in (("SPREAD", "-3"), ("TOTAL", "64.5"), ("ML", ""))]
        with tempfile.TemporaryDirectory() as d:
            _, _, x = T.run(d, board_rows=SB.game() + h1, totals_order_verified=True)
        self.assertEqual(x["screenshot_bindings"][0]["status"], "BOUND")
        self.assertEqual(sorted(r["market"] for r in x["c1h_shadow"]["rows"]), ["ML", "SPREAD", "TOTAL"])
        self.assertEqual(x["c1h_shadow"]["skipped"], [])


if __name__ == "__main__":
    unittest.main()
