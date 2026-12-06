"""Synthetic tests only (no real prices)."""
import csv, json, math, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leans as L


def st(pid, season, week, team="KC", pos="RB", td=0, ptd=0, att=0, cmp=0, rr=0, name="Joe Back"):
    return dict(pid=pid, name=name, pos=pos, season=season, week=week, team=team, td=td, ptd=ptd, att=att, cmp=cmp, rr=rr)


class Units(unittest.TestCase):
    def test_abbr(self):
        self.assertEqual(L.abbr("LA Chargers"), "LAC")
        self.assertEqual(L.abbr("LA Rams"), "LA")
        self.assertEqual(L.abbr("NY Giants"), "NYG")
        self.assertEqual(L.abbr("KC Chiefs"), "KC")
        self.assertEqual(L.abbr("JAC"), "JAX")

    def test_poisson_and_devig(self):
        self.assertAlmostEqual(L.pois_ge(0.5, 1), 1 - math.exp(-0.5))
        self.assertAlmostEqual(L.devig_power(L.implied(-110), L.implied(-110)), 0.5, places=6)

    def test_point_in_time_prior(self):
        g = [st("a", 2026, w, td=1 if w == 5 else 0) for w in range(1, 6)]
        pr = L.prior_games(g, 2026, 5)
        self.assertEqual([r["week"] for r in pr], [1, 2, 3, 4])      # week 5 TD not visible
        P = {"ATD": dict(k=2, prior_mean={"RB": 0.3}, sd_a=0, sd_b=0)}
        p = L.prop_prob("ATD", P, pr, "RB", 0.5)
        self.assertAlmostEqual(p, 1 - math.exp(-(0 + 2 * 0.3) / 6))
        self.assertIsNone(L.prop_prob("ATD", P, pr[:2], "RB", 0.5))    # fewer than 3 games

    def test_record_labels_every_row(self):
        rows = [dict(player="", team="", game="KC Chiefs @ LA Rams", market="Spread", line="-2.5", over_price="-110", under_price="-110", capture_time_ct=""),
                dict(player="Joe Back", team="KC", game="KC Chiefs @ LA Rams", market="Anytime TD", line="", over_price="+150", under_price="", capture_time_ct=""),
                dict(player="Joe Back", team="KC", game="KC Chiefs @ LA Rams", market="Receptions", line="3.5", over_price="-110", under_price="-110", capture_time_ct=""),
                dict(player="KC Chiefs D/ST", team="KC", game="KC Chiefs @ LA Rams", market="Anytime TD", line="", over_price="+900", under_price="", capture_time_ct=""),
                dict(player="", team="", game="KC Chiefs @ LA Rams", market="1Q Total", line="10.5", over_price="-110", under_price="-110", capture_time_ct="")]
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows); f.close()
        stats = [st("a", 2026, w) for w in range(1, 5)]
        games = [dict(season="2026", week="5", game_type="REG", home_team="LA", away_team="KC", location="Home",
                      result="", home_score="", away_score="", total="")]
        params = dict(props={"ATD": dict(k=2, prior_mean={"RB": 0.3}, sd_a=0, sd_b=0)},
                      game=dict(lam=8, sd_margin=13.0, sd_total=13.0, sd_team=9.6))
        out, cen = L.record(f.name, stats, games, params, 2026, 5, "t")
        st_ = [r["status"] for r in out]
        self.assertEqual(st_[0], "GAME")
        self.assertEqual(st_[1], "ATD|NOT_TWO_SIDED")
        self.assertIn(out[1]["lean"], ("OVER/YES_VS_RAW", "NO_LEAN_BELOW_RAW_PRICE"))
        self.assertEqual(st_[2], "N2_MARKET_SEE_N2_RECORD")
        self.assertEqual(st_[3], "NO_MODEL_DST|NOT_TWO_SIDED")
        self.assertEqual(st_[4], "NO_MODEL_MARKET_PRICE_RECORDED")
        self.assertTrue(all(r["status"] for r in out))
        # home spread -2.5 with no ratings: margin = HFA 1.5 -> P(home covers -2.5) < 0.5
        self.assertLess(out[0]["model_p_over"], 0.5)


if __name__ == "__main__":
    unittest.main()
