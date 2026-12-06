import csv, json, os, tempfile, unittest
import mc1

M = {"table": {"-3.0": 0.6}, "logistic": [0.0, -0.145, 0.0]}
HDR = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]


def cap(rows):
    fd, p = tempfile.mkstemp(suffix=".csv"); os.close(fd)
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(HDR); w.writerows(rows)
    return p


G = "KC Chiefs @ LA Rams"


class T(unittest.TestCase):
    def test_tt_sum_flag_and_side(self):
        p = cap([["", "", G, "Total", "47.5", "-110", "-110", ""], ["", "KC", G, "Team Total", "22.5", "-110", "-110", ""],
                 ["", "LA", G, "Team Total", "22.5", "-110", "-110", ""]])
        fl, c = mc1.flag_file(p, M)
        self.assertEqual([(x["family"], x["side"]) for x in fl], [("TT_SUM", "UNDER")])
        self.assertEqual(c["TT_SUM_EVALUATED"], 1)

    def test_tt_within_tol_no_flag(self):
        p = cap([["", "", G, "Total", "45.5", "-110", "-110", ""], ["", "KC", G, "Team Total", "22.5", "-110", "-110", ""],
                 ["", "LA", G, "Team Total", "22.5", "-110", "-110", ""]])
        self.assertEqual(mc1.flag_file(p, M)[0], [])

    def test_ml_spread_cheap_side(self):
        # home -3: map says 0.60; ML home no-vig ~0.50 -> home is cheap
        p = cap([["", "", G, "Spread", "-3", "-110", "-110", ""], ["", "", G, "Moneyline", "", "-110", "-110", ""]])
        fl, c = mc1.flag_file(p, M)
        self.assertEqual(fl[0]["side"], "HOME"); self.assertEqual(c["ML_SPREAD_MAP_TABLE"], 1)

    def test_missing_markets_are_no_data(self):
        p = cap([["", "", G, "Spread", "-3", "-110", "-110", ""]])
        fl, c = mc1.flag_file(p, M)
        self.assertEqual((c["TT_SUM_NO_DATA"], c["ML_SPREAD_NO_DATA"], c["LADDER_NO_DATA"]), (1, 1, 1))

    def test_outcomes_and_push(self):
        g = {"home_score": "24", "away_score": "21"}
        self.assertEqual(mc1.outcome({"market": "Total", "line": 45.0, "side": "UNDER"}, g), "PUSH")
        self.assertEqual(mc1.outcome({"market": "Total", "line": 44.5, "side": "UNDER"}, g), 0)
        self.assertEqual(mc1.outcome({"market": "Moneyline", "side": "HOME"}, g), 1)
        self.assertEqual(mc1.outcome({"market": "Spread", "line": -3.0, "side": "OVER/HOME"}, g), "PUSH")
        self.assertEqual(mc1.outcome({"market": "Spread", "line": -2.5, "side": "OVER/HOME"}, g), 1)


if __name__ == "__main__":
    unittest.main()
