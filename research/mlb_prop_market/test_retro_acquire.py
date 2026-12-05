"""retro_acquire crosswalk/coverage tests. Synthetic inputs only."""
import csv, io, tempfile, unittest, zipfile
from pathlib import Path

import retro_acquire as RA

HDR = ["key_retro", "key_mlbam"]


def register(rows):
    d = Path(tempfile.mkdtemp()); (d / "data").mkdir()
    with open(d / "data" / "people-0.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(HDR); w.writerows(rows)
    return d


class Crosswalk(unittest.TestCase):
    def test_exact_only_and_ambiguous_quarantined(self):
        d = register([("aaaa001", "1"), ("bbbb001", "2"), ("bbbb001", "3"),   # retro -> 2 mlbam
                      ("cccc001", "4"), ("dddd001", "4"),                      # mlbam claimed twice
                      ("eeee001", ""), ("", "9")])                             # incomplete pairs ignored
        good, q, st = RA.crosswalk(d)
        self.assertEqual(good, {"aaaa001": 1})
        self.assertEqual(q, {"bbbb001", "cccc001", "dddd001"})
        self.assertEqual(st["quarantined"], 3)

    def test_season_counts_unmapped_and_quarantined_rows(self):
        z = Path(tempfile.mkdtemp()) / "2025csvs.zip"
        gi = "gid,gametype,umphome,lineups,box\nG1,regular,umpa901,y,y\nG2,exhibition,,n,n\n"
        bt = ("gid,id,team,b_lp,b_seq,stattype,b_pa,date\n"
              "G1,aaaa001,X,1,1,value,4,20250401\nG1,bbbb001,X,2,1,value,4,20250401\n"
              "G1,zzzz001,X,3,1,value,3,20250401\nG2,aaaa001,X,1,1,value,4,20250402\n")
        pt = "gid,id,team,p_seq,stattype\nG1,pppp001,X,1,value\n"
        fd = "gid,id,team,d_seq,d_pos,d_gs,stattype\nG1,aaaa001,X,1,2,1,value\n"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("2025gameinfo.csv", gi); f.writestr("2025batting.csv", bt)
            f.writestr("2025pitching.csv", pt); f.writestr("2025fielding.csv", fd)
        good, q, _ = RA.crosswalk(register([("aaaa001", "1"), ("bbbb001", "2"), ("bbbb001", "3")]))
        c = RA.season(z, good, q, None)["counts"]
        self.assertEqual(c["games_regular"], 1)                  # exhibition excluded
        self.assertEqual((c["rows_mapped"], c["rows_quarantined_id"], c["rows_unmapped_id"]), (1, 1, 1))
        self.assertEqual(c["starter_rows_slot_1_9"], 3)
        self.assertEqual(c["sides_slots_exactly_1_to_9"], 0)     # only slots 1-3 present
        self.assertEqual((c["sides_starting_pitcher_mapped"], c["sides_starting_catcher_mapped"]), (0, 1))

    def test_duplicate_slot_is_not_a_valid_lineup(self):
        z = Path(tempfile.mkdtemp()) / "2025csvs.zip"
        rows = "".join(f"G1,b{i:03d},X,{s},1,value,4,20250401\n" for i, s in enumerate([1, 2, 3, 4, 5, 6, 7, 8, 8]))
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("2025gameinfo.csv", "gid,gametype,umphome,lineups,box\nG1,regular,u,y,y\n")
            f.writestr("2025batting.csv", "gid,id,team,b_lp,b_seq,stattype,b_pa,date\n" + rows)
            f.writestr("2025pitching.csv", "gid,id,team,p_seq,stattype\n")
            f.writestr("2025fielding.csv", "gid,id,team,d_seq,d_pos,stattype\n")
        c = RA.season(z, {}, set(), None)["counts"]
        self.assertEqual(c["starter_rows_slot_1_9"], 9)          # nine valid slots ...
        self.assertEqual(c["sides_slots_exactly_1_to_9"], 0)     # ... but not exactly {1..9}


if __name__ == "__main__":
    unittest.main()
