"""Pick-side parsing for CFB RUN IT grading (Under props, player names starting with 'Over')."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from models.cfb import cfb_run_it_grade as G

GAME = {"id": 1, "homeTeam": "Michigan", "awayTeam": "UCLA", "completed": True, "homePoints": 10, "awayPoints": 24}
PST = {("1", "77"): {"rushing.YDS": 41.0}}

def prop(pick):
    return {"game": "UCLA @ Michigan", "market": "Prop rush_yds", "pick": pick, "line": 29.5, "player_id": "77"}

class PropSide(unittest.TestCase):
    def test_under_prop_graded_as_under(self):
        self.assertEqual(G.result(prop("Anthony Woods Under 29.5"), GAME, PST), ("L", None))

    def test_over_prop_unchanged(self):
        self.assertEqual(G.result(prop("Anthony Woods Over 29.5"), GAME, PST), ("W", None))

    def test_player_name_starting_with_over(self):
        self.assertEqual(G.result(prop("Overton Jones Under 29.5"), GAME, PST), ("L", None))
        row = {"game": "UCLA @ Michigan", "market": "Total", "pick": "Under 36.5", "line": 36.5}
        self.assertEqual(G.result(row, GAME, PST), ("W", None))

    def test_unparseable_side_fails_closed(self):
        self.assertEqual(G.result(prop("Anthony Woods 29.5"), GAME, PST), (None, "PICK_SIDE_UNPARSED"))
        row = {"game": "UCLA @ Michigan", "market": "Total", "pick": "Overish 36.5", "line": 36.5}
        self.assertEqual(G.result(row, GAME, PST), (None, "PICK_SIDE_UNPARSED"))

if __name__ == "__main__":
    unittest.main()
