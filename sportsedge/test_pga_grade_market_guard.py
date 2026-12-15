import unittest
from sportsedge.control_center_pga_grade import _grade

class PGAMarketGuard(unittest.TestCase):
    def test_unknown_placement_is_not_graded(self):
        row = {"status":"RESEARCH_MODEL_ONLY","offer":{"player_id":"p","market":"bad5"}}
        self.assertEqual(_grade(row,{"p":("FINISHED",270)},[270]),("HELD","PGA_UNSUPPORTED_SETTLEMENT_MARKET"))
        row["offer"]["market"]="top5"
        self.assertEqual(_grade(row,{"p":("FINISHED",270)},[270]),("W",None))
