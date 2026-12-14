import random
import unittest

from research.nfl_usage_props.shared_td_allocation import TDError, allocate, probabilities


class SharedTDTest(unittest.TestCase):
    def setUp(self):
        self.draw = {"tds": [4, 2], "opp_tds": [1, 1], "first_td": 0}
        self.weights = [{"a": 2, "b": 1, None: 1}, {"c": 1, None: 1}]

    def test_conservation_and_no_invented_order(self):
        for seed in range(100):
            result = allocate(self.draw, team_weights=self.weights, rng=random.Random(seed))
            for side in (0, 1):
                self.assertEqual(sum(result["player_td_counts"][side].values()) +
                                 result["residual_tds"][side], (3, 1)[side])
            self.assertEqual(result["first_td_status"], "FIRST_TD_ORDER_UNAVAILABLE")
            self.assertIsNone(result["first_td_scorer"])

    def test_order_offensive(self):
        ordered = [(0, "offense"), (1, "other"), (0, "other"),
                   (0, "offense"), (0, "offense"), (1, "offense")]
        w = [{"a": 1, None: 0}, {"c": 1, None: 0}]
        result = allocate(self.draw, team_weights=w, rng=random.Random(3), ordered_events=ordered)
        self.assertEqual(result["first_td_scorer"], "a")
        self.assertEqual(probabilities([result], side=0, player_id="a")["p_first"], 1)
        self.assertEqual(probabilities([result], side=0, player_id="a")["p_two_plus"], 1)

    def test_defense_first_is_unresolved(self):
        ordered = [(0, "other"), (1, "other"), (0, "offense"),
                   (0, "offense"), (0, "offense"), (1, "offense")]
        result = allocate(self.draw, team_weights=self.weights, rng=random.Random(1),
                          ordered_events=ordered)
        self.assertEqual(result["first_td_status"], "FIRST_TD_NON_OFFENSIVE_UNASSIGNED")
        self.assertIsNone(probabilities([result], side=0, player_id="a")["p_first"])

    def test_residual_and_zero_td(self):
        w = [{"a": 0, None: 1}, {None: 1}]
        result = allocate(self.draw, team_weights=w, rng=random.Random(1))
        self.assertEqual(result["residual_tds"], (3, 1))
        no_td = allocate({"tds": [0, 0], "opp_tds": [0, 0], "first_td": None},
                         team_weights=w, rng=random.Random(4))
        self.assertEqual(probabilities([no_td], side=0, player_id="a")["p_first"], 0)
        with self.assertRaises(TDError):
            probabilities([no_td], side=0, player_id="unsupported")

    def test_reject_invalid(self):
        for bad in ({"tds": [0, 2], "opp_tds": [1, 0], "first_td": 1},
                    {"tds": [True, 2], "opp_tds": [0, 0], "first_td": 0},
                    {"tds": [0, 2], "opp_tds": [0, 0], "first_td": 0}):
            with self.assertRaises(TDError):
                allocate(bad, team_weights=self.weights, rng=random.Random(0))
        with self.assertRaises(TDError):
            allocate(self.draw, team_weights=self.weights, rng=random.Random(0),
                     ordered_events=[(0, "offense")])
        with self.assertRaises(TDError):
            allocate(self.draw, team_weights=[{"a": 1}, {None: 1}], rng=random.Random(0))

    def test_seed_and_dictionary_order(self):
        x = allocate(self.draw, team_weights=self.weights, rng=random.Random(31))
        y = allocate(self.draw, team_weights=[dict(reversed(list(w.items()))) for w in self.weights],
                     rng=random.Random(31))
        self.assertEqual(x, y)


if __name__ == "__main__":
    unittest.main()
