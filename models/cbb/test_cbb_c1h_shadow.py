"""C1H shadow adapter (SYNTHETIC boards; PAPER / 0u; not predictive validation).

The frozen C1H challenger (research/cbb_first_half, PREREG_cbb_1h.md) is priced on run-it boards as a
separate SHADOW section. Same frozen math as cbb_1h.py: 1H means anchored on DK's own FG main spread and
total, normal with continuity correction, fitted TRAIN SDs. The card of record is never changed.
"""
import copy, json, math, sys, tempfile, unittest
from pathlib import Path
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
    def test_loads_the_preregistered_constants_and_pins_the_fit_hash(self):
        fit = C.load_fit()
        self.assertEqual((fit["s_m"], fit["s_t"]), (0.5566, 0.4706))
        self.assertEqual((fit["sd_m"], fit["sd_t"], fit["sd_tt"]), (9.95, 10.24, 7.167))
        self.assertTrue(C.FIT_SHA256.startswith("c918a1f1"))

    def test_tampered_fit_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fit.json"
            j = json.loads(C.FIT_PATH.read_text()); j["s_t"] = 0.5
            p.write_text(json.dumps(j))
            with self.assertRaises(C.FitTampered):
                C.load_fit(p)


class Pricing(unittest.TestCase):
    def setUp(self):
        self.rows, self.skipped = C.price(board(), totals_order=ok)
        self.by = {(r["market"], r["line"]): r for r in self.rows}

    def test_total_uses_share_of_fg_total(self):
        mu = 0.4706 * 150
        self.assertAlmostEqual(self.by[("TOTAL", 70.5)]["p_a"], 1 - Phi((70.5 - mu) / 10.24), places=12)

    def test_home_spread_uses_share_of_fg_margin(self):
        mu = 0.5566 * 10
        r = self.by[("SPREAD", -5.5)]
        self.assertAlmostEqual(r["p_a"], 1 - Phi((5.5 - mu) / 9.95), places=12)
        self.assertAlmostEqual(r["p_a"] + r["p_b"], 1.0, places=12)

    def test_whole_line_push_is_separated(self):
        mu = 0.5566 * 10; r = self.by[("SPREAD", -5.0)]
        self.assertAlmostEqual(r["p_push"], Phi((5.5 - mu) / 9.95) - Phi((4.5 - mu) / 9.95), places=12)
        self.assertAlmostEqual(r["p_a"], 1 - Phi((5.5 - mu) / 9.95), places=12)
        self.assertAlmostEqual(r["p_a"] + r["p_b"] + r["p_push"], 1.0, places=12)
        dec = 1 + 100 / 110
        self.assertAlmostEqual(r["ev_a"], r["p_a"] * dec + r["p_push"] - 1, places=12)

    def test_team_totals_split_total_and_margin(self):
        mt, mm = 0.4706 * 150, 0.5566 * 10
        self.assertAlmostEqual(self.by[("TT_HOME", 38.5)]["p_a"], 1 - Phi((38.5 - (mt + mm) / 2) / 7.167), places=12)
        self.assertAlmostEqual(self.by[("TT_AWAY", 32.5)]["p_a"], 1 - Phi((32.5 - (mt - mm) / 2) / 7.167), places=12)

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
        mu, sd = 0.5566 * 10, 9.95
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

    def test_conflicting_fg_totals_skip_the_game_in_either_order(self):
        for first, second in (("150", "142"), ("142", "150")):
            rows = [row("SPREAD", "-10"), row("TOTAL", first), row("TOTAL", second),
                    row("SPREAD", "-5.5", period="1H"), row("TOTAL", "70.5", period="1H"),
                    row("ML", "", "-200", "+165", period="1H")]
            priced, skipped = C.price(rows, totals_order=ok)
            self.assertEqual(priced, [])
            self.assertEqual([s["reason"] for s in skipped], ["FG_ANCHOR_CONFLICT"] * 3)
        priced, skipped = C.price(board() + [row("TOTAL", "150")], totals_order=ok)
        self.assertEqual(skipped, [])
        self.assertEqual(len(priced), 6)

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
        for r in h1:
            if r["card_ev"] > 0:
                self.assertIn(r["market"], ranked_sec)

    def test_screenshot_board_1h_rows_find_their_bound_fg_anchor(self):
        import test_cbb_screenshot_bindings as SB
        h1 = [row(m, l, "-110", "-110", "1H", tip_utc=S.TIP, source="screenshot")
              for m, l in (("SPREAD", "-3"), ("TOTAL", "64.5"), ("ML", ""))]
        with tempfile.TemporaryDirectory() as d:
            _, _, x = T.run(d, board_rows=SB.game() + h1, totals_order_verified=True)
        self.assertEqual(x["screenshot_bindings"][0]["status"], "BOUND")
        self.assertEqual(sorted(r["market"] for r in x["c1h_shadow"]["rows"]), ["ML", "SPREAD", "TOTAL"])
        self.assertEqual(x["c1h_shadow"]["skipped"], [])

    def test_post_freeze_anchor_and_late_quote_are_held_in_either_order(self):
        good = "2026-11-21T14:30:00Z"
        pair = [row("SPREAD", "-5.5", "-105", "-115", tip_utc=S.TIP, captured_utc=good),
                row("TOTAL", "147.5", tip_utc=S.TIP, captured_utc=good),
                row("SPREAD", "-3", period="1H", tip_utc=S.TIP, captured_utc=good)]
        late_anchor = row("TOTAL", "160", tip_utc=S.TIP, captured_utc="2026-11-21T15:30:00Z")
        late_quote = row("TOTAL", "64.5", period="1H", tip_utc=S.TIP, captured_utc="2026-11-21T23:30:00Z")
        only_late = [row("SPREAD", "-5.5", "-105", "-115", tip_utc=S.TIP, captured_utc="2026-11-21T15:30:00Z"),
                     row("TOTAL", "147.5", tip_utc=S.TIP, captured_utc=good),
                     row("TOTAL", "64.5", period="1H", tip_utc=S.TIP, captured_utc=good)]
        seen = []
        for order in (pair + [late_anchor, late_quote], list(reversed(pair + [late_anchor, late_quote]))):
            with tempfile.TemporaryDirectory() as d:
                _, _, extra = T.run(d, board_rows=order, totals_order_verified=True)
            shadow = extra["c1h_shadow"]
            seen.append((
                sorted(r["market"] for r in shadow["rows"]),
                sorted((s["market"], s["line"], s["reason"].split(":", 1)[0]) for s in shadow["skipped"]),
            ))
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(seen[0][0], ["SPREAD"])
        self.assertEqual(seen[0][1], [("TOTAL", "160", "CAPTURED_AFTER_FREEZE"),
                                      ("TOTAL", "64.5", "CAPTURED_AFTER_TIP")])
        with tempfile.TemporaryDirectory() as d:
            _, _, extra = T.run(d, board_rows=only_late, totals_order_verified=True)
        shadow = extra["c1h_shadow"]
        self.assertEqual(shadow["rows"], [])
        self.assertIn(("SPREAD", "CAPTURED_AFTER_FREEZE"),
                      [(s["market"], s["reason"].split(":", 1)[0]) for s in shadow["skipped"]])
        self.assertTrue(any(s["reason"] == "NO_FG_ANCHOR" for s in shadow["skipped"]))

    def test_a_stamp_without_a_timezone_holds_that_row_and_the_card_still_builds(self):
        self.assertTrue(R._c1h_stamp_reason(
            {"captured_utc": "2026-12-16T16:00:00"},
            {"tipoff_utc": "2026-12-16T23:00:00Z"},
            "2026-12-16T17:00:00Z").startswith("CAPTURE_TIME_INVALID"))
        self.assertTrue(R._c1h_stamp_reason(
            {"captured_utc": "2026-12-16T16:00:00"}, None,
            "2026-12-16T17:00:00Z").startswith("CAPTURE_TIME_INVALID"))
        good = "2026-11-21T14:30:00Z"
        board = [row("SPREAD", "-5.5", "-105", "-115", tip_utc=S.TIP, captured_utc=good),
                 row("TOTAL", "147.5", tip_utc=S.TIP, captured_utc=good),
                 row("SPREAD", "-3", period="1H", tip_utc=S.TIP, captured_utc=good),
                 row("TOTAL", "64.5", period="1H", tip_utc=S.TIP, captured_utc="2026-11-21T14:30:00")]
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = T.run(d, board_rows=board, totals_order_verified=True)
        self.assertTrue(card["rows"])
        shadow = extra["c1h_shadow"]
        self.assertEqual(sorted(r["market"] for r in shadow["rows"]), ["SPREAD"])
        self.assertTrue(any(s["market"] == "TOTAL" and s["reason"].startswith("CAPTURE_TIME_INVALID")
                            for s in shadow["skipped"]))


if __name__ == "__main__":
    unittest.main()
