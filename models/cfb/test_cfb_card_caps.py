"""Owner rulings Dec 12 2026 on the CFB card path (PAPER / 0u).

1. Lane caps: at most 3 ranked plays per game, and one position per (game, cluster). The cluster is
   the frozen model's own correlation signal (SIDE|team for ML / spread / 1H spread; PTS|UP or
   PTS|DOWN for full-game, 1H and team totals). The best-ranked row of a cluster is kept.
2. Bowl Overs: every Over lean in a postseason (bowl) game is labelled BIAS_SUSPECT_431 (the #431
   CFB totals bias: model +7.75 pts vs DK on the Dec 12 bowl slate) and is not shipped as a ranked edge.
Refused rows are withheld with a named reason, never dropped silently.
"""
import copy, datetime as dt, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cfb_run_it as R  # noqa: E402
from test_cfb_run_it import INTAKE, fixture  # noqa: E402


def row(gid, market, pick, ev, signal, direction=None, game="A @ B"):
    return {"gameId": gid, "game": game, "market": market, "pick": pick, "ev_blend": ev,
            "signal": signal, "direction": direction, "rank": 0, "stack_flag": ""}


class LaneCaps(unittest.TestCase):
    def test_one_per_cluster_best_kept(self):
        card = [row(1, "Spread", "B -3", .09, "1|SIDE|B"), row(1, "ML", "B", .08, "1|SIDE|B"),
                row(1, "Total", "Under 50", .05, "1|PTS|DOWN", "under")]
        kept, refused = R.lane_caps(card)
        self.assertEqual([r["pick"] for r in kept], ["B -3", "Under 50"])
        self.assertEqual([r["rank"] for r in kept], [1, 2])
        self.assertEqual(refused, [("A @ B", "ML B: STACK_CAP_CLUSTER: same game and cluster as a higher-ranked play")])

    def test_max_three_per_game(self):
        card = [row(1, "Spread", "B -3", .09, "1|SIDE|B"), row(1, "Total", "Under 50", .08, "1|PTS|DOWN", "under"),
                row(1, "1H Spread", "A +2", .07, "1|SIDE|A"), row(1, "B TT", "Under 20", .06, "1|PTS|DOWN2", "under"),
                row(2, "Spread", "D -1", .05, "2|SIDE|D", game="C @ D")]
        kept, refused = R.lane_caps(card)
        self.assertEqual([r["pick"] for r in kept], ["B -3", "Under 50", "A +2", "D -1"])
        self.assertEqual(refused, [("A @ B", "B TT Under 20: STACK_CAP_GAME: game already has 3 ranked plays")])
        self.assertEqual([r["rank"] for r in kept], [1, 2, 3, 4])

    def test_stack_flag_recomputed(self):
        card = [dict(row(1, "Spread", "B -3", .09, "1|SIDE|B"), stack_flag="STACK x2"),
                row(1, "ML", "B", .08, "1|SIDE|B")]
        kept, _ = R.lane_caps(card)
        self.assertEqual(kept[0]["stack_flag"], "")


class BowlOvers(unittest.TestCase):
    def test_bowl_over_leans_labelled_not_ranked(self):
        card = [row(7, "Total", "Over 55.5", .14, "7|PTS|UP", "over"),
                row(7, "1H Total", "Over 27.5", .05, "7|PTS|UP", "over"),
                row(7, "Total", "Under 55.5", .02, "7|PTS|DOWN", "under"),
                row(8, "Total", "Over 40.5", .03, "8|PTS|UP", "over", game="C @ D")]
        kept, refused = R.bowl_over_bias(card, bowl_ids={7})
        self.assertEqual([r["pick"] for r in kept], ["Under 55.5", "Over 40.5"])     # game 8 is not a bowl
        self.assertEqual([w.split(": ")[1] for _, w in refused], ["BIAS_SUSPECT_431"] * 2)
        self.assertTrue(all(w.startswith(("Total Over 55.5", "1H Total Over 27.5")) for _, w in refused))

    def test_run_withholds_bowl_over(self):
        cap = fixture()
        for g in cap["games"]:
            g["seasonType"] = "postseason"
        card, _, wh, _ = R.run(copy.deepcopy(INTAKE), cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"),
                               lambda *_: cap["_weather"])
        self.assertFalse([r for r in card if r.get("direction") == "over"])
        self.assertTrue(any("BIAS_SUSPECT_431" in w for g, w in wh if g == "UCLA @ Michigan"))

    def test_regular_season_unchanged(self):
        cap = fixture()
        card, _, wh, _ = R.run(copy.deepcopy(INTAKE), cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"),
                               lambda *_: cap["_weather"])
        self.assertTrue([r for r in card if r.get("direction") == "over"])
        self.assertFalse([w for _, w in wh if "BIAS_SUSPECT_431" in w])


if __name__ == "__main__":
    unittest.main()
