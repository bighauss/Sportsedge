"""CBB-R1a challenger: team totals repriced at team SD = sd_total * 0.60 on the SAME admitted rows. PAPER/0u."""
import math, os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_pricing as PR  # noqa: E402
import cbbd_native_score_model as NM  # noqa: E402
import cbb_r1_challenger as R1  # noqa: E402

CARD = {"rows": [{"game_id": "g1", "status": "PROJECTED",
                  "projection": {"home_points": 78.0, "away_points": 70.0, "margin": 8.0, "total": 148.0}}]}


def tt(kind, line, pa=-110, pb=-110):
    ma, mb, _ = NM.no_vig(pa, pb)
    return {"game_id": "g1", "kind": kind, "line": line, "sides": ("over", "under"), "price": (pa, pb),
            "model_prob": (0.5, 0.5), "push": 0.0, "market_novig": (ma, mb), "captured_utc": "2026-12-13T14:00:00Z"}


class R1Challenger(unittest.TestCase):
    def test_factor_is_registered_constant(self):
        self.assertEqual(R1.TEAM_TOTAL_SD_FACTOR, 0.60)

    def test_reprices_team_totals_at_060(self):
        cfg = PR.make_config()
        rows = R1.reprice(CARD, [tt("team_total_home", 74.5)], cfg)
        self.assertEqual(len(rows), 1)
        sd = cfg["sd_total"] * 0.60
        over, push, under = NM._line_probs(78.0, sd, 74.5)
        self.assertAlmostEqual(rows[0]["r1_prob"][0], over, places=12)
        self.assertAlmostEqual(rows[0]["r1_prob"][1], under, places=12)
        f_over, _, f_under = NM._line_probs(78.0, cfg["sd_total"] * cfg["team_total_sd_factor"], 74.5)
        self.assertAlmostEqual(rows[0]["frozen_prob"][0], f_over, places=12)
        self.assertGreater(rows[0]["r1_prob"][0], rows[0]["frozen_prob"][0])  # tighter SD -> further from 50%
        self.assertEqual(rows[0]["r1_ev"][0], NM.ev_per_unit(over, push, -110))
        self.assertEqual(rows[0]["label"], "CHALLENGER_CBB_R1A_PAPER_0U_NOT_CARD")

    def test_away_uses_away_points_and_integer_line_pushes(self):
        rows = R1.reprice(CARD, [tt("team_total_away", 70.0)], PR.make_config())
        self.assertGreater(rows[0]["push"], 0)
        self.assertAlmostEqual(rows[0]["r1_prob"][0], rows[0]["r1_prob"][1], places=12)

    def test_other_kinds_and_unprojected_games_ignored(self):
        rows = [dict(tt("team_total_home", 74.5), kind="alt_total"),
                dict(tt("team_total_home", 74.5), game_id="g9")]
        self.assertEqual(R1.reprice(CARD, rows, PR.make_config()), [])

    def test_inputs_not_mutated(self):
        row = tt("team_total_home", 74.5); before = dict(row)
        R1.reprice(CARD, [row], PR.make_config())
        self.assertEqual(row, before)


if __name__ == "__main__":
    unittest.main()
