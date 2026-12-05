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
    def test_espn_venue_governs_neutral_not_espn_flag(self):
        # Real ESPN readback Dec 5: event 401326319 neutralSite=False but venue EverBank Stadium (Jacksonville);
        # 401671882 neutralSite=False but venue State Farm Stadium (Glendale). nflverse says Neutral for both.
        r=dict(home_score="38",away_score="3",home_team="NO",away_team="GB",season="2021",gameday="2021-09-12",location="Neutral")
        w=dict(home_score=38,away_score=3,home_team_abbr="NO",away_team_abbr="GB",season=2021,game_date="2021-09-12",
               neutral_site=False,venue="EverBank Stadium",completed=True)
        self.assertEqual(m.compare(r,w,"Caesars Superdome"),{})
        self.assertEqual(m.espn_neutral(w,"Caesars Superdome"),(True,"ESPN_VENUE"))
        self.assertIn("neutral_site",m.compare(dict(r,location="Home"),w,"Caesars Superdome"))   # real conflict still blocks
    def test_unresolved_venue_blocks(self):
        r=dict(home_score="21",away_score="7",home_team="LA",away_team="WAS",season="2026",gameday="2026-11-27",location="Home")
        w=dict(home_score=21,away_score=7,home_team_abbr="LAR",away_team_abbr="WSH",season=2026,game_date="2026-11-27",neutral_site=None,venue=None)
        self.assertEqual(m.compare(r,w),{"neutral_site":["Home",None,None,"UNRESOLVED"]})
    def test_home_venue_is_modal_and_ties_are_ambiguous(self):
        g=lambda v:dict(home_team_abbr="LAR",season=2024,venue=v,completed=True)
        self.assertEqual(m.home_venues([g("SoFi Stadium")]*8+[g("State Farm Stadium")])[("LAR",2024)],"SoFi Stadium")
        self.assertIsNone(m.home_venues([g("A"),g("B")])[("LAR",2024)])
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
