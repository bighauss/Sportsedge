import unittest
import io
import csv
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import refresh_nfl_history as m

class RefreshTests(unittest.TestCase):
    def test_schema_order(self):
        self.assertEqual(len(m.COLUMNS),46)
        with self.assertRaisesRegex(ValueError,"schema drift"):
            m.read_csv(b"season,game_id\n2026,x\n")
    def test_duplicates(self):
        with self.assertRaisesRegex(ValueError,"duplicate"):
            m.unique([{"game_id":"a"},{"game_id":"a"}],"game_id")
    def test_asof_and_complete(self):
        r=dict(season="2026",game_type="REG",gameday="2026-11-27",home_score="0",away_score="3")
        self.assertEqual(m.completed_nflverse([r], "2026-11-29",2026),[r])
        self.assertEqual(m.completed_nflverse([dict(r,gameday="2026-11-29"),dict(r,home_score="")],"2026-11-29",2026),[])
    def test_conflict_is_reported(self):
        r=dict(home_score="21",away_score="7",home_team="LA",away_team="WAS",season="2026",gameday="2026-11-27",location="Home")
        w=dict(home_score=21,away_score=7,home_team_abbr="LAR",away_team_abbr="WSH",season=2026,game_date="2026-11-27",neutral_site=False)
        self.assertEqual(m.compare(r,w),{})
        self.assertEqual(m.compare(r,dict(w,home_score=22)),{"home_score":["21",22]})
    def test_csv_roundtrip(self):
        b=io.StringIO()
        w=csv.DictWriter(b,fieldnames=m.COLUMNS)
        w.writeheader()
        r={k:"" for k in m.COLUMNS}
        r["stadium"]="A, B"
        w.writerow(r)
        self.assertEqual(m.read_csv(b.getvalue().encode()),[r])
if __name__=="__main__":
    unittest.main()
