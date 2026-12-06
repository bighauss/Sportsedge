"""Synthetic tests only."""
import os, sys, unittest
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dk_edge_hunt as H


def row(ev, book, name, price, point="", res="won", actual="", when="2026-09-20T16:00:00+00:00", player="p"):
    return dict(event_id=ev, bookmaker=book, outcome_name=name, closing_price=str(price), closing_point=point,
                closing_at=when, opening_price=str(price), opening_point=point, opening_at=when,
                commence_time="2026-09-20T17:00:00+00:00", resolution=res, actual_value=actual,
                player_id=player, market="player_reception_yds")


class Units(unittest.TestCase):
    def test_devig_methods_symmetric_and_sum_to_one(self):
        p1, p2 = H.implied(-110), H.implied(-110)
        for m in ("multiplicative", "additive", "power", "shin"):
            self.assertAlmostEqual(H.devig(p1, p2, m), 0.5, places=6)
        p1, p2 = H.implied(-150), H.implied(120)
        for m in ("multiplicative", "additive", "power", "shin"):
            q = H.devig(p1, p2, m)
            self.assertTrue(0.55 < q < 0.6, (m, q))

    def test_postkick_price_ignored_and_settlement_conflict(self):
        c = defaultdict(int)
        rs = [row("1", "draftkings", "50+ Receiving Yards", -200, res="won", actual="60"),
              row("1", "draftkings", "50+ Receiving Yards", -200, res="won", actual="40"),
              row("1", "draftkings", "50+ Receiving Yards", -200, when="2026-09-20T18:00:00+00:00")]
        ms = H.milestones(rs, c)
        self.assertEqual(len(ms), 1)
        self.assertEqual(c["MS_SETTLEMENT_CONFLICT"], 1)
        self.assertEqual(c["MS_NO_PREKICK_CLOSE"], 1)

    def test_cross_picks_cheap_side_only(self):
        rs = [row("1", "draftkings", "Over", 120, "49.5", actual="60"), row("1", "draftkings", "Under", -150, "49.5", res="lost", actual="60")]
        for b in ("fanduel", "pinnacle"):
            rs += [row("1", b, "Over", -110, "49.5"), row("1", b, "Under", -110, "49.5", res="lost")]
        c = defaultdict(int)
        bets = H.cross(H.pairs(rs, {"draftkings"}, "closing"), H.pairs(rs, H.CONSENSUS, "closing"), "multiplicative", c, "H3")
        self.assertEqual([(b["a"], b["y"]) for b in bets], [(120.0, 1)])

    def test_main_settles_on_bet_point_not_propline_line(self):
        r = row("1", "draftkings", "Over", -110, "49.5", res="lost", actual="52")
        self.assertEqual(H.settle_main(r, 49.5), 1)
        r["outcome_name"] = "Under"
        self.assertEqual(H.settle_main(r, 49.5), 0)
        self.assertIsNone(H.settle_main(r, 52.0))

    def test_kalshi_never_loaded(self):
        self.assertIn("kalshi", H.NEVER_READ)
        self.assertNotIn("kalshi", H.CONSENSUS)

    def test_boot_and_verdict(self):
        bets = [dict(event=str(i // 20), a=100.0, p=0.5, y=1 if i % 10 < 7 else 0) for i in range(400)]
        s = H.boot(bets, reps=500)
        self.assertGreater(s["roi"], 0)
        self.assertEqual(H.verdict(s), "PROMISING_CANDIDATE_NEEDS_FORWARD_DK_CAPTURE")
        self.assertEqual(H.verdict(H.boot(bets[:50], reps=100)), "INSUFFICIENT_SAMPLE")


if __name__ == "__main__":
    unittest.main()
