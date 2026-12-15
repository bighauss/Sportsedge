import unittest
from models.cfb.cfb_shared_score_challenger import shadow_report

class ShadowRowGuard(unittest.TestCase):
    def test_bad_rows_do_not_abort_valid_market(self):
        game = {"cfbd_game_id":1,"game":"A @ B","pts_home":24,"pts_away":20}
        valid = {"gameId":1,"game":"A @ B","market":"Total","direction":"over","line":44.5}
        report = shadow_report({"model_projections":{"games":[game]},"card":{"rows":[None,{"gameId":[]},valid]}},draws=32)
        self.assertEqual([r["status"] for r in report["rows"]],["HELD","HELD","MODEL_ONLY"])
