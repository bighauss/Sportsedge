import unittest
from research.nfl_drive_sim.settlement_pbp import census,reconcile
HDR="game_id,play_id,posteam,play_type,passing_yards,receiving_yards,rushing_yards,passer_player_id,receiver_player_id,rusher_player_id\n"
class Settlement(unittest.TestCase):
    def test_gross_pass_excludes_sacks_and_includes_kneels(self):
        raw=(HDR+"g,1,A,pass,20,20,,q,r,\ng,2,A,pass,,,,q,,\ng,3,A,qb_kneel,,,-1,,,q\ng,4,A,no_play,30,30,,q,r,\n").encode()
        actual=census(raw,eligible_games={"g"})
        expected={("g","A","q","passing_yards"):20,("g","A","r","receiving_yards"):20,("g","A","q","rushing_yards"):-1}
        self.assertEqual(actual,expected)
        self.assertTrue(reconcile(actual,expected)["exact"])
        self.assertFalse(reconcile(actual,expected|{("g","A","q","rushing_yards"):0})["exact"])
    def test_unbound_nonzero_yards_hold(self):
        with self.assertRaisesRegex(ValueError,"PLAYER_UNBOUND"):
            census((HDR+"g,1,A,run,,,7,,,\n").encode(),eligible_games={"g"})
    def test_duplicate_play_holds(self):
        row="g,1,A,run,,,7,,,r\n"
        with self.assertRaisesRegex(ValueError,"DUPLICATE_PLAY"):
            census((HDR+row+row).encode(),eligible_games={"g"})
