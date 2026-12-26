"""C2H second-half / half-combination challenger (SYNTHETIC boards; PAPER / 0u; not predictive validation)."""
import copy, json, math, random, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cbb_c2h as C

Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
F = C.load_fit()


def row(market, line="", pa="-110", pb="-110", period="FG", home="Synthetic 1", away="Synthetic 2", **kw):
    return {"sport": "CBB", "home": home, "away": away, "period": period, "market": market, "line": line,
            "price_a": pa, "price_b": pb, **kw}


def combo(market, sel, price="+150", **kw):
    return {"sport": "CBB", "home": kw.pop("home", "Synthetic 1"), "away": "Synthetic 2", "period": "COMBO",
            "market": market, "selection": sel, "price": price, **kw}


FG = [row("SPREAD", "-10"), row("TOTAL", "150")]


def ok(_):
    return "ok"


def mc(n=200000, seed=7, spread=-10, total=150):
    """Monte Carlo draw of (M1, M2, T1, T2) with the fitted marginals/correlations, rounded to integers."""
    rng = random.Random(seed); mu = C.means(F, spread, total); out = []
    for _ in range(n):
        z1, z2, z3, z4 = (rng.gauss(0, 1) for _ in range(4))
        m1 = mu["m1"] + F["sd_m1"] * z1
        m2 = mu["m2"] + F["sd_m2"] * (F["rho_m"] * z1 + math.sqrt(1 - F["rho_m"] ** 2) * z2)
        t1 = mu["t1"] + F["sd_t1"] * z3
        t2 = mu["t2"] + F["sd_t2"] * (F["rho_t"] * z3 + math.sqrt(1 - F["rho_t"] ** 2) * z4)
        out.append(tuple(round(x) for x in (m1, m2, t1, t2)))
    return out


class Fit(unittest.TestCase):
    def test_pinned_constants(self):
        self.assertEqual((F["s_m2"], F["s_t2"]), (0.4517, 0.529))
        self.assertEqual((F["sd_m2"], F["sd_t2"], F["sd_tt2"]), (9.581, 12.792, 8.012))
        self.assertEqual((F["rho_m"], F["rho_t"]), (-0.0426, 0.1409))
        j = json.loads(C.FIT_PATH.read_text())
        self.assertEqual(j["ot_scope"], "OT_INCLUDED_ASSUMED")
        self.assertEqual(j["split"], "2026-01-15")

    def test_tampered_fit_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.json"; j = json.loads(C.FIT_PATH.read_text()); j["rho_m"] = 0.5
            p.write_text(json.dumps(j))
            with self.assertRaises(C.FitTampered):
                C.load_fit(p)

    def test_frozen_c1h_untouched(self):
        import cbb_c1h_shadow as S
        self.assertEqual(S.load_fit()["s_t"], 0.4706)


class SecondHalf(unittest.TestCase):
    def setUp(self):
        b = FG + [row("SPREAD", "-4.5", "-105", "-115", "2H"), row("SPREAD", "-4", period="2H"),
                  row("TOTAL", "79.5", period="2H"), row("TT_HOME", "42.5", period="2H"),
                  row("TT_AWAY", "37.5", period="2H"), row("ML", "", "-170", "+140", "2H")]
        self.rows, self.skipped = C.price(b, totals_order=ok)
        self.by = {(r["market"], r["line"]): r for r in self.rows}

    def test_shares_and_sds(self):
        mm, mt = 0.4517 * 10, 0.529 * 150
        self.assertAlmostEqual(self.by[("SPREAD", -4.5)]["p_a"], 1 - Phi((4.5 - mm) / 9.581), places=12)
        self.assertAlmostEqual(self.by[("TOTAL", 79.5)]["p_a"], 1 - Phi((79.5 - mt) / 12.792), places=12)
        self.assertAlmostEqual(self.by[("TT_HOME", 42.5)]["p_a"], 1 - Phi((42.5 - (mt + mm) / 2) / 8.012), places=12)
        self.assertAlmostEqual(self.by[("TT_AWAY", 37.5)]["p_a"], 1 - Phi((37.5 - (mt - mm) / 2) / 8.012), places=12)
        self.assertEqual(self.skipped, [])

    def test_full_game_number_on_a_half_is_not_priced(self):
        b = FG + [row("TOTAL", "148.5", period="2H"), row("SPREAD", "40.5", period="2H"),
                  row("TT_HOME", "9.5", period="2H"), row("TOTAL", "79.5", period="2H")]
        rows, skipped = C.price(b, totals_order=ok)
        self.assertEqual([s["reason"] for s in skipped], ["LINE_INVALID", "LINE_INVALID", "LINE_INVALID"])
        self.assertEqual([r["market"] for r in rows], ["TOTAL"])
        self.assertEqual(rows[0]["line"], 79.5)

    def test_whole_line_push_and_ml_tie(self):
        r = self.by[("SPREAD", -4.0)]
        self.assertAlmostEqual(r["p_a"] + r["p_b"] + r["p_push"], 1, places=12)
        self.assertGreater(r["p_push"], 0.02)
        ml = self.by[("ML", None)]
        self.assertIn("TIE_PUSH_ASSUMED", ml["labels"]); self.assertIn("OT_INCLUDED_ASSUMED", ml["labels"])
        self.assertAlmostEqual(ml["p_push"], Phi((0.5 - 4.517) / 9.581) - Phi((-0.5 - 4.517) / 9.581), places=12)

    def test_status_paper(self):
        self.assertTrue(all(r["status"] == "C2H_CHALLENGER_UNVALIDATED" for r in self.rows))


class Combos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sims = mc()

    def p(self, market, sel, extra=()):
        rows, sk = C.price(FG + list(extra) + [combo(market, sel)], totals_order=ok)
        self.assertEqual(sk, [], sk)
        return next(r for r in rows if r["period"] == "COMBO")["p"]

    def freq(self, f):
        return sum(map(f, self.sims)) / len(self.sims)

    def test_win_both_halves_matches_monte_carlo(self):
        self.assertAlmostEqual(self.p("WIN_BOTH_HALVES", "HOME"), self.freq(lambda s: s[0] > 0 and s[1] > 0), delta=0.005)
        self.assertAlmostEqual(self.p("WIN_BOTH_HALVES", "AWAY"), self.freq(lambda s: s[0] < 0 and s[1] < 0), delta=0.005)

    def test_highest_scoring_half_with_tie_sums_to_one(self):
        ps = {s: self.p("HIGHEST_SCORING_HALF", s) for s in ("1H", "2H", "TIE")}
        self.assertAlmostEqual(sum(ps.values()), 1, places=10)
        self.assertAlmostEqual(ps["TIE"], self.freq(lambda s: s[2] == s[3]), delta=0.005)
        self.assertAlmostEqual(ps["2H"], self.freq(lambda s: s[3] > s[2]), delta=0.006)

    def test_ht_ft_nine_way_sums_to_one_and_matches_mc(self):
        sels = C.COMBO_SELECTIONS["HT_FT"]; self.assertEqual(len(sels), 9)
        rows, _ = C.price(FG + [combo("HT_FT", s) for s in sels], totals_order=ok)
        self.assertAlmostEqual(sum(r["p"] for r in rows), 1, places=6)
        hh = next(r for r in rows if r["selection"] == "HOME/HOME")["p"]
        self.assertAlmostEqual(hh, self.freq(lambda s: s[0] > 0 and s[0] + s[1] > 0), delta=0.005)
        self.assertTrue(all(r["market_basis"] == "DK_NO_VIG_FULL_GROUP" for r in rows))
        self.assertAlmostEqual(sum(r["market_p"] for r in rows), 1, places=12)

    def test_win_margin_bands_partition(self):
        bands = ["HOME:1-5", "HOME:6-10", "HOME:11+", "AWAY:1-5", "AWAY:6+"]
        self.assertAlmostEqual(sum(self.p("WIN_MARGIN", b) for b in bands), 1, places=9)
        sf = math.sqrt(F["sd_m1"] ** 2 + F["sd_m2"] ** 2 + 2 * F["rho_m"] * F["sd_m1"] * F["sd_m2"])
        tie = Phi(0.5 / sf - 10 / sf) - Phi(-0.5 / sf - 10 / sf)
        self.assertAlmostEqual(self.p("WIN_MARGIN", "HOME:1-5"), (Phi((5.5 - 10) / sf) - Phi((0.5 - 10) / sf)) / (1 - tie), places=9)

    def test_cover_both_halves_needs_dk_half_lines(self):
        _, sk = C.price(FG + [combo("COVER_BOTH_HALVES", "HOME")], totals_order=ok)
        self.assertEqual([s["reason"] for s in sk], ["NO_DK_HALF_LINES"])
        hl = [row("SPREAD", "-5.5", period="1H"), row("SPREAD", "-4.5", period="2H")]
        p = self.p("COVER_BOTH_HALVES", "HOME", hl)
        self.assertAlmostEqual(p, self.freq(lambda s: s[0] - 5.5 > 0 and s[1] - 4.5 > 0), delta=0.005)
        _, sk = C.price(FG + [row("SPREAD", "-5", period="1H"), hl[1], combo("COVER_BOTH_HALVES", "HOME")], totals_order=ok)
        self.assertEqual([s["reason"] for s in sk], ["WHOLE_HALF_LINE_UNSUPPORTED"])

    def test_partial_group_is_vig_inclusive(self):
        rows, _ = C.price(FG + [combo("WIN_BOTH_HALVES", "HOME", "-120")], totals_order=ok)
        self.assertIsNone(rows[0]["market_p"]); self.assertEqual(rows[0]["market_basis"], "VIG_INCLUSIVE_PARTIAL_GROUP")
        self.assertAlmostEqual(rows[0]["ev"], rows[0]["p"] * (1 + 100 / 120) - 1, places=12)


class Refusals(unittest.TestCase):
    def reasons(self, b, order=ok):
        return sorted(s["reason"] for s in C.price(b, totals_order=order)[1])

    def test_conflicting_fg_anchor_skips_the_second_half_in_either_order(self):
        for first, second in (("150", "142"), ("142", "150")):
            priced, skipped = C.price(
                [row("SPREAD", "-10"), row("TOTAL", first), row("TOTAL", second),
                 row("TOTAL", "79.5", period="2H"), combo("HT_FT", "HOME/HOME")],
                totals_order=ok)
            self.assertEqual(priced, [])
            self.assertEqual([s["reason"] for s in skipped], ["FG_ANCHOR_CONFLICT"] * 2)
        priced, _ = C.price(FG + [row("TOTAL", "150"), row("TOTAL", "79.5", period="2H")], totals_order=ok)
        self.assertEqual(len(priced), 1)

    def test_named_refusals(self):
        b = [row("TOTAL", "79.5", period="2H"), combo("HT_FT", "HOME/HOME")]
        self.assertEqual(self.reasons(b), ["NO_FG_ANCHOR"] * 2)
        b = FG + [combo("RACE_TO_X", "HOME:20"), combo("ODD_EVEN", "ODD"), row("ALT_SPREAD", "-7.5", period="2H"),
                  combo("HT_FT", "HOME/DRAW"), combo("WIN_MARGIN", "HOME:0-5"), combo("HT_FT", "HOME/HOME", "abc"),
                  row("TOTAL", "79.5", period="2H")]
        self.assertEqual(self.reasons(b, lambda _: None),
                         ["NO_MODEL_C2H_SCOPE", "NO_MODEL_C2H_SCOPE", "NO_MODEL_NO_POSSESSION_DATA", "PRICE_INVALID",
                          "SELECTION_INVALID", "SELECTION_INVALID", "TOTALS_ORDER_UNVERIFIED"])

    def test_1h_and_fg_rows_are_not_priced_and_input_not_mutated(self):
        b = FG + [row("SPREAD", "-5.5", period="1H")]; before = copy.deepcopy(b)
        self.assertEqual(C.price(b, totals_order=ok), ([], []))
        self.assertEqual(b, before)

    def test_swap_order(self):
        b = FG + [row("TOTAL", "79.5", "-130", "+110", "2H")]
        r = C.price(b, totals_order=lambda _: "swap")[0][0]
        self.assertEqual(r["price_over"], 110)

    def test_games_do_not_share_anchors(self):
        b = FG + [row("TOTAL", "79.5", period="2H", home="Other")]
        self.assertEqual(self.reasons(b), ["NO_FG_ANCHOR"])


if __name__ == "__main__":
    unittest.main()
