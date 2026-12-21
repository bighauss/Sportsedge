"""Card ranks on a market-shrunk EV, not raw model EV (owner request Dec 21 2026, #687). PAPER / 0u.

Evidence (research/cbb_pace_p1/RESULTS_2026.md, #687 audit): point-in-time model-vs-DK
signal slope ~0, CI upper ~0.10-0.15, so the card weighted the model at 0.10.
Dec 21 2026 review: H1 hold-out slope -0.192 [-0.386, -0.009] excludes 0, so the weight is 0.0
and the card selects zero plays (RESEARCH). Raw independent EV stays on every row as a diagnostic.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import cbb_run_it as R  # noqa: E402
import cbb_pricing as PR  # noqa: E402
from cbbd_native_score_model import ev_per_unit  # noqa: E402

OBS = "2026-12-21T16:51:48Z"


def ladder(gid, pm, mk, price=(-110, -110), push=0.0):
    return dict(game_id=gid, kind="alt_total", line=150.5, sides=("over", "under"), price=price,
                model_prob=(pm, 1 - pm - push), push=push, market_novig=(mk, 1 - mk),
                paper_ev=(ev_per_unit(pm, push, price[0]), ev_per_unit(1 - pm - push, push, price[1])),
                captured_utc=OBS, blowout_excluded=False)


class CardEvShrink(unittest.TestCase):
    def test_weight_is_evidence_bound(self):
        self.assertEqual(R.CARD_EV_WEIGHT_MODEL, 0.0)

    def test_card_ev_is_blend_at_card_weight(self):
        rows = R.ev_report_rows({"rows": []}, {"ladders": [ladder("1", .80, .50, push=.02)]})
        for r in rows:
            want = ev_per_unit(PR.blend(r["model_prob"], r["market_novig"], R.CARD_EV_WEIGHT_MODEL, push=r["push"]),
                               r["push"], r["price"])
            self.assertAlmostEqual(r["card_ev"], want)

    def test_big_raw_ev_with_market_disagreement_not_ranked(self):
        # Model 80% vs DK 50% at -110: raw EV ~+53%, card EV at 0.10 -> p 0.53 -> ~+1%.
        # Model 62% vs DK 44% at -110: raw EV +18%, card EV negative -> must not be a play.
        rows = R.ev_report_rows({"rows": []}, {"ladders": [ladder("1", .62, .44, price=(-110, -200))]})
        over = [r for r in rows if r["side"] == "over"][0]
        self.assertGreater(over["independent_ev"], .15)
        self.assertLess(over["card_ev"], 0)
        md = "\n".join(R.render_ev_report({"rows": []}, {}, {"ladders": [ladder("1", .62, .44, price=(-110, -200))]}))
        ranked = md.split("### All priced sides")[0]
        self.assertFalse(any(l.startswith("| ?") for l in ranked.splitlines()))
        self.assertIn("Raw model EV is diagnostic only", ranked)

    def test_ranked_order_follows_card_ev(self):
        # A: raw EV larger but market disagrees more; B: smaller raw EV, card EV larger.
        a, b = ladder("1", .75, .40, price=(-110, -250)), ladder("2", .60, .53, price=(-110, -250))
        rows = R.ev_report_rows({"rows": []}, {"ladders": [a, b]})
        self.assertGreater(rows[0]["independent_ev"], rows[2]["independent_ev"])
        # The card itself selects nothing at weight 0.0 (RESEARCH hold), whatever the lane caps keep.
        md = "\n".join(R.render_ev_report({"rows": []}, {}, {"ladders": [a, b]}))
        self.assertIn("(0 positive after owner lane caps", md)
        self.assertIn("RESEARCH_HOLD_MODEL_WEIGHT_0", md)

    def test_zero_weight_card_selects_no_plays_even_on_huge_disagreement(self):
        x = {"ladders": [ladder("1", .95, .30), ladder("2", .05, .70)]}
        rows = R.ev_report_rows({"rows": []}, x)
        self.assertTrue(any(r["independent_ev"] > .5 for r in rows))
        md = "\n".join(R.render_ev_report({"rows": []}, {}, x))
        self.assertIn("(0 positive after owner lane caps", md)
        self.assertIn("CBB card status RESEARCH", md)
        # The reason names each market's own evidence: margins and totals did not fail the same way.
        for part in ("margin disagreement", "-0.39 to -0.01", "totals disagreement", "-0.11 to +0.16", "untested"):
            self.assertIn(part, md)
        self.assertIn("Research hold (", md)
        self.assertNotIn("Capped by owner lane rules", md)

    def test_blowout_excluded_never_ranked(self):
        m = ladder("1", .80, .50, price=(-110, -250)); m["blowout_excluded"] = True
        rows = R.ev_report_rows({"rows": []}, {"ladders": [m]})
        ranked, capped = R.cbb_lane_caps(rows, key="independent_ev")
        self.assertEqual(ranked, [])
        self.assertTrue(capped and capped[0][1].startswith("BLOWOUT_EXCLUDED"))


if __name__ == "__main__":
    unittest.main()
