"""Owner rulings Dec 12 2026 on the CFB card path (PAPER / 0u).

1. Lane caps: at most 3 ranked plays per game, and one position per (game, cluster). The cluster is
   the frozen model's own correlation signal (SIDE|team for ML / spread / 1H spread; PTS|UP or
   PTS|DOWN for full-game, 1H and team totals). The best-ranked row of a cluster is kept.
2. Bowl Overs: every Over lean in a postseason (bowl) game is labelled BIAS_SUSPECT_431 (the #431
   CFB totals bias: model +7.75 pts vs DK on the Dec 12 bowl slate) and is not shipped as a ranked edge.
Refused rows are withheld with a named reason, never dropped silently.
"""
import copy, datetime as dt, os, sys, unittest
from unittest import mock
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

    @mock.patch.object(R, "MAX_MODEL_MARKET_GAP", 1.0)      # the fixture's Over is far off its line
    def test_regular_season_unchanged(self):
        cap = fixture()
        card, _, wh, _ = R.run(copy.deepcopy(INTAKE), cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"),
                               lambda *_: cap["_weather"])
        self.assertTrue([r for r in card if r.get("direction") == "over"])
        self.assertFalse([w for _, w in wh if "BIAS_SUSPECT_431" in w])


class GapHold(unittest.TestCase):
    def test_raw_gap_over_12_points_is_held_and_12_is_not(self):
        rows = [dict(row(1, "Spread", p, .05, f"1|SIDE|{p}"), p_model=m, p_market=.5, p_blend=.3 * m + .35)
                for p, m in (("at", .62), ("above", .6201), ("below", .3799))]
        kept, refused = R.gap_hold(rows)
        self.assertEqual([r["pick"] for r in kept], ["at"])
        self.assertEqual([w.split(":")[0] + w.split(":")[1] for _, w in refused],
                         ["Spread above HOLD_GAP_OVER_12", "Spread below HOLD_GAP_OVER_12"])

    def test_gap_is_measured_on_the_no_vig_basis_when_the_line_can_push(self):
        # The no-vig price is a chance given no push; a whole-number rung's p_model is not.
        def r(p, m, k): return dict(row(1, "Alt Spread", p, .05, f"1|SIDE|{p}"), p_model=m, p_market=k, p_push=.10)
        kept, refused = R.gap_hold([r("hidden", .57, .5), r("not_a_gap", .37, .5)])     # .633 and .411 given no push
        self.assertEqual([x["pick"] for x in kept], ["not_a_gap"])
        self.assertIn("HOLD_GAP_OVER_12", refused[0][1])
        self.assertIn("HOLD_GAP_UNKNOWN", R.gap_hold([dict(r("all_push", .5, .5), p_push=1.0)])[1][0][1])

    def test_run_names_the_hold_and_ranks_nothing_over_12(self):
        cap = fixture()
        card, _, wh, _ = R.run(copy.deepcopy(INTAKE), cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"),
                               lambda *_: cap["_weather"])
        self.assertTrue(all(abs(r["p_model"] - r["p_market"]) <= .12 + 1e-9 for r in card))
        self.assertTrue(any("HOLD_GAP_OVER_12" in w for _, w in wh))


class Disposition(unittest.TestCase):
    """Every priced row says why it is or is not on the card, so no consumer can revive a dropped row."""
    NOW = dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00")

    def test_every_evaluated_row_carries_all_its_reasons(self):
        cap = fixture()
        for g in cap["games"]: g["seasonType"] = "postseason"
        card, _, wh, ctx = R.run(copy.deepcopy(INTAKE), cap, self.NOW, lambda *_: cap["_weather"])
        ev = ctx["evaluated"]
        self.assertTrue(ev)
        for r in ev:
            self.assertEqual(r["admitted"], r["reasons"] == [], r)
            if r["ev_blend"] <= 0: self.assertIn("NO_POSITIVE_BLENDED_EV", r["reasons"])
            if r["direction"] == "over" and r["line"] > r["proj"]: self.assertIn("CONTRADICTS_PROJECTION", r["reasons"])
            if r["direction"] == "over": self.assertIn("BIAS_SUSPECT_431", r["reasons"])
            if abs(r["p_model"] / (1 - (r["p_push"] or 0)) - r["p_market"]) > .1201: self.assertIn("HOLD_GAP_OVER_12", r["reasons"])
        self.assertEqual(sum(r["admitted"] for r in ev), len(card))


class GamesPlayed(unittest.TestCase):
    def test_bad_start_date_withholds_its_teams_and_never_crashes(self):
        now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
        g = lambda i, a, b, start, done=True: {"id": i, "homeTeam": a, "awayTeam": b, "startDate": start, "completed": done}
        ok = [g(1, "A", "B", "2026-11-01T18:00:00Z"), g(2, "C", "D", "2026-11-01T18:00:00Z")]
        for bad in (None, "TBD", "2026-11-08T18:00:00"):
            with self.subTest(bad=bad):
                self.assertEqual(R.games_played(ok + [g(3, "A", "E", bad)], now), {"B": 1, "C": 1, "D": 1})
        self.assertEqual(R.games_played(ok + [g(3, "A", "E", None, False)], now), {"A": 1, "B": 1, "C": 1, "D": 1})


class BadStartDates(unittest.TestCase):
    NOW = dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00")

    def run_with(self, edit):
        cap = fixture(); edit(cap["games"])
        return R.run(copy.deepcopy(INTAKE), cap, self.NOW, lambda *_: cap["_weather"])

    def test_board_game_is_withheld_by_name(self):
        for bad in (None, "TBD", "2026-11-21T18:00:00"):
            with self.subTest(bad=bad):
                def edit(games):
                    for g in games:
                        if not g.get("completed"):
                            g["startDate"] = bad
                card, projs, wh, _ = self.run_with(edit)
                self.assertEqual((card, projs), ([], []))
                self.assertTrue(any("KICKOFF_TIME_INVALID" in w for _, w in wh))

    def test_completed_game_still_refuses_the_whole_capture_by_name(self):
        for bad in (None, "TBD", "2026-11-08T18:00:00"):
            with self.subTest(bad=bad):
                def edit(games):
                    done = [g for g in games if g.get("completed")]
                    (done or games)[0].update(startDate=bad, completed=True)
                with self.assertRaisesRegex(R.Fail, "CAPTURE_VINTAGE_UNVERIFIABLE"):
                    self.run_with(edit)


class RecheckHold(unittest.TestCase):
    def test_a_saved_row_over_the_hold_is_withheld(self):
        rows = [dict(row(1, "Spread", p, .05, f"1|SIDE|{p}"), p_model=m, p_market=.5) for p, m in (("ok", .6), ("old", .9))]
        doc = {"card": {"rows": rows, "withheld": []}, "model_projections": {"games": []}}
        out = R.recheck(doc, BadStartDates.NOW)["card"]
        self.assertEqual([(r["pick"], r["rank"]) for r in out["rows"]], [("ok", 1)])
        self.assertIn("HOLD_GAP_OVER_12", out["withheld"][0][1])
        del rows[0]["p_model"]
        doc = {"card": {"rows": rows[:1], "withheld": []}, "model_projections": {"games": []}}
        out = R.recheck(doc, BadStartDates.NOW)["card"]
        self.assertEqual(out["rows"], [])
        self.assertIn("HOLD_GAP_UNKNOWN", out["withheld"][0][1])


if __name__ == "__main__":
    unittest.main()
