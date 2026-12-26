import unittest
from research.experimental_card import card as C


def row(player, line, over, under, market="reception_yds"):
    return {"player": player, "market": market, "line": line, "over": over, "under": under}


class Card(unittest.TestCase):
    def test_overs_only_receiving_with_cap_and_label(self):
        rows = [row(f"P{i}", 40.5, 115, -135) for i in range(5)] + [row("X", 60.5, 115, -135, "rush_yds")]
        plays, _ = C.build(rows)
        self.assertEqual(len(plays), 3)
        self.assertTrue(all(p["side"] == "Over" and p["market"] == "Receiving Yards" and p["stake_u"] == 0.0
                            and "PAPER/0u" in p["label"] for p in plays))

    def test_ev_threshold_math(self):
        # -110/-110: no-vig 0.5, card p 0.53, EV 0.53*1.9091-1 = 0.0118 < 0.02 -> no play
        self.assertEqual(C.build([row("A", 50.5, -110, -110)])[0], [])
        # +110/-140: no-vig 0.4762/(0.4762+0.5833)=0.4494, p 0.4794, EV 0.4794*2.1-1 = 0.0068 -> no play
        self.assertEqual(C.build([row("B", 50.5, 110, -140)])[0], [])
        # +115/-135: no-vig .4651/(.4651+.5745)=.4474, p .4774, EV .4774*2.15-1 = .0264 -> play
        (p,), _ = C.build([row("C", 50.5, 115, -135)])
        self.assertAlmostEqual(p["ev"], 0.0264, places=3)

    def test_fail_closed(self):
        plays, refused = C.build([row("A", 50.5, None, -110), row("B", 50.5, 150, 150), row("C", 50.5, 50, -110)])
        self.assertEqual(plays, [])
        self.assertEqual(len(refused), 3)

    def test_one_per_player(self):
        plays, _ = C.build([row("A", 40.5, 115, -135), row("A", 50.5, 125, -145)])
        self.assertEqual(len(plays), 1)
        self.assertEqual(len(C.build.eligible), 2)  # every eligible row is kept for scoring, not just plays


class Muse(unittest.TestCase):
    def test_muse_capture_rows_exclude_inactives_and_other_markets(self):
        import csv, tempfile, os
        d = tempfile.mkdtemp()
        cap, ina = os.path.join(d, "c.csv"), os.path.join(d, "i.csv")
        with open(cap, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["game", "market", "player", "team", "line", "over_price", "under_price"])
            w.writerow(["CIN@IND", "Receiving Yards", "Ja'Marr Chase", "CIN", "80.5", "115", "-135"])
            w.writerow(["CIN@IND", "Receiving Yards", "Tee Higgins", "CIN", "55.5", "115", "-135"])
            w.writerow(["CIN@IND", "Rushing Yards", "Jonathan Taylor", "IND", "85.5", "115", "-135"])
        with open(ina, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["player", "team"]); w.writerow(["Tee Higgins", "CIN"])
        rows = C.rows_from_muse(cap, ina)
        self.assertEqual([r["player"] for r in rows], ["Ja'Marr Chase"])
        (p,), _ = C.build(rows)
        self.assertEqual((p["side"], p["line"]), ("Over", 80.5))


if __name__ == "__main__":
    unittest.main()
