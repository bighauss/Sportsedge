import csv, math, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cbb_model_v24_challenger as M

PROJ = dict(home_pts=75.0, away_pts=72.0, margin=3.0, total=147.0, poss=M.LEAGUE["tempo"], notes=[])


def write(path, header, rows):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(header); w.writerows(rows)


class Fixes(unittest.TestCase):
    def test_sds_sized_from_audit_maes(self):
        self.assertGreaterEqual(M.SD_TOTAL, 1.2533 * 13.74 - 0.5)
        self.assertGreaterEqual(M.SD_TT, 1.2533 * 8.25 - 0.1)
        self.assertAlmostEqual(M.SD_H1, M.SD_TOTAL * math.sqrt(M.H1_FRAC), places=9)
        self.assertGreater(M.SD_H1, 11.0)

    def test_push_is_priced_for_integer_lines(self):
        w, p = M.model_outcomes(PROJ, "spread", "home", -3)
        self.assertGreater(p, 0.02)
        w2, p2 = M.model_outcomes(PROJ, "spread", "away", 3)
        self.assertAlmostEqual(w + w2 + p, 1.0, places=12)
        wo, po = M.model_outcomes(PROJ, "total", "over", 147)
        wu, pu = M.model_outcomes(PROJ, "total", "under", 147)
        self.assertAlmostEqual(wo + wu + po, 1.0, places=12)
        self.assertEqual(M.model_outcomes(PROJ, "spread", "home", -2.5)[1], 0.0)
        self.assertEqual(M.model_outcomes(PROJ, "ml", "home", 0)[1], 0.0)

    def test_price_row_push_basis(self):
        pw, pp = 0.45, 0.04
        r = M.price_row(pw, -110, -110, pp)
        dec = M.am_to_dec(-110)
        self.assertAlmostEqual(r["raw_ev"], pw * (dec - 1) - (1 - pw - pp), places=12)
        self.assertAlmostEqual(r["model_p"], pw / (1 - pp), places=12)
        with self.assertRaises(ValueError):
            M.price_row(0.7, -110, -110, 0.4)

    def test_injury_with_explicit_role_does_not_crash_or_use_stale_player(self):
        home = {"team": "H", "venue_hca": None}
        away = {"team": "A"}
        players = {"H": [{"player": "Star", "usage_rank": 1}, {"player": "Bench", "usage_rank": 9}]}
        inj = {"H": [{"player": "Bench", "status": "out", "role": "rotation"},
                     {"player": "Star", "status": "out", "role": "top2"}]}
        adj, notes = M.adjustments({"neutral": 1}, home, away, inj, players)
        # rotation: 0.75; top2 with usage_rank 1: 3.0 * 1.2 = 3.6
        self.assertAlmostEqual(adj["home"], -(0.75 + 3.6), places=9)

    def test_card_survives_bad_prop_price_and_keeps_diagnostics_at_w0(self):
        with tempfile.TemporaryDirectory() as d:
            write(os.path.join(d, "teams.csv"), ["team", "games", "adjoe", "adjde", "adj_t"],
                  [["Home U", 20, 112, 98, 68], ["Away U", 20, 100, 106, 66]])
            write(os.path.join(d, "players.csv"), ["player", "team", "mpg", "usg", "pts40", "reb40", "ast40", "tpm40"],
                  [["Star Guy", "Home U", 32, 28, 24, 6, 5, 3]])
            write(os.path.join(d, "games.csv"), ["game_id", "home", "away", "neutral"], [["g1", "Home U", "Away U", 0]])
            write(os.path.join(d, "injuries.csv"), ["team", "player", "status"], [])
            write(os.path.join(d, "odds.csv"), ["game_id", "market", "side", "line", "price_american", "opp_price_american"],
                  [["g1", "total", "over", 120.5, -110, -110], ["g1", "total", "under", 120.5, -110, -110]])
            write(os.path.join(d, "props.csv"), ["game_id", "player", "stat", "line", "over_price", "under_price"],
                  [["g1", "Star Guy", "pts", 12.5, 50, -110]])  # 50 is not a valid American price
            res = M.run_card({k: os.path.join(d, k + ".csv") for k in ("teams", "players", "games", "injuries", "odds", "props")},
                             out_dir=os.path.join(d, "out"))
            self.assertTrue(any("NO_PRICE_PAIR" in x for x in res["dropped"]))
            self.assertEqual(M.W_MODEL_MKT, 0.0)
            for r in res["rows"]:
                self.assertNotEqual(r["status"], "PAPER_0U")  # w=0: blend EV is vig only, never a ranked bet
                self.assertEqual(r["status"], "DIAGNOSTIC_NO_BLEND_EDGE")
            self.assertTrue(res["rows"])


if __name__ == "__main__":
    unittest.main()
