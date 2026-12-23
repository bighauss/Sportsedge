"""MLB original-input structural tests; fake fixtures, not sportsbook proofs."""
import os
import tempfile
import unittest
import sportsedge_mlb_model as m


def sample():
    game = {"game_id": "G", "away": "A", "home": "H",
            "away_sp_id": "a-sp", "home_sp_id": "h-sp"}
    inp = {
        "pitchers": {"a-sp": {"team": "A"}, "h-sp": {"team": "H"}},
        "batters": {f"{side}{n}": {"team": side}
                    for side in ("A", "H") for n in range(1, 10)},
        "lineups": [{"game_id": "G", "team": side, "slot": str(n),
                    "player_id": f"{side}{n}"}
                   for side in ("A", "H") for n in range(1, 10)],
    }
    return inp, game


def quote(side, book, line="8.5", market="TOTAL"):
    return {"game_id": "G", "market": market, "selection": side,
            "line": line, "price": "-110", "book": book}


class KeyedInputDuplicateTest(unittest.TestCase):
    def _csv(self, body):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "pitchers.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        return p

    def test_unique_keys_load(self):
        p = self._csv("player_id,team\na,A\nb,H\n")
        self.assertEqual(sorted(m.load_keyed(p, "player_id")), ["a", "b"])

    def test_duplicate_key_refused_not_overwritten(self):
        p = self._csv("player_id,team,k9\na,A,9.1\na,A,4.0\n")
        with self.assertRaisesRegex(m.DuplicateInputKey, "line 3: duplicate player_id=a"):
            m.load_keyed(p, "player_id")

    def test_blank_key_refused(self):
        p = self._csv("player_id,team\n,A\n")
        with self.assertRaisesRegex(m.DuplicateInputKey, "missing player_id"):
            m.load_keyed(p, "player_id")

    def test_missing_file_still_empty(self):
        self.assertEqual(m.load_keyed("/nonexistent/x.csv", "player_id"), {})


class MLBSourceInputTest(unittest.TestCase):
    def test_valid_structural_inputs(self):
        inp, game = sample()
        self.assertEqual(m.preflight_game_inputs(inp, game), [])

    def test_missing_starter_fails_closed(self):
        inp, game = sample()
        del inp["pitchers"]["a-sp"]
        self.assertIn("AWAY_STARTER_MISSING", m.preflight_game_inputs(inp, game))

    def test_cross_team_starter_fails_closed(self):
        inp, game = sample()
        inp["pitchers"]["h-sp"]["team"] = "A"
        self.assertIn("HOME_STARTER_TEAM_MISMATCH", m.preflight_game_inputs(inp, game))

    def test_partial_duplicate_and_wrong_team_lineups(self):
        inp, game = sample()
        inp["lineups"] = inp["lineups"][:-1]
        self.assertIn("HOME_LINEUP_NOT_NINE_DISTINCT_SLOTS",
                      m.preflight_game_inputs(inp, game))
        inp, game = sample()
        inp["lineups"][-1]["slot"] = "1"
        self.assertIn("HOME_LINEUP_NOT_NINE_DISTINCT_SLOTS",
                      m.preflight_game_inputs(inp, game))
        inp, game = sample()
        inp["batters"]["H9"]["team"] = "A"
        self.assertIn("HOME_BATTER_TEAM_MISMATCH",
                      m.preflight_game_inputs(inp, game))

    def test_cross_book_opposite_quotes_never_combined(self):
        self.assertEqual(m._pair_game_odds(
            [quote("over", "DK"), quote("under", "FD")], "G"), {})

    def test_same_book_pair_and_two_independent_pairs(self):
        both = [quote("over", "DK"), quote("under", "DK")]
        pairs = m._pair_game_odds(both, "G")
        self.assertEqual(len(pairs), 1)
        self.assertIn(("TOTAL", 8.5, "DK"), pairs)
        all_books = both + [quote("over", "FD"), quote("under", "FD")]
        self.assertEqual(len(m._pair_game_odds(all_books, "G")), 2)

    def test_line_mismatch_rejected(self):
        self.assertEqual(m._pair_game_odds(
            [quote("over", "DK"), quote("under", "DK", line="9.5")], "G"), {})


    def test_missing_or_blank_book_never_paired(self):
        self.assertEqual(m._pair_game_odds(
            [quote("over", ""), quote("under", None)], "G"), {})
        self.assertEqual(m._pair_game_odds(
            [quote("over", "   "), quote("under", "   ")], "G"), {})

    def test_alternate_run_lines_opposite_signs_do_not_collide(self):
        rows = [
            {"game_id": "G", "market": "RL", "selection": "home", "line": "-1.5", "price": "+140", "book": "DK"},
            {"game_id": "G", "market": "RL", "selection": "away", "line": "+1.5", "price": "-165", "book": "DK"},
            {"game_id": "G", "market": "RL", "selection": "home", "line": "+1.5", "price": "-180", "book": "DK"},
            {"game_id": "G", "market": "RL", "selection": "away", "line": "-1.5", "price": "+150", "book": "DK"},
        ]
        pairs = m._pair_game_odds(rows, "G")
        self.assertEqual(len(pairs), 2)
        self.assertIn(("RL", -1.5, "DK"), pairs)
        self.assertIn(("RL", 1.5, "DK"), pairs)

    def test_missing_line_on_total_or_rl_rejected(self):
        self.assertEqual(m._pair_game_odds(
            [quote("over", "DK", line=""), quote("under", "DK", line="")], "G"), {})
        self.assertEqual(m._pair_game_odds(
            [{"game_id": "G", "market": "RL", "selection": "home", "line": "", "price": "-110", "book": "DK"},
             {"game_id": "G", "market": "RL", "selection": "away", "line": "", "price": "-110", "book": "DK"}], "G"), {})

    def test_pair_game_odds_order_deterministic(self):
        r1 = [quote("over", "FD", line="9.5"), quote("under", "FD", line="9.5"),
              quote("over", "DK", line="8.5"), quote("under", "DK", line="8.5")]
        r2 = list(reversed(r1))
        self.assertEqual(list(m._pair_game_odds(r1, "G").keys()),
                         list(m._pair_game_odds(r2, "G").keys()))

if __name__ == "__main__":
    unittest.main()
