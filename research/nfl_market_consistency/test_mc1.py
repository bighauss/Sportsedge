import csv, hashlib, json, os, tempfile, unittest
from datetime import datetime
import mc1

M = {"table": {"-3.0": 0.6}, "logistic": [0.0, -0.145, 0.0]}
HDR = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]
G = "KC Chiefs @ LA Rams"
K = {("LA", "KC"): (datetime(2026, 12, 6, 13, 0, tzinfo=mc1.ET), "13")}


def cap(rows):
    fd, p = tempfile.mkstemp(suffix=".csv"); os.close(fd)
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(HDR)
        w.writerows([r + ["09:00 AM"] if len(r) == 7 else r for r in rows])
    return p


def rec(p, **kw):
    d = dict(capture_file_sha256=hashlib.sha256(open(p, "rb").read()).hexdigest(), book="DraftKings",
             capture_date="2026-12-06", file_receipt_utc="2026-12-06T15:10:00Z")
    d.update(kw); return d


def run(rows, **kw):
    p = cap(rows); return mc1.flag_file(p, M, rec(p, **kw), K)


class T(unittest.TestCase):
    def test_tt_sum_flag_under(self):
        fl, c, q = run([["", "", G, "Total", "47.5", "-110", "-110"], ["", "KC", G, "Team Total", "22.5", "-110", "-110"],
                        ["", "LA", G, "Team Total", "22.5", "-110", "-110"]])
        self.assertEqual([(x["family"], x["side"]) for x in fl], [("TT_SUM", "UNDER")])

    def test_tt_juice_control_removes_flag(self):
        # lines sum 45 vs total 46.5 (gap -1.5) but TT over juice lifts each implied mean ~0.4 -> |gap| < 1.5
        fl, c, q = run([["", "", G, "Total", "46.5", "-110", "-110"], ["", "KC", G, "Team Total", "22.5", "-125", "+105"],
                        ["", "LA", G, "Team Total", "22.5", "-125", "+105"]])
        self.assertEqual(fl, []); self.assertEqual(c["TT_SUM_EVALUATED"], 1)

    def test_ml_spread_cheap_side_and_devig_set(self):
        fl, c, q = run([["", "", G, "Spread", "-3", "-110", "-110"], ["", "", G, "Moneyline", "", "-110", "-110"]])
        self.assertEqual(fl[0]["side"], "HOME"); self.assertEqual(set(fl[0]["p_novig"]), {"power", "mult", "shin"})

    def test_conflicting_duplicate_quarantined(self):
        fl, c, q = run([["", "", G, "Spread", "-3", "-110", "-110"], ["", "", G, "Spread", "-3.5", "-110", "-110"],
                        ["", "", G, "Moneyline", "", "-110", "-110"]])
        self.assertEqual(fl, []); self.assertEqual(c["ML_SPREAD_DUPLICATE_CONFLICT"], 1)

    def test_identical_duplicate_collapses(self):
        fl, c, q = run([["", "", G, "Spread", "-3", "-110", "-110"], ["", "", G, "Spread", "-3", "-110", "-110"],
                        ["", "", G, "Moneyline", "", "-110", "-110"]])
        self.assertEqual(len(fl), 1)

    def test_receipt_hash_mismatch_fails_closed(self):
        p = cap([["", "", G, "Total", "47.5", "-110", "-110"]])
        with self.assertRaises(SystemExit):
            mc1.flag_file(p, M, rec(p, capture_file_sha256="0" * 64), K)

    def test_not_pre_kickoff_quarantined(self):
        fl, c, q = run([["", "", G, "Total", "47.5", "-110", "-110", "12:30 PM"]])
        self.assertEqual(c["NOT_PRE_KICKOFF"], 1)

    def test_quote_skew_quarantined(self):
        fl, c, q = run([["", "", G, "Total", "47.5", "-110", "-110", "08:00 AM"],
                        ["", "", G, "Spread", "-3", "-110", "-110", "09:00 AM"]])
        self.assertEqual(c["QUOTE_SKEW"], 1)

    def test_ladder_direction_totals(self):
        # over 44.5 priced LESS likely than over 45.5 -> OVER 44.5 and UNDER 45.5 are the cheap legs
        fl, c, q = run([["", "", G, "Alt Total", "44.5", "+110", "-130"], ["", "", G, "Alt Total", "45.5", "-130", "+110"]])
        self.assertEqual(sorted((x["line"], x["side"]) for x in fl), [(44.5, "OVER"), (45.5, "UNDER")])

    def test_ladder_direction_spreads(self):
        # home -2.5 priced MORE likely than home -1.5 -> HOME -1.5 and AWAY -2.5 cheap
        fl, c, q = run([["", "", G, "Alt Spread", "-2.5", "-130", "+110"], ["", "", G, "Alt Spread", "-1.5", "+110", "-130"]])
        self.assertEqual(sorted((x["line"], x["side"]) for x in fl), [(-2.5, "AWAY"), (-1.5, "HOME")])

    def test_outcomes(self):
        g = {"home_score": "24", "away_score": "21"}
        self.assertEqual(mc1.outcome({"market": "Total", "line": 45.0, "side": "UNDER"}, g), "PUSH")
        self.assertEqual(mc1.outcome({"market": "Moneyline", "side": "HOME"}, g), 1)
        self.assertEqual(mc1.outcome({"market": "Spread", "line": -3.0, "side": "HOME"}, g), "PUSH")
        self.assertEqual(mc1.outcome({"market": "Alt Spread", "line": -2.5, "side": "AWAY"}, g), 0)
        self.assertEqual(mc1.outcome({"market": "Alt Spread", "line": -3.5, "side": "AWAY"}, g), 1)

    def test_shin_mult_close_to_power(self):
        p = mc1.novig_all("-150", "+130")
        self.assertTrue(all(0.55 < v < 0.6 for v in p.values()))


if __name__ == "__main__":
    unittest.main()
