"""Synthetic ingress tests only. No quotes, outcomes, prices or real player records."""
from copy import deepcopy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runit_nfl as R
import test_runit_nfl as fixture


class AdjustmentAdmission(unittest.TestCase):
    game = "SYN_A@SYN_B"
    other = "SYN_C@SYN_D"
    base = {game: {"away_pts": 10, "home_pts": 10},
            other: {"away_pts": 10, "home_pts": 10}}

    def row(self, **kw):
        return dict({"game": self.game, "side": "away", "points": -1,
                     "source": "synthetic_availability", "reason": "unbound record"}, **kw)

    def held(self, rows, expected, providers=()):
        forecasts, audit = R.build_forecasts(self.base, rows, providers)
        self.assertNotIn(self.game, forecasts)
        self.assertIn(self.other, forecasts)
        self.assertFalse(any(r["game"] == self.game for r in audit["applied"]))
        self.assertIn(expected, [r["reason"] for r in audit["rejected"]])
        return audit

    def test_repeat_between_json_rows_quarantines_both(self):
        row = self.row()
        audit = self.held([row, dict(row)], "unbound_adjustment_repeat")
        self.assertEqual([r["adjustment"] for r in audit["rejected"]], [row, row])

    def test_repeat_between_input_and_provider_is_not_applied_twice(self):
        row = self.row()
        audit = self.held([row], "unbound_adjustment_repeat", [lambda _: [dict(row)]])
        self.assertEqual(len(audit["rejected"]), 2)

    def test_conflicting_amount_no_first_or_last_winner(self):
        rows = [self.row(), self.row(points=-2)]
        for order in (rows, list(reversed(rows))):
            with self.subTest(order=order):
                audit = self.held(order, "unbound_adjustment_conflict")
                self.assertEqual([r["adjustment"] for r in audit["rejected"]], order)

    def test_different_players_same_points_not_classified_as_duplicates(self):
        # Existing ingress discards authenticated player identity. Names/IDs
        # asserted by the producer are not independent identity evidence.
        rows = [self.row(reason="player A", player_id="A"),
                self.row(reason="player B", player_id="B")]
        audit = self.held(rows, "unbound_adjustment_coeffects")
        self.assertEqual([x["adjustment"] for x in audit["rejected"]], rows)
        self.assertNotIn("unbound_adjustment_repeat", {x["reason"] for x in audit["rejected"]})

    def test_two_distinct_claimed_subjects_with_same_reason_are_not_revisions(self):
        rows = [self.row(player_id="A"), self.row(player_id="B")]
        audit = self.held(rows, "unbound_adjustment_coeffects")
        self.assertEqual([r["adjustment"] for r in audit["rejected"]], rows)

    def test_one_ambiguous_side_withholds_both_scores_but_not_other_game(self):
        rows = [self.row(), self.row(), self.row(side="home"),
                self.row(game=self.other)]
        audit = self.held(rows, "unbound_adjustment_repeat")
        self.assertEqual([x["reason"] for x in audit["rejected"]][-1],"adjustment_event_held")
        self.assertEqual([r["game"] for r in audit["applied"]], [self.other])

    def test_distinct_sides_and_empty_provider_preserve_singletons(self):
        rows = [self.row(), self.row(side="home", points=2)]
        forecasts,audit = R.build_forecasts(self.base, rows, [lambda _: []])
        self.assertEqual(forecasts[self.game], (9.,12.))
        self.assertEqual(audit["applied"], rows)
        self.assertEqual(audit["rejected"], [])

    def test_invalid_row_does_not_poison_single_valid_adjustment(self):
        forecasts,audit = R.build_forecasts(self.base, [self.row(), self.row(points=float("nan"))])
        self.assertEqual(forecasts[self.game], (9.,10.))
        self.assertEqual(len(audit["applied"]),1)
        self.assertEqual(audit["rejected"][0]["reason"], "invalid_adjustment:points")

    def test_runner_keeps_attempted_rows_without_model_or_rank_for_held_event(self):
        # Reuse existing repository fixture, without embedding any prices.
        gm = next(iter(fixture.BASE))
        row = self.row(game=gm)
        clean = fixture.Runner().run_it()
        held = fixture.Runner().run_it(adjustments=[row,dict(row)])
        self.assertEqual(len(held["rows"]),len(clean["rows"]))
        affected = [r for r in held["rows"] if r.get("game")==gm]
        self.assertTrue(affected)
        self.assertTrue(all(r.get("model_p") is None for r in affected))
        self.assertTrue(all(r.get("game") != gm for r in held["card"] + held["experimental_card"]))

    def test_held_full_game_without_half_prices_retains_offers_and_sibling(self):
        b = deepcopy(fixture.BOARD)
        first = b["games"][0]
        b["games"][0] = {k: v for k, v in first.items() if not k.startswith("h1_")}
        game = next(iter(fixture.BASE))
        row = self.row(game=game)
        clean = R.run(b, fixture.BASE)
        held = R.run(b, fixture.BASE, [row, dict(row)])
        key = lambda r: (r.get("game"), r.get("market"), r.get("selection"), r.get("odds"))
        self.assertCountEqual([key(r) for r in held["rows"]], [key(r) for r in clean["rows"]])
        half = [r for r in held["rows"] if r["game"] == game and r["market"].startswith("1H")]
        self.assertEqual(len(half), 6)
        self.assertEqual({r["reject_reason"] for r in half}, {R.L.H1_NO_PRICE})
        self.assertTrue(any(r.get("model_p") is not None and r["game"] != game for r in held["rows"]))

    def test_held_extra_total_retains_both_offered_sides_with_no_price_calculation(self):
        b = deepcopy(fixture.BOARD)
        game = next(iter(fixture.BASE))
        g = b["games"][0]
        b["extra"] = [dict(book=g["book"], game=game,team=g["away"],market="Team Total",
                           line=g["total"]/2, over=g["o"], under=g["u"])]
        row = self.row(game=game)
        clean = R.run(b, fixture.BASE)
        held = R.run(b, fixture.BASE, [row,dict(row)])
        key = lambda r: (r.get("game"),r.get("market"),r.get("selection"),r.get("odds"))
        self.assertCountEqual([key(r) for r in held["rows"]], [key(r) for r in clean["rows"]])
        extra = [r for r in held["rows"] if r["market"]=="Team Total"]
        self.assertEqual(len(extra),2)
        self.assertTrue(all(r.get("model_p") is None and not r["qualifies"] and
                            r.get("raw_ev") is None for r in extra))

    def test_held_extra_one_sided_keeps_missing_side_visible_without_inventing_quote(self):
        b = deepcopy(fixture.BOARD)
        game = next(iter(fixture.BASE));g=b["games"][0];row=self.row(game=game)
        b["extra"]=[dict(book=g["book"],game=game,team=g["home"],market="1H Team Total",
                         line=g["total"]/4,under=g["u"])]
        held=R.run(b,fixture.BASE,[row,dict(row)])
        extra=[r for r in held["rows"] if r["market"]=="1H Team Total"]
        self.assertEqual(len(extra),2)
        self.assertEqual([r.get("odds") for r in extra],[None,g["u"]])
        self.assertTrue(all(r.get("model_p") is None and not r["qualifies"] for r in extra))
        self.assertIn("NO_PRICE",extra[0]["reject_reason"])


if __name__ == "__main__":
    unittest.main()
