"""Owner lane caps on the CBB card (Dec 12 2026, #687). PAPER / 0u.

Among the ranked positive-EV plays: at most 3 per game, one per (game, cluster). Cluster: SIDE|home or
SIDE|away (spread, moneyline, alt spread), PTS (total, alt total, team totals, either direction:
owner ruling Dec 21 2026, at most one points play per game).
Capped plays are listed with a named reason; the all-priced-sides diagnostic table is unchanged.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_run_it as R  # noqa: E402


def r(gid, market, side, ev, line=None):
    return dict(game_id=gid, market=market, side=side, independent_ev=ev, line=line)


class CbbLaneCaps(unittest.TestCase):
    def test_cluster_and_game_caps(self):
        rows = [r(1, "spread", "home", .09, -3), r(1, "moneyline", "home", .08), r(1, "total", "under", .07, 140),
                r(1, "team_total_home", "under", .06, 70), r(1, "spread", "away", .05, 3),
                r(1, "alt_total", "over", .04, 135), r(2, "total", "over", .03, 150), r(2, "spread", "home", -.01, -2)]
        ranked, capped = R.cbb_lane_caps(rows)
        self.assertEqual([(x["game_id"], x["market"], x["side"]) for x in ranked],
                         [(1, "spread", "home"), (1, "total", "under"), (1, "spread", "away"), (2, "total", "over")])
        self.assertEqual([(x["market"], why.split(":")[0]) for x, why in capped],
                         [("moneyline", "STACK_CAP_CLUSTER"), ("team_total_home", "STACK_CAP_CLUSTER"),
                          ("alt_total", "STACK_CAP_CLUSTER")])

    def test_cluster_names(self):
        self.assertEqual(R.cbb_cluster(r(1, "moneyline", "away", 1)), (1, "SIDE|away"))
        self.assertEqual(R.cbb_cluster(r(1, "team_total_away", "over", 1)), (1, "PTS"))

    def test_one_points_play_per_game_either_direction(self):
        rows = [r(1, "total", "over", .05, 150), r(1, "team_total_home", "under", .04, 70),
                r(1, "spread", "home", .03, -2), r(2, "team_total_away", "over", .02, 66)]
        ranked, capped = R.cbb_lane_caps(rows)
        self.assertEqual([(x["game_id"], x["market"]) for x in ranked], [(1, "total"), (1, "spread"), (2, "team_total_away")])
        self.assertEqual([(x["market"], why.split(":")[0]) for x, why in capped], [("team_total_home", "STACK_CAP_CLUSTER")])

    def test_render_lists_capped_with_reason(self):
        import inspect
        src = inspect.getsource(R.render_ev_report)
        self.assertIn("cbb_lane_caps(", src)
        self.assertIn("Capped by owner lane rules", src)


if __name__ == "__main__":
    unittest.main()
