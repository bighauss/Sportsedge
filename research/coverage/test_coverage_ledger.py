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
        self.assertIsNone(ml["movement_pregame_to_pregame"]); self.assertEqual(ml["side_orientation"], {"CONVENTION_UNCHECKED_NO_ARBITRABLE_GAME": 2})
        pts = self.cell(o, "CBB", "Points")
        self.assertEqual((pts["status"], pts["two_sided_rows"], pts["priced_rows"]), ("MONITORING", 0, 1))  # CBB props engine
        self.assertEqual(self.cell(o, "MLB", "Pitcher Strikeouts")["status"], "NO_DATA")
        self.assertEqual(o["unmapped_markets"], [dict(sport="CBB", market="Weird Market", rows=1)])
        self.assertEqual(self.cell(o, "CBB", "Total")["verified_clv"], "NO_VERIFIED_CLOSE")

    def test_side_orientation_convention_arbiter(self):
        # home-first convention: over_price = HOME. B (home) has the higher team total, so B must be the ML favourite.
        tt = ",A,A @ B,Team Total,70.5,-110,-110,{t}\n,B,A @ B,Team Total,75.5,-110,-110,{t}\n"
        good = lambda t, ml: self.cap("g.csv", tt.format(t=t) + f",,A @ B,Moneyline,,{ml},{t}\n,,A @ B,Spread,-3.5,-110,-110,{t}\n")
        a, b = good("09:00 CT", "-150,+130"), good("17:00 CT", "-170,+145")
        o = L.build([f"{a}=CBB:2026-12-05:morning", f"{b}=CBB:2026-12-05:close"], as_of="t")
        ml = self.cell(o, "CBB", "Moneyline")
        self.assertEqual(ml["side_orientation"], {"CONVENTION_HOME_FIRST_ARBITER_AGREES": 2})
        self.assertEqual(ml["movement_pregame_to_pregame"]["pairs"], 1)
        self.assertEqual([f["side_orientation"] for f in o["capture_files"]], ["CONVENTION_HOME_FIRST_FILE_CHECKED"] * 2)
        # flipped file (home is favourite by team totals, but "home" ML is the long price): whole file quarantined
        flip = self.cap("f.csv", tt.format(t="17:00 CT") + ",,A @ B,Moneyline,,+130,-150,17:00 CT\n")
        o = L.build([f"{a}=CBB:2026-12-05:morning", f"{flip}=CBB:2026-12-05:close"], as_of="t")
        ml = self.cell(o, "CBB", "Moneyline")
        self.assertEqual(ml["side_orientation"], {"CONVENTION_HOME_FIRST_ARBITER_AGREES": 1,
                                                  "QUARANTINED_FILE_ARBITER_MAJORITY_DISAGREES": 1})
        self.assertIsNone(ml["movement_pregame_to_pregame"])
        # the known bad file is quarantined even when it happens to look consistent
        o = L.build([f"{b}=CBB:2026-12-02:close"], as_of="t")
        self.assertEqual(self.cell(o, "CBB", "Spread")["side_orientation"], {"QUARANTINED_KNOWN_BAD_FILE": 1})
        # ML and spread disagree inside one game -> that game quarantined; explicit team rows keep their own basis
        mix = self.cap("m.csv", tt.format(t="09:00 CT") + ",,A @ B,Moneyline,,-150,+130,09:00 CT\n"
                       ",,A @ B,Spread,+3.5,-110,-110,09:00 CT\n" + tt.replace("A @ B", "C @ D").replace(",A,", ",C,")
                       .replace(",B,", ",D,").format(t="09:00 CT") + ",,C @ D,Moneyline,,-150,+130,09:00 CT\n"
                       ",D,C @ D,Spread,-3.5,-110,-110,09:00 CT\n")
        o = L.build([f"{mix}=CBB:2026-12-06:morning"], as_of="t")
        self.assertEqual(self.cell(o, "CBB", "Moneyline")["side_orientation"],
                         {"CONVENTION_HOME_FIRST_ARBITER_AGREES": 1, "QUARANTINED_ML_SPREAD_INCONSISTENT": 1})
        self.assertEqual(self.cell(o, "CBB", "Spread")["side_orientation"],
                         {"EXPLICIT_TEAM": 1, "QUARANTINED_ML_SPREAD_INCONSISTENT": 1})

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



    def test_previously_unmapped_capture_labels_now_stay_visible(self):
        labels = ["Alternate Team Total", "Pass Yards", "Rush Yards", "Pass TDs", "Pass Touchdowns", "Pass Completions",
                  "Completions", "Pass Attempts", "Rush Attempts", "Pass + Rush Yards", "First TD", "2+ TD"]
        body = "".join(f"P Q,A,A @ B,{m},1.5,-110,-110,09:00 CT\n" for m in labels)
        o = L.build([f"{self.cap('c.csv', body)}=CFB:2026-12-05:morning"], as_of="t")
        self.assertEqual(o["unmapped_markets"], [])
        cb = self.cap("d.csv", ",,A @ B,Alternate 1H Team Total,30.5,-110,-110,09:00 CT\n")
        o = L.build([f"{cb}=CBB:2026-12-05:morning"], as_of="t")
        self.assertEqual(o["unmapped_markets"], [])
        self.assertEqual(self.cell(o, "CBB", "Alt 1H Team Total")["status"], "NO_MODEL")

if __name__ == "__main__":
    unittest.main()
