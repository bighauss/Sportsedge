"""ML-1 tests: calibrated NFL margin->win probability (synthetic inputs only)."""
import unittest
from nfl_ml_recal import p_home_win, reprice, SD_ML


class MLRecal(unittest.TestCase):
    def test_fitted_constant(self):
        self.assertEqual(SD_ML, 11.1)

    def test_dog_win_rates_match_history_not_runner(self):
        # nflverse REG 2010-25: +7 dogs won 24.2%, +9.5 dogs 18.2%; runner (sd 13.5) said 30.2% / 24.1%.
        self.assertAlmostEqual(1 - p_home_win(7.0), 0.264, places=3)
        self.assertAlmostEqual(1 - p_home_win(9.5), 0.196, places=3)
        self.assertAlmostEqual(p_home_win(0.0), 0.5)

    def test_reprice_only_full_game_moneyline(self):
        rows = [dict(game="A@B", market="Moneyline", pick="A ML", odds=200, p_model=.40, p_market=.30, ev_raw=.2, ev_blend=.01),
                dict(game="A@B", market="Moneyline", pick="B ML", odds=-250, p_model=.60, p_market=.70, ev_raw=-.1, ev_blend=-.02),
                dict(game="A@B", market="Total", pick="Over 40", odds=-110, p_model=.6, p_market=.5, ev_raw=.1, ev_blend=.01)]
        out = reprice(rows, {"A@B": (17.0, 24.0)}, weight=0.25)   # home B by 7
        a = out[0]
        self.assertAlmostEqual(a["p_model"], 1 - p_home_win(7.0))
        self.assertAlmostEqual(a["ev_raw"], a["p_model"] * 3.0 - 1)
        self.assertAlmostEqual(a["ev_blend"], (0.25 * a["p_model"] + 0.75 * .30) * 3.0 - 1)
        self.assertEqual(a["pricing"], "ML1_SD11.1_UNVALIDATED_CHALLENGER")
        self.assertEqual(out[2], rows[2])

    def test_team_matching_is_exact_after_strip(self):
        for game, pick in (("A @ B", "B ML"), ("Dallas@Los Angeles", "Los Angeles ML"), ("Dallas @ Los Angeles", "Los Angeles")):
            out = reprice([dict(game=game, market="Moneyline", pick=pick, odds=-150, p_model=.6, p_market=.58)],
                          {game: (17.0, 24.0)}, weight=.3)
            self.assertAlmostEqual(out[0]["p_model"], p_home_win(7.0), msg=pick)
        out = reprice([dict(game="LA@LAC", market="Moneyline", pick="LA ML", odds=150, p_model=.4, p_market=.4)],
                      {"LA@LAC": (17.0, 24.0)}, weight=.3)
        self.assertAlmostEqual(out[0]["p_model"], 1 - p_home_win(7.0))

    def test_unknown_team_and_bad_odds_refused(self):
        with self.assertRaises(ValueError):
            reprice([dict(game="BUF@KC", market="Moneyline", pick="Kansas City ML", odds=-150, p_model=.6, p_market=.58)],
                    {"BUF@KC": (17.0, 24.0)}, weight=.3)
        for o in (0, 50, -50):
            with self.assertRaises(ValueError):
                reprice([dict(game="A@B", market="Moneyline", pick="A ML", odds=o, p_model=.4, p_market=.4)],
                        {"A@B": (24.0, 17.0)}, weight=.3)


if __name__ == "__main__":
    unittest.main()
