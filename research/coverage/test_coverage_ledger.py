"""coverage_ledger tests. Synthetic captures only."""
import tempfile, unittest
from pathlib import Path

import coverage_ledger as L

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"


class Ledger(unittest.TestCase):
    def cap(self, name, body):
        d = Path(tempfile.mkdtemp()); f = d / name; f.write_text(HDR + body); return str(f)

    def cell(self, out, sport, m):
        return next(c for c in out["cells"] if c["sport"] == sport and c["market"] == m)

    def test_inventory_status_overround_movement(self):
        a = self.cap("a.csv", ",,A @ B,Total,150.5,-110,-110,09:00 CT\n"
                              ",,A @ B,Moneyline,,-150,+130,09:00 CT\n"
                              "P Q,A,A @ B,Points,20.5,-115,,09:00 CT\n"
                              ",,A @ B,Weird Market,1,-110,-110,09:00 CT\n")
        b = self.cap("b.csv", ",,A @ B,Total,150.5,-120,+100,17:00 CT\n"
                              ",,A @ B,Moneyline,,+130,-150,17:00 CT\n")      # orientation flipped, team blank
        o = L.build([f"{a}=CBB:2026-12-05:morning", f"{b}=CBB:2026-12-05:close"], as_of="t")
        t = self.cell(o, "CBB", "Total")
        self.assertEqual(t["status"], "MONITORING"); self.assertEqual(t["captures"], 2)
        both = [2 / (1 + 100 / 110) - 1, 1 / (1 + 100 / 120) + 0.5 - 1]        # -110/-110 and -120/+100
        self.assertAlmostEqual(t["overround"]["median"], sum(both) / 2, places=4)
        self.assertEqual(t["movement_pregame_to_pregame"]["pairs"], 1)
        self.assertGreater(t["movement_pregame_to_pregame"]["same_line"]["median"], 0)
        ml = self.cell(o, "CBB", "Moneyline")
        self.assertIsNone(ml["movement_pregame_to_pregame"]); self.assertEqual(ml["orientation_unknown_rows"], 2)
        pts = self.cell(o, "CBB", "Points")
        self.assertEqual((pts["status"], pts["two_sided_rows"], pts["priced_rows"]), ("NO_MODEL", 0, 1))
        self.assertEqual(self.cell(o, "MLB", "Pitcher Strikeouts")["status"], "NO_DATA")
        self.assertEqual(o["unmapped_markets"], [dict(sport="CBB", market="Weird Market", rows=1)])
        self.assertEqual(self.cell(o, "CBB", "Total")["verified_clv"], "NO_VERIFIED_CLOSE")

    def test_changed_line_and_conflict(self):
        a = self.cap("a.csv", ",,A @ B,Total,150.5,-110,-110,09:00 CT\n,,C @ D,Total,140.5,-110,-110,09:00 CT\n"
                              ",,C @ D,Total,140.5,-120,+100,09:00 CT\n")
        b = self.cap("b.csv", ",,A @ B,Total,151.5,-110,-110,17:00 CT\n,,C @ D,Total,140.5,-110,-110,17:00 CT\n")
        mv = self.cell(L.build([f"{a}=CBB:2026-12-05:m", f"{b}=CBB:2026-12-05:c"], as_of="t"), "CBB", "Total")[
            "movement_pregame_to_pregame"]
        self.assertEqual((mv["pairs"], mv["changed_line"], mv["conflicting_duplicates"]), (1, 1, 1))

    def test_outrights_never_get_overround(self):
        a = self.cap("p.csv", "X,,Event,Outright,,+500,,2026-11-30 09:14 CT\nY,,Event,Matchup,,-110,-110,2026-11-30 09:14 CT\n")
        o = L.build([f"{a}=PGA:2026-11-30:open"], as_of="t")
        self.assertEqual(self.cell(o, "PGA", "Matchup")["overround"], "NOT_COMPUTED_NOT_TWO_WAY_EXHAUSTIVE")
        self.assertEqual(self.cell(o, "PGA", "Outright")["status"], "NO_MODEL")


if __name__ == "__main__":
    unittest.main()
