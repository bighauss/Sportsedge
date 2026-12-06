"""EV-doubt diagnostic tests (A3 + A3.1 repairs, audit #57 c7449148301). Synthetic rows only."""
import csv, json, tempfile, unittest
from pathlib import Path

import c1_calibration as C
import ev_doubt as D
import test_c1_calibration as T                               # fixture helpers (module import: no duplicate tests)

NAN, INF = float("nan"), float("inf")


class Prices(unittest.TestCase):
    def test_invalid_prices_rejected_no_crash(self):
        for p in (0, 50, -99, 99, NAN, INF, -INF, True, False, 1.5, -110.5, 100001, None, "x"):
            self.assertFalse(D.price_ok(p), p)
            with self.assertRaises(ValueError):                 # never ZeroDivisionError, never a silent flag
                D.ev_doubt(dict(model_p=0.5, price=p))
        for p in (100, -100, 259, -166, 100000, -100000):
            self.assertTrue(D.price_ok(p), p)
        for s, want in (("+259", 259), ("-110", -110), (" 120 ", 120), ("0", None), ("+50", None), ("nan", None),
                        ("inf", None), ("1e3", None), ("-110.0", None), ("abc", None), ("", None)):
            self.assertEqual(D.parse_price(s), want, s)

    def test_threshold_boundary_recomputed(self):
        self.assertTrue(D.ev_doubt(dict(model_p=0.369, price=259, ev=-1)))          # NAU ML +259: EV +32%
        self.assertFalse(D.ev_doubt(dict(model_p=0.632, price=-166, ev=0.9)))       # Colorado ML -166: EV +1.3%
        self.assertTrue(D.ev_doubt(dict(model_p=0.55, price=100)))                  # exactly +10%: flagged
        self.assertFalse(D.ev_doubt(dict(model_p=0.5499, price=100)))


class Stacks(unittest.TestCase):
    def test_direction_side_duplicate(self):
        rows = [dict(sport="CBB", game="ISU @ UT", pick="Under 152.5"), dict(sport="CBB", game="ISU @ UT", pick="Utah Tech Under 78.5"),
                dict(sport="CBB", game="ISU @ UT", pick="1H Under 72.5"), dict(sport="CBB", game="X @ Y", pick="Over 140.5"),
                dict(sport="CBB", game="USM @ ORST", pick="1H Southern Miss +10.5"),
                dict(sport="CBB", game="USM @ ORST", pick="Southern Miss +18.5"),
                dict(sport="CBB", game="USM @ ORST", pick="Oregon State ML"),
                dict(sport="CBB", game="X @ Y", pick="Overton ML"), dict(sport="CBB", game="X @ Y", pick="Overton ML")]
        self.assertEqual(D.stacks(rows), {0, 1, 2})
        self.assertEqual(D.side_stacks(rows), {4, 5, 7, 8})
        self.assertEqual(D.duplicates(rows), {7, 8})
        self.assertEqual(D.side_team("Northern Arizona ML"), "Northern Arizona")
        self.assertIsNone(D.side_team("Southern Miss Over 69.5"))

    def test_annotate_counts(self):
        d = Path(tempfile.mkdtemp()); f = d / "picks.csv"
        f.write_text("sport,game,pick,price,model_p\nCBB,A @ B,Under 150.5,-106,0.643\nCBB,A @ B,B Under 75.5,-125,0.66\n"
                     "CBB,C @ D,D -3.5,-110,0.53\nCBB,C @ D,bad,0,0.5\nCBB,C @ D,D -4.5,+50,0.5\n")
        cnt = D.annotate(type("A", (), dict(card=str(f), out=str(d / "o.csv")))())
        self.assertEqual(dict(cnt), {"EV_GE_10PCT": 2, "DIRECTIONAL_STACK": 2, "SAME_SIDE_STACK": 2,
                                     "INVALID_PRICE_OR_PROBABILITY": 2})
        self.assertEqual([r["doubt_flags"] for r in csv.DictReader(open(d / "o.csv"))],
                         ["EV_GE_10PCT;DIRECTIONAL_STACK", "EV_GE_10PCT;DIRECTIONAL_STACK", "SAME_SIDE_STACK",
                          "INVALID_PRICE_OR_PROBABILITY", "INVALID_PRICE_OR_PROBABILITY;SAME_SIDE_STACK"])


class Tool:                                                        # verifies every card hash before tip
    @staticmethod
    def verified_before(files, sha, t, repo):
        return C.aware("2026-12-06T15:30:00Z"), []


class ScorerA3(unittest.TestCase):
    def setUp(self):
        self.h = T.C1("test_params_pinned"); self.h.setUp()
        self.orig = (C.load_receipt_tool, C.A3_STOP_ROWS, C.A3_STOP_GAMES, C.A3_REGISTERED_UTC)
        C.load_receipt_tool = lambda path: Tool

    def tearDown(self):
        C.load_receipt_tool, C.A3_STOP_ROWS, C.A3_STOP_GAMES, C.A3_REGISTERED_UTC = self.orig

    def run_(self, specs, as_of="2026-12-07T00:00:00Z"):
        o = self.h.score_sv(specs[0], [self.h.d / "ptr.json"], ["--receipt-tool", "x", "--as-of", as_of]
                            + sum([["--slate", s] for s in specs[1:]], []))
        return o

    def games(self, n, rows_per=1, tip="2026-12-06T19:00Z", card="c1", created="2026-12-06T15:00:00Z", y=0.0, **kw):
        rs = [self.h.r(f"E{g}", tip, bet=f"ML|{i}|", price=259, mp=0.369, y=y, card=card, **kw)
              for g in range(n) for i in range(rows_per)]
        return self.h.slate(rs, T.rc("2026-12-06", card, created))

    def test_invalid_price_rows_quarantined(self):
        rs = [self.h.r(f"E{i}", "2026-12-06T19:00Z", price=p) for i, p in enumerate((0, 50, INF, True, -110))]
        o = self.run_([self.h.slate(rs, T.rc("2026-12-06", "c1", "2026-12-06T15:00:00Z"))])
        self.assertEqual(o["census"]["INVALID_PRICE"], 4); self.assertEqual(o["census"]["SCORED"], 1)

    def test_one_game_interval_withheld_for_both_endpoints(self):
        o = self.run_([self.games(1, rows_per=2)])["ev_doubt_test"]["decision_stage"]
        self.assertEqual(o["status"], "EXPLORATORY_BEFORE_STOP")
        for k in ("H_A_model_minus_market_ll", "H_B_won_minus_model"):
            self.assertEqual((o[k]["ci"], o[k]["status"]), (None, "WITHHELD_UNDER_5_GAMES"), k)
        o = self.run_([self.games(6)])["ev_doubt_test"]["decision_stage"]
        self.assertEqual(o["H_B_won_minus_model"]["status"], "EXPLORATORY_UNDER_30_GAMES")
        self.assertEqual(o["H_B_won_minus_model"]["level"], 1 - C.ALPHA_A3)

    def test_rows_bound_to_hashed_card_bytes(self):
        base = lambda: [self.h.r("E1", "2026-12-06T19:00Z", price=259, mp=0.369)]
        rc = lambda: T.rc("2026-12-06", "c1", "2026-12-06T15:00:00Z")
        for tamper, why in ((dict(model_p=0.9), "ROW_FIELDS_DIFFER_FROM_HASHED_CARD"),
                            (dict(price=500), "ROW_FIELDS_DIFFER_FROM_HASHED_CARD"),
                            (dict(market_p=0.1), "ROW_FIELDS_DIFFER_FROM_HASHED_CARD"),
                            (dict(pick="E1 +3.5"), "ROW_NOT_IN_HASHED_CARD"),
                            (dict(bet_type="SPREAD|0|"), "ROW_NOT_IN_HASHED_CARD")):
            o = self.run_([self.h.slate(base(), rc(), tamper=tamper)])
            self.assertEqual(o["census"].get(why), 1, tamper); self.assertNotIn("SCORED", o["census"])
        o = self.run_([self.h.slate(base(), rc(), with_card=False)])
        self.assertEqual(o["census"], {"CARD_BYTES_NOT_SUPPLIED": 1})
        spec = self.h.slate(base(), rc())
        Path(spec.split(":")[2]).write_text(Path(spec.split(":")[2]).read_text() + "\n")      # card bytes altered
        self.assertEqual(self.run_([spec])["census"], {"CARD_BYTES_SHA_MISMATCH": 1})

    def test_first_crossing_freezes_cohort(self):
        C.A3_STOP_ROWS, C.A3_STOP_GAMES = 3, 3
        a = self.games(3, tip="2026-12-06T19:00Z", card="c1")
        b = self.h.slate([self.h.r("L1", "2026-12-06T23:00Z", price=259, mp=0.369, y=1.0, card="c2")],
                         T.rc("2026-12-06", "c2", "2026-12-06T16:00:00Z"))
        o = self.run_([a, b])["ev_doubt_test"]["decision_stage"]
        self.assertEqual((o["status"], o["rows"], o["games"]), ("DECISION_COHORT_FROZEN", 3, 3))
        self.assertEqual(o["crossed_at_tip_utc"], "2026-12-06T19:00:00+00:00")
        self.assertEqual(o["decision"], "NOT_BOTH_PASS")                 # intervals withheld under 5 games: no pass

    def test_deadline_shortfall_inconclusive(self):
        o = self.run_([self.games(2)], as_of="2027-02-01T06:00:00Z")["ev_doubt_test"]["decision_stage"]
        self.assertEqual((o["status"], o["decision"]), ("INCONCLUSIVE_DEADLINE_SHORTFALL", None))
        o = self.run_([self.games(2)], as_of="2027-02-01T05:59:59Z")["ev_doubt_test"]["decision_stage"]
        self.assertEqual(o["status"], "EXPLORATORY_BEFORE_STOP")

    def test_no_retroactive_enrollment(self):
        C.A3_REGISTERED_UTC = "2026-12-06T15:30:00Z"
        early = self.games(2, card="c1", created="2026-12-06T15:00:00Z")
        o = self.run_([early])["ev_doubt_test"]
        self.assertEqual((o["not_enrolled_receipt_before_registration"], o["decision_stage"]["rows"]), (2, 0))
        self.assertEqual(o["descriptive"]["primary_sha_verified"]["EV_DOUBT"]["n"], 2)    # still described, not enrolled
        json.dumps(o)


if __name__ == "__main__":
    unittest.main()
